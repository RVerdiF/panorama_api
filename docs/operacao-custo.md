# Operação: cache, limites e custo (card `t_817a670c`)

Regra do dono (2026-11-17): o serviço precisa caber na franquia gratuita do
Cloud Run e **nunca** gerar cobrança. `min-instances=0` (scale-to-zero) é
obrigatório e `max-instances` não passa de 3. Nada neste documento autoriza
subir esses valores; mudanças exigem autorização explícita do dono.

Arquivos versionados (fonte única dos números):

| arquivo | conteúdo |
|---|---|
| `infra/cloud-run/service.yaml` | manifesto do serviço: min/max instances, concurrency, timeout, CPU/memória, env |
| `infra/cloud-run/deploy.sh` | `gcloud run services replace` com região fixa e guardas de min/max |
| `infra/gcp/cost-controls.yaml` | cota do BigQuery, budget e descrição dos alertas |

O teste `tests/unit/test_infra_config.py` falha se o manifesto deixar de ter
`minScale=0`, `maxScale<=3`, `concurrency=20`, `timeout=15` ou região
`us-central1`, e se `cost-controls.yaml` divergir do manifesto.

## Cache HTTP

Toda resposta `200` de `GET /v1/*` sai com:

```text
Cache-Control: public, max-age=86400, stale-while-revalidate=604800
ETag: "<32 hex>"
```

- `ETag = sha256(DATA_VERSION + APP_BUILD + caminho + query canônica)` truncado
  em 32 hex. A query é ordenada por chave/valor, então `?a=1&b=2` e `?b=2&a=1`
  produzem o mesmo `ETag`.
- `APP_BUILD` entra na chave pela mesma razão das páginas (card F9, decisão
  D7): o corpo do `/v1` também depende do código — um deploy que muda formato,
  serialização ou a ordem dos campos muda a representação sem trocar dado. Sem
  ele, o cliente reusaria o JSON antigo por até 1 dia (mais 7 de
  `stale-while-revalidate`). Trocar `DATA_VERSION` **ou** `APP_BUILD` muda todos
  os `ETag`; nenhum `Cache-Control`, status ou formato de resposta muda.
- `If-None-Match` igual (aceita `W/"..."` e listas) devolve **304** sem
  corpo, com o mesmo `ETag`/`Cache-Control`. O 304 é decidido pelo hash, não
  pela presença no LRU — vale inclusive numa instância fria (scale-to-zero),
  que é onde ele mais economiza consulta. Premissa: dentro de um par
  (`DATA_VERSION`, `APP_BUILD`) a representação é imutável — publicar dados
  exige subir a `DATA_VERSION` e deployar código novo que muda a saída exige
  subir o `APP_BUILD` (ver abaixo).
- `If-None-Match: *` só devolve 304 quando a representação **existe**
  (RFC 9110): o middleware não responde 304 antes de o handler confirmar o
  recurso, então um caminho que daria 404 continua 404.
- **Erros não são cacheados**: 4xx/5xx não recebem `ETag` nem `Cache-Control`,
  não entram no LRU e a próxima requisição consulta o BigQuery de novo.
- `GET /health`, `/docs` e `/openapi.json` ficam fora do cache (só `/v1/*`).

## Cache das páginas `/app` (card `t_68bd7615`)

As páginas SSR sob `/app` reaproveitam o **mesmo** middleware e o mesmo `LruCache`
de `core/http_cache.py`; só a política muda:

```text
Cache-Control: private, no-cache
ETag: "<32 hex>"
```

- `ETag(página) = sha256(DATA_VERSION + APP_BUILD + caminho + query canônica)`,
  truncado em 32 hex. `APP_BUILD` entra porque o HTML muda a cada deploy de
  código mesmo sem dado novo; `DATA_VERSION` entra porque muda o dado.
- `private, no-cache`: o navegador revalida **sempre** antes de reusar. Quem
  evita o trabalho é o `304`, decidido pelo hash **antes** do handler — logo uma
  revalidação não executa a página e não toca no repositório nem no BigQuery.
  `private` porque a resposta é por usuário do piloto atrás do IAP, não é
  conteúdo de CDN.
- LRU em memória com a mesma política do `/v1` (1000 entradas, a chave inclui
  `DATA_VERSION`+`APP_BUILD`): um *hit* serve o HTML sem executar o handler.
- `If-None-Match` diferente ou ausente → `200` com o corpo e o `ETag` novo;
  igual (`W/"..."`, listas e `*`) → `304` sem corpo.
- **Erro nunca é cacheado**: `4xx`/`5xx` saem com `Cache-Control: no-store`,
  **sem** `ETag`, e não entram no LRU. O `503` mantém `Retry-After: 300`.
- Assets `/app/static/<hash>-<nome>` ficam **fora** desse cache: já são
  imutáveis por nome com hash e mantêm
  `Cache-Control: public, max-age=31536000, immutable` (o handler de asset não
  é cacheado nem revalidado; a URL muda quando o conteúdo muda).
- `/v1` mantém `Cache-Control: public, max-age=86400, stale-while-revalidate=604800`
  e, desde o card F9 (decisão D7), usa a **mesma** chave de `ETag`/LRU das
  páginas: `DATA_VERSION + APP_BUILD + caminho + query`. O `/v1` não ganhou
  campo `app_build` na linha de log (contrato de log preservado).

### Invalidação (`DATA_VERSION` e `APP_BUILD`) — ambas as superfícies

Desde o card F9 as duas superfícies usam a mesma chave, então as regras valem
para `/v1/*` e para `/app`:

1. **Publicar dados** → subir o serviço com `DATA_VERSION` novo: `ETag` de todas
   as respostas muda e o cliente recebe `200` com o corpo atualizado.
2. **Deploy de código** que altera a representação (formato/serialização do JSON,
   template, CSS de layout, filtro de formatação) → subir com `APP_BUILD` novo:
   mesmo efeito, sem precisar republicar dados.
3. As entradas antigas do LRU param de ser consultadas e saem pela política LRU.

Ambos os valores são validados no boot com o vocabulário
`[A-Za-z0-9._-]{1,64}` (`DATA_VERSION` e `APP_BUILD` em `Settings`); vazio ou com
caractere estranho derruba o boot (falha fechada). Desde o card F8 o manifesto
`infra/cloud-run/service.yaml` declara `APP_BUILD` e `infra/cloud-run/deploy.sh`
exige a variável e a substitui no `replace`: o valor padrão é o identificador do
deploy de código (o sha curto do commit, por exemplo), não mais o default `dev`.

### Invalidação por `DATA_VERSION`

`DATA_VERSION` é variável de ambiente do serviço (no manifesto). A chave do
cache e o `ETag` de **todas** as superfícies incluem esse valor; publicar dados
novos = subir o serviço com `DATA_VERSION` novo. Não existe varredura nem TTL
explícito:

1. o `ETag` muda e todo cliente revalida (recebe 200 com corpo novo);
2. as entradas antigas do LRU deixam de ser consultadas e saem pela própria
   política LRU (teto de 1000 entradas).

O valor é validado (`[A-Za-z0-9._-]{1,64}`); vazio ou com caractere estranho
derruba o boot (falha fechada).

### LRU em memória

- 1000 entradas por instância, política LRU (`OrderedDict` + `move_to_end`).
  O corpo é guardado já serializado (JSON); um *hit* não chama serviço nem
  repositório.
- Memória: o teto é por entradas, não por bytes. Se todas as 1000 entradas
  forem respostas grandes (pior caso teórico: `market_share` com 200 linhas),
  o cache pode chegar a ~200 MB numa instância de 512 MiB. Monitorar memória;
  reduzir `max_entries` é ajuste de uma linha, não muda contrato.
- Sem Redis: com `max-instances=3` o pior caso é 3 caches independentes, o que
  é aceitável — um *hit* evita o BigQuery, que é o custo que importa.

## Snapshot de publicação (`meta_publicacao`, card `t_a47b53c7`)

`GET /v1/meta`, o `generation`/`active_run_id` de `/health` e a lista de anos do
seletor do front vêm da view `meta_publicacao` (1 linha). Custo e política:

| item | valor | motivo |
|---|---|---|
| bytes por leitura | **13.049.783** (13,0 MB), medido em 2026-12-01 (`dry_run`) | abaixo do teto de 256 MB |
| frequência | 1 leitura por instância a cada `API_META_REFRESH_SECONDS` (300 s) | cache in-process; não é por requisição |
| concorrência | *single-flight* (`threading.Lock`) | N requisições com TTL vencido → **uma** consulta |
| timeout | 5 s | desistir é melhor que segurar o `/v1/meta` |
| tentativa falha | conta no TTL | BigQuery fora não é martelado por requisição |
| boot | **lazy** | o serviço sobe sem esperar o BigQuery (scale-to-zero) |
| `/health` | `peek()`, nunca consulta | liveness não depende de BigQuery e nunca é 5xx por isso |
| cache HTTP | `Cache-Control: no-store` em `/v1/meta` | o corpo muda quando a publicação muda, sem `DATA_VERSION`/`APP_BUILD` |

Com `max-instances=3`, o pior caso é **3 leituras/5 min** (~39 MB por 5 min) —
irrelevante perto da cota de 50 GB/dia, mas visível no orçamento de bytes: é a
consulta mais frequente da API em número de jobs. `API_META_REFRESH_SECONDS`
maior reduz custo e aumenta a defasagem do snapshot (a idade é publicada em
`data.snapshot_idade_segundos`).

## Cloud Run

| parâmetro | valor | motivo |
|---|---|---|
| região | `us-central1` | mesma do dataset `panorama_serving` e do Artifact Registry; Tier 1 |
| `min-instances` | `0` | scale-to-zero: sem tráfego, sem cobrança |
| `max-instances` | `3` | teto da regra do dono |
| `concurrency` | `20` | 20 requisições simultâneas por instância |
| timeout | `15 s` | acima do timeout de 10 s da consulta; abaixo do limite do Cloud Run |
| CPU/memória | `1` vCPU / `512 MiB` | 1 vCPU por request na conta da franquia |
| CPU throttling | `true` | CPU só durante a requisição (default; explícito para não mudar) |

Referência de franquia medida em 2026-11-17: **2M requests, 180k vCPU-s e
360k GiB-s por mês**. A 300 ms e 1 vCPU por request, a franquia cobre ~600 mil
requests/mês; acima disso o custo é Tier 1 (`us-central1`).

## Cota e budget

| controle | valor | comportamento |
|---|---|---|
| cota diária do BigQuery | **50 GB/dia** | corte duro: jobs recusados acima disso (503 na API), custo zero |
| teto por consulta | **256 MB** (`API_BQ_MAX_BYTES_BILLED` = `268435456`) | teto canônico (decisão D2); revisão gatilhada pela clusterização (`t_cfe70dd5`) |
| budget mensal | **US$ 20** | aviso por e-mail em 50%, 90% e 100%; não corta o serviço |

O budget não desliga nada: ele existe para avisar antes de o cartão ser
tocado. Quem impede a cobrança é a cota diária.

O teto por consulta é canônico em **256 MB** (`API_BQ_MAX_BYTES_BILLED`) e vale
para toda a API: o pior caso medido por endpoint fica acima de 100 MB, então
100 MB não serve de teto, e 10 MB é o mínimo faturado por tabela (piso de
faturamento, não teto). **Gatilho de revisão:** quando a clusterização do
`t_cfe70dd5` entrar em staging, remedir o pior caso por endpoint e fixar o teto
em `max(10 MB, menor potência de 2 em MB ≥ 2× pior caso)`.

Orçamento no pior caso: a franquia de **1 TB/mês** de bytes consultados dividida
por 256 MB dá **~4000 consultas de pior caso por mês**. O cache HTTP/LRU corta
a maior parte desse volume (um *hit* não gera job), então 256 MB é folgado na
prática; a cota diária de 50 GB é o corte duro. Os bytes medidos por endpoint
estão na tabela de
[`api-v1.md`](api-v1.md#custo-por-consulta-dry-run-contra-panorama-escola-staging-sem-faturamento).

## Alertas

Todos são **aviso** (e-mail/notificação). Nenhum deles altera o serviço.
A descrição canônica fica em `infra/gcp/cost-controls.yaml`:

| alerta | condição | janela |
|---|---|---|
| bytes acima de 10 GB/dia | bytes faturados pelo projeto > 10 GB no dia | 1 dia |
| `bytesBilledLimitExceeded` | ≥ 1 job recusado por estourar `maximum_bytes_billed` | 5 min |
| latência p95 | p95 das requisições > 2 s | 5 min |
| erros 5xx | > 1% das respostas | 5 min |
| instâncias no teto | instâncias ativas = `max-instances` sem parar | 10 min |
| `503` em `/app` ou `/v1` | ≥ 5 respostas 503 no front ou na API | 15 min |

O alerta de `503` é o do front (card F6, plano §7): o modo de falha mais
provável com IAP e piloto é cota/teto de bytes do BigQuery estourado, que a API
converte em `503 FONTE_INDISPONIVEL` com `Retry-After: 300`. A métrica que o
alimenta, e a do `page_view`, estão em `infra/gcp/cost-controls.yaml`
(`log_metrics`); a linha por requisição de página está descrita em
[`observabilidade-front.md`](observabilidade-front.md).

## Logs estruturados

`panorama_api.core.logging_config.configure_logging()` (chamado no
`create_app`) deixa o logger `panorama_api` em **INFO** e emite **uma linha
JSON por registro no stdout** — o formato que o Cloud Logging lê como
`jsonPayload`, tornando os campos consultáveis (base dos alertas abaixo).
O root e os loggers `uvicorn.*` não são tocados.

Campos comuns: `severity`, `message`, `logger`, `timestamp` (UTC). Duas linhas
por requisição, ambas com campos consultáveis:

- `http_cache` — campos `cache` (`hit`/`miss`), `status`, `path`,
  `data_version`. `hit` = servido do LRU ou 304; `miss` = foi ao BigQuery.
  Nas páginas `/app` a mesma linha acrescenta `app_build` (as linhas de `/v1`
  continuam com exatamente os campos acima).
- `bq_query` — campos `bq_ms` (tempo da consulta no BigQuery, em ms),
  `endpoint` (ex. `market_share`) e `status` (`ok`/`error`).

`bq_ms` é medido no único ponto que fala com o BigQuery
(`BigQueryServingRepository._run`), então o alerta de p95 consegue separar
latência de consulta de latência de rede/serialização.

Exemplo (uma linha por registro):

```json
{"severity": "INFO", "message": "http_cache", "logger": "panorama_api.core.http_cache", "timestamp": "2026-11-17T16:40:38.508Z", "cache": "miss", "status": 200, "path": "/v1/markets/3106200", "data_version": "2026.11.17"}
{"severity": "INFO", "message": "bq_query", "logger": "panorama_api.repositories.bigquery_repo", "timestamp": "2026-11-17T16:40:38.901Z", "bq_ms": 412.7, "endpoint": "market", "status": "ok"}
{"severity": "INFO", "message": "http_cache", "logger": "panorama_api.core.http_cache", "timestamp": "2026-11-17T16:40:39.002Z", "cache": "hit", "status": 200, "path": "/v1/markets/3106200", "data_version": "2026.11.17"}
```

O nome de cada `env` do manifesto precisa ser **exatamente** o alias do
`Settings` (`BQ_PROJECT`, `BQ_DATASET`, `BQ_LOCATION`,
`API_BQ_MAX_BYTES_BILLED`, `DATA_VERSION`). Um nome divergente é descartado em
silêncio por `extra="ignore"` — `tests/unit/test_infra_config.py` amarra o
manifesto aos aliases e carrega o `Settings` a partir do `env` do manifesto.

## O que ainda não está implantado

O manifesto e os controles de custo estão versionados, mas **não foram
aplicados** em nenhum projeto: criar budget, cota e políticas de alerta exige
autorização explícita do dono (e credencial válida). O teste de leitura em
staging (`t_9ab4b208`) é quem executa o deploy depois da autorização.
