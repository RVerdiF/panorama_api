# API v1 — implementação do contrato `serving-marts` / `mvp-5`

Card `t_51cb08b2`. Spec canônica: `api-v1-contrato.md` §10 + regras comuns do 2b
(`t_7761f96d-regras-resposta.md`), com as emendas do gateway de 2026-11-17.

## Regras transversais

1. **Allowlist fixa no código.** Cada endpoint tem uma consulta parametrizada
   (`@param` do BigQuery). Nome de tabela/coluna/ordenação nunca vem do cliente;
   `order`/`fields` não existem e qualquer query string fora da allowlist do
   endpoint responde **400** `PARAMETRO_INVALIDO`.
2. **Origem = views estáveis** `` `${BQ_PROJECT}.${BQ_DATASET}.<tabela>` ``.
   Nunca `__history_*`, `__publish_*`.
3. **Escopo MG** (`sg_uf = 'MG'`, `is_mg = TRUE`).
4. **NULL ≠ 0.** NULL do mart sai como `null`; nenhum `COALESCE(...,0)` e nenhum
   default `0` em schema de resposta. Métricas anuláveis vão junto da flag
   `is_*_missing` do mart.
5. **Oferta tri-estado.** `of_<etapa>` (INTEGER 1/0/NULL) → `oferta.<etapa>` =
   `true` / `false` / `null`. `is_oferta_desconhecida=true` **não** significa
   "sem oferta"; `null` **não** pode ser lido como `false`.
6. **Validação antes do BigQuery** (422): `co_entidade` `^\d{8}$` (STRING),
   `co_municipio` `^31\d{5}$` (STRING), `ano` inteiro 2000–2100,
   `etapa ∈ {bas, creche, pre, fund_ai, fund_af, med, prof, eja, esp}`,
   `entidade_tipo ∈ {escola, mantenedora}`, `limit`/`offset` com teto por endpoint,
   `offset ≤ 1000`.
7. **Teto de bytes por consulta** via `API_BQ_MAX_BYTES_BILLED` (**256 MB**,
   teto canônico da decisão D2 — ver "Custo por consulta").
   Excesso/timeout/erro do BigQuery → **503** `FONTE_INDISPONIVEL` (sem SQL no corpo).
8. **Cache HTTP.** Resposta `200` de `GET /v1/*` leva
   `Cache-Control: public, max-age=86400, stale-while-revalidate=604800` e
   `ETag = sha256(DATA_VERSION + APP_BUILD + caminho + query canônica)`.
   `If-None-Match` igual → **304** sem corpo. Erro nunca é cacheado nem recebe
   esses cabeçalhos. Detalhes em `docs/operacao-custo.md`.

## Envelope

```json
{
  "data": "<objeto ou lista>",
  "meta": {
    "contract": "serving-marts",
    "contract_version": "mvp-5",
    "ano_referencia": 2025,
    "etapa": "bas",
    "universo": "escolas_mg",
    "fonte": {"orgao": "INEP", "base": "Censo Escolar", "tabela": "dim_escola"},
    "cobertura": {"n_escolas_ativas": 100},
    "avisos": [],
    "definicoes": {"retencao_liquida_proxy_pct": "..."}
  },
  "page": {"limit": 20, "offset": 0, "returned": 20, "has_more": true}
}
```

- `page` existe **somente** em endpoints de lista (`/v1/schools`,
  `/v1/markets/{co}/share`, `/v1/mantenedoras/{cnpj_raiz}/share`). `has_more` vem
  de `LIMIT L+1`; **não existe `total`**
  (`COUNT(*)` no BigQuery seria um scan extra).
- `meta.etapa` é `null` quando a resposta cobre as 9 etapas (`/v1/markets` sem
  `etapa` e `/v1/mantenedoras/{cnpj_raiz}/share` filtrado só por município) e
  `bas` nos endpoints sem dimensão de etapa (o total oficial nunca é
  obtido somando subetapas).
- `meta.universo`: `escolas_mg` (dim_escola/mart_escola/dim_mantenedora),
  `privadas_ativas_mg` (indicadores/competidores),
  `escolas_ativas_mg` (mercado/share), `publicacao` (só `/v1/meta`, que descreve
  a publicação e não um recorte de escolas).
- `meta.avisos`: códigos como `IS_ABAIXO_PORTE`,
  `METODOLOGIA_INCOMPARAVEL_<ano>` e `ANOS_DE_FALLBACK_ENV` (lista de anos veio
  do ambiente porque não havia snapshot publicado).
- `meta.cobertura`: obrigatório onde há agregado. Em `mart_mercado` a cobertura é
  **por etapa**, então ela aparece em cada item e em `meta` só quando a resposta
  tem uma única linha — não se agregam 9 etapas inventando somas.

## Erros (RFC 9457)

```json
{
  "type": "https://api.panorama/erros/parametro-invalido",
  "title": "Parâmetro inválido",
  "status": 422,
  "detail": "etapa 'xyz' não pertence a {bas,creche,pre,fund_ai,fund_af,med,prof,eja,esp}",
  "instance": "/v1/markets/3106200",
  "code": "PARAMETRO_INVALIDO",
  "errors": [{"loc": ["query", "etapa"], "msg": "..."}]
}
```

| HTTP | `code` | quando |
|---|---|---|
| 400 | `PARAMETRO_INVALIDO` | busca sem critério; parâmetro desconhecido; share de mantenedora sem `ano` ou sem `etapa`/`co_municipio` |
| 404 | `NAO_ENCONTRADO` | escola/município/mantenedora inexistente no recorte MG; escola fora do universo de indicadores |
| 404 | `ANO_FORA_DO_CONTRATO` | ano/etapa sem linha no mart |
| 422 | `PARAMETRO_INVALIDO` | formato/domínio inválido, `limit`/`offset` fora do teto |
| 503 | `FONTE_INDISPONIVEL` | BigQuery indisponível, timeout ou teto de bytes |
| 500 | `ERRO_INTERNO` | fallback sem stack/SQL no corpo |

Erro nunca vira `200` com lista vazia nem com zeros. `200` com `data: []` só
acontece onde a ausência é legítima (busca por nome sem resultado; mercado
existente sem linhas de share).

## Endpoints

### `GET /health`
Liveness puro: não toca no BigQuery.
`{"status":"ok","version":"<app>","contract":"serving-marts/mvp-5","generation":null,"active_run_id":null}`.
`generation`/`active_run_id` vêm do snapshot em memória de `meta_publicacao`
(`/v1/meta` aquece o cache) e são `null` enquanto não houver snapshot — o
handler **nunca** dispara a leitura e nunca responde 5xx por causa do BigQuery.

### `GET /v1/meta`
O que está **publicado** no serving, lido de `meta_publicacao` (1 linha,
derivada de `__publish_pointer`; a API nunca lê o ponteiro cru). Sem parâmetros
(qualquer query string → 400). Envelope `{data, meta}` — **sem `page`**:

```json
{
  "data": {
    "active_run_id": "<run>",
    "generation": 9,
    "published_at": "2026-11-24T13:50:47Z",
    "anos_disponiveis": [2020, 2021, 2022, 2023, 2024, 2025],
    "ano_mais_recente": 2025,
    "snapshot_idade_segundos": 0
  },
  "meta": {
    "contract": "serving-marts",
    "contract_version": "mvp-5",
    "ano_referencia": 2025,
    "etapa": null,
    "universo": "publicacao",
    "fonte": {"orgao": "INEP", "base": "Censo Escolar", "tabela": "meta_publicacao"},
    "avisos": []
  }
}
```

- `data` tem exatamente as 5 colunas da view + `snapshot_idade_segundos` (idade
  do cache in-process, TTL `API_META_REFRESH_SECONDS`, default 300 s).
- **`503 FONTE_INDISPONIVEL`** só quando não existe snapshot algum (view vazia
  ou BigQuery fora na primeira leitura). Snapshot **velho** é `200` e sinaliza a
  idade — o dado continua sendo o último publicado.
- `anos_disponiveis` é a fonte real do seletor de ano do front e da validação de
  `ano`; `APP_ANOS_DISPONIVEIS` é apenas fallback e, quando usado, aparece
  `ANOS_DE_FALLBACK_ENV` em `meta.avisos`.
- A resposta sai com `Cache-Control: no-store`: ela muda quando a publicação
  muda, sem deploy de código, então o cache HTTP de 1 dia do `/v1` mentiria (o
  middleware respeita o veto e não a guarda no LRU).

### `GET /v1/schools`
`q` (contém, insensível a caixa, acento e espaços repetidos, 3–100 chars),
`co_entidade`, `co_municipio`,
`tp_dependencia` (código INEP cru), `apenas_ativas` (bool, default `false`),
`limit` (default 20, máx 100), `offset` (máx 1000). Ao menos um de
`q`/`co_entidade`/`co_municipio` é obrigatório (senão 400).
`co_entidade` sem linha → 404 (lookup por identidade); `q` sem resultado → `[]`.
A busca usa `dim_escola.no_escola_busca` (forma normalizada de `no_entidade`
publicada pelo serving): `upper` + sem acento + espaços colapsados. O termo
digitado é normalizado pela **mesma** regra em Python
(`core/texto.normalizar_busca`), cuja fonte canônica é o macro dbt
`no_escola_busca` de `panorama_escola` — se o macro mudar, o espelho em
`core/texto.py` e a tabela de casos-âncora em `tests/unit/test_texto.py` mudam
junto.
Ordenação: `no_entidade ASC NULLS LAST, co_entidade ASC` — implementada como
`ORDER BY (no_entidade IS NULL), no_entidade, co_entidade` porque o BigQuery não
garante `NULLS LAST` em todas as versões.
Excluídos na v1: `nu_cnpj_escola_privada`, `cnpj_completo_mantenedora`, `co_uf`,
`co_distrito`, `tp_localizacao_diferenciada`, `is_cnpj_mantenedora_missing`.
Esses seis campos são servidos pelo detalhe (`GET /v1/schools/{co_entidade}`);
a projeção da lista continua com 25 colunas — contrato e custo inalterados.

### `GET /v1/schools/{co_entidade}`
Detalhe corrente da escola a partir de `dim_escola` (1 linha por escola, último
ano observado; inclui escola inativa). Sem parâmetros de query (qualquer query
string → 400), sem paginação e com envelope `{data, meta}`.

`data` traz os mesmos 17 campos de `/v1/schools` **mais** os 6 que a lista não
serve:

| grupo | campos novos |
|---|---|
| identificação | `co_uf` (`31` = MG), `co_distrito` (9 dígitos = `co_municipio` + código do distrito) |
| cadastro | `tp_localizacao_diferenciada` (código INEP cru; `0` = não se aplica) |
| mantenedora | `nu_cnpj_escola_privada`, `cnpj_completo_mantenedora` (14 dígitos), `is_cnpj_mantenedora_missing` |

- **CNPJ `null` ≡ "não informado", nunca "sem mantenedora"** (R2): a flag real
  vem junto — `is_cnpj_mantenedora_missing` (ausência no censo) e
  `is_cnpj_generic` (raiz genérica/placeholder). Medido em
  `panorama-escola-staging`: as 200 459 linhas sem CNPJ têm
  `is_cnpj_mantenedora_missing = true`, e nenhuma linha tem string vazia em
  `cnpj_completo_mantenedora`/`nu_cnpj_escola_privada`.
- **String vazia do serving sai como `null`.** `tp_localizacao_diferenciada`
  vem `''` em 4 242 escolas de MG (medido); `co_uf`/`co_distrito` não têm vazio.
  A normalização vale só para os 6 campos novos — os campos compartilhados com
  `/v1/schools` mantêm o mapeamento atual (contrato da lista não muda).
- Escola ausente **ou fora de MG** → 404 `NAO_ENCONTRADO`. Não existe 200 com
  `data` nulo: a consulta filtra `sg_uf = 'MG'` e `LIMIT 1`.
- `meta.ano_referencia = nu_ano_ultimo_registro`, `meta.etapa = bas`,
  `meta.universo = escolas_mg` (a dimensão inclui inativas),
  `meta.fonte.tabela = dim_escola`. `meta.avisos` é `[]`: o único aviso de
  metodologia (`METODOLOGIA_INCOMPARAVEL_<ano>`) depende de
  `n_etapas_metodologia_incomparavel`, que não existe em `dim_escola` — nenhum
  aviso é inventado.
- Sem agregação: `n_anos_serie`, `ano_primeiro_registro` e `ano_ultimo_registro`
  vêm prontos da dimensão (nenhum `COUNT`/`MIN`/`MAX`).
- **Custo medido** (dry-run em `panorama-escola-staging`, 2026-12-04):
  **113 490 449 bytes** (113,5 MB) — 2ª consulta mais cara da v1, abaixo do teto
  de 256 MB e do gatilho de revisão de 192 MB. O custo é o das colunas
  projetadas: `dim_escola` é Brasil-wide, sem clustering/partição por
  `co_entidade`. Mitigação existente é o cache HTTP/`ETag` + LRU
  (`core/http_cache.py`); nenhum cache novo foi criado para esta rota.

### `GET /v1/schools/{co_entidade}/history`
`ano_inicio`, `ano_fim` opcionais (`ano_inicio ≤ ano_fim`, senão 422). Sem
paginação; ordenado por `nu_ano_censo ASC`. Cabeçalho
(`co_entidade`, `no_entidade`, `co_municipio`, `no_municipio`) vem do ano mais
recente da resposta; `items[]` tem uma linha por ano com identificação, oferta,
matrícula + flags, rendimento + flags e geolocalização. 0 linhas → 404.
Excluídos: `geom`, `endereco_origem`, `ano_endereco_origem`, `geocoder`,
CNPJs completos, `is_mg`.

### `GET /v1/schools/{co_entidade}/evolution`
Mudanças de atributo da escola entre anos, a partir de `mart_escola` (grão
`co_entidade × nu_ano_censo`). Sem parâmetros de query (qualquer query string →
400), sem paginação e com envelope `{data, meta}` — a série é limitada pelos
anos do contrato. Um item por `nu_ano_censo`, ordenado ascendente.

`data` = `{co_entidade, items}`; cada item traz `nu_ano_censo` e as 6 flags de
descontinuidade histórica: `flg_nome_mudou`, `flg_mantenedora_mudou`,
`flg_situacao_mudou`, `flg_categoria_mudou`, `flg_municipio_mudou`,
`flg_oferta_mudou`.

- **Tri-estado, `null` ≠ `false`.** `null` = sem baseline (primeiro ano da
  escola, início da série 2020 ou retorno após lacuna) **ou** oferta
  desconhecida em algum dos dois anos; `false` = comparado e igual;
  `true` = mudou. Nenhum `COALESCE(flg_*, FALSE)` e nenhum default `false` no
  schema: converter `null` em `false` afirmaria uma comparação que não
  aconteceu.
- `flg_oferta_mudou` compara a oferta de etapas entre anos consecutivos e
  **ignora PROF e EJA na transição 2024→2025** (quebra metodológica INEP). A
  definição vai em `meta.definicoes.flg_oferta_mudou`.
- `meta.avisos` traz `METODOLOGIA_INCOMPARAVEL_<ano>` para cada ano com
  `n_etapas_metodologia_incomparavel`; `meta.fonte.tabela = mart_escola`,
  `meta.universo = escolas_mg`, `meta.etapa = bas` e `meta.ano_referencia` é o
  ano do último item.
- Escola fora do recorte MG → 404 `NAO_ENCONTRADO`. Escola em MG sem série no
  mart → 404 com o detalhe do recorte: **nunca** 200 com `items: []`.
- A API **não** recalcula nenhuma flag: elas vêm prontas do mart publicadas pelo
  `mvp-4`. Projeção mínima de 9 colunas (`co_entidade`, `nu_ano_censo`,
  `n_etapas_metodologia_incomparavel` + as 6 flags), sem `JOIN` e sem reusar a
  projeção de 60+ colunas do `/history`.

### `GET /v1/schools/{co_entidade}/location`
Geolocalização corrente dedicada, a partir de `dim_escola_geolocalizacao` (dimensão
corrente, 1 linha por escola; não é série por ano). Sem parâmetros de query
(qualquer query string → 400), sem paginação e com envelope `{data, meta}`.

`data` traz 11 campos: `co_entidade`, `endereco_origem`, `ano_endereco_origem`,
`latitude`, `longitude`, `geom`, `geocoder`, `geocode_precision`,
`confidence_score`, `geocoded_at`, `needs_review`, mais o derivado
`is_geolocalizada` (bool = `latitude` e `longitude` presentes). `address_hash`
(auditoria interna) e `is_current` (constante `1` na dimensão corrente) **não**
são expostos.

- `geom` é **GeoJSON Point** com `coordinates` em `[longitude, latitude]`
  (ordem GeoJSON) ou `null`. `latitude`/`longitude` também são `null` quando não
  há coordenada — nenhum `COALESCE(..., 0)`: `0` seria o Golfo da Guiné, não
  "sem coordenada" (R2).
- `meta.ano_referencia` é `ano_endereco_origem` (o ano do endereço que originou a
  coordenada), **não** um ano censitário; é `null` quando a escola não tem
  geolocalização. `meta.fonte.tabela = dim_escola_geolocalizacao`,
  `meta.universo = escolas_mg`, `meta.etapa = bas`.
- `needs_review` é o **inteiro cru** do serving (`0`/`1`), igual a
  `/schools/{co_entidade}/history`; não há tradução silenciosa.
- Escola ausente do recorte MG → 404 `NAO_ENCONTRADO`. Escola em MG **sem
  linha ou sem coordenada** na dimensão → **200** com os campos geo em `null` e
  `is_geolocalizada=false` (nunca 404, nunca zeros).
- `geocode_precision='city'` (coordenada municipal) é `200` com a precisão
  declarada: precisão baixa não é ausência.
- Duas consultas, sem `JOIN`: (1) existência em `mart_escola` com **projeção
  mínima** (`SELECT co_entidade ... WHERE co_entidade = @co_entidade AND
  is_mg = TRUE`); (2) a linha da dimensão geo. A checagem **não** usa
  `dim_escola`: nela o filtro sozinho custa 25,0 MB e não cabe no orçamento de
  16 MiB do endpoint somado à dimensão geo. `mart_escola` tem cobertura
  idêntica (25 952 escolas MG nas duas tabelas, 0 ausentes — verificado em
  `panorama-escola-staging`). Reusar `get_school()`/`dim_escola` inteira na
  checagem de existência custaria ainda mais.
- **Custo medido** (dry-run em `panorama-escola-staging`, sem faturamento):
  `school_exists` = **13 919 749 bytes** (13,9 MB), `school_location` =
  **1 850 903 bytes** (1,9 MB), soma **15 770 652 bytes (15,8 MB)** — dentro do
  orçamento de 16 MiB (`16 777 216`) pedido no card `t_b721d810`.

### `GET /v1/schools/{co_entidade}/indicators`
`ano` opcional (sem ele, a série inteira). Base `mart_escola_indicadores`
(privadas ativas MG, base BAS) + `mart_competidores` no mesmo grão.
Escola ausente de `dim_escola` → 404 `NAO_ENCONTRADO`; presente em MG mas fora do
universo (pública/inativa) → 404 `NAO_ENCONTRADO` com detalhe do universo;
`ano` sem linha mas com série em outros anos → 404 `ANO_FORA_DO_CONTRATO`.
`meta.definicoes.retencao_liquida_proxy_pct`: "Proxy de retenção líquida (saldo
de série): mat_t / mat_{t-1} × 100. **Não é taxa de evasão.**" (2b R4 — nenhum
campo/rota/label chamado "evasão").

**Eficiência (mvp-5, `t_517adc32`).** O item traz as **38** colunas de
eficiência do serving, repassadas como publicadas (sem `COALESCE`, sem default,
sem arredondamento; o mapper só faz `row.get`). A exposição é **tri-estado:
`NULL ≠ FALSE ≠ 0`** — ausência é `null`, `false` é resposta avaliada e `0` só
sai quando é valor medido. `razao_alunos_docente` é a razão BAS, exata e
**por vínculo** (o docente conta uma vez em cada escola em que leciona — não é
por pessoa). ATU, HAD e DSU são valor **oficial INEP**, sem recálculo pela API.

Bloco (a) — razão alunos-docente + as 4 flags D3 **mutuamente exclusivas**, com
precedência `missing` → `nao_aplicavel` → `inconsistente` → `abaixo_porte`:
`razao_alunos_docente`, `is_razao_alunos_docente_missing`,
`is_razao_alunos_docente_nao_aplicavel`,
`is_razao_alunos_docente_inconsistente`,
`is_razao_alunos_docente_abaixo_porte`.

Bloco (b) — ATU (alunos por turma), HAD (horas-aula diária média) e DSU (% de
funções docentes com curso superior) por etapa
(`{creche, pre, fund_ai, fund_af, med}`), cada valor com a flag `_missing`, e as
três flags `possui_*` de presença no arquivo oficial (TRUE = escola×ano existe
no arquivo; FALSE = ausente; null = não avaliado):

- presença no arquivo oficial: `possui_atu`, `possui_had`, `possui_dsu`;
- ATU: `atu_media_alunos_turma_creche`, `is_atu_media_alunos_turma_creche_missing`,
  `atu_media_alunos_turma_pre`, `is_atu_media_alunos_turma_pre_missing`,
  `atu_media_alunos_turma_fund_ai`, `is_atu_media_alunos_turma_fund_ai_missing`,
  `atu_media_alunos_turma_fund_af`, `is_atu_media_alunos_turma_fund_af_missing`,
  `atu_media_alunos_turma_med`, `is_atu_media_alunos_turma_med_missing`;
- HAD: `had_media_horas_aula_creche`, `is_had_media_horas_aula_creche_missing`,
  `had_media_horas_aula_pre`, `is_had_media_horas_aula_pre_missing`,
  `had_media_horas_aula_fund_ai`, `is_had_media_horas_aula_fund_ai_missing`,
  `had_media_horas_aula_fund_af`, `is_had_media_horas_aula_fund_af_missing`,
  `had_media_horas_aula_med`, `is_had_media_horas_aula_med_missing`;
- DSU: `dsu_pct_docentes_superior_creche`,
  `is_dsu_pct_docentes_superior_creche_missing`,
  `dsu_pct_docentes_superior_pre`,
  `is_dsu_pct_docentes_superior_pre_missing`,
  `dsu_pct_docentes_superior_fund_ai`,
  `is_dsu_pct_docentes_superior_fund_ai_missing`,
  `dsu_pct_docentes_superior_fund_af`,
  `is_dsu_pct_docentes_superior_fund_af_missing`,
  `dsu_pct_docentes_superior_med`,
  `is_dsu_pct_docentes_superior_med_missing`.

Bloco (c) — `meta.definicoes` traz as 4 notas metodológicas (`eficiencia_vinculo`,
`eficiencia_etapa_aproximacao`, `eficiencia_sem_carga_horaria`,
`indicadores_oficiais_inep`), cópia literal do contrato de serving.

Bloco (d) — razão alunos/docente **aproximada** por etapa
(`fato_escola_etapa_ano`, card `t_fb487c9d`), pass-through do serving (sem
recalcular nem arredondar): para cada etapa de `{creche, pre, fund_ai,
fund_af, med}`, o valor `razao_alunos_docente_aprox_<etapa>` (`FLOAT | null`),
a flag `tem_razao_alunos_docente_aprox_<etapa>` (`bool | null`) e as 4 flags D3
mutuamente exclusivas com a mesma precedência do bloco (a) —
`is_razao_alunos_docente_aprox_<etapa>_missing` →
`..._nao_aplicavel` → `..._inconsistente` → `..._abaixo_porte`.

- É **aproximação**: o docente que leciona em várias etapas é contado em cada
  uma (nota `eficiencia_etapa_aproximacao` em `meta.definicoes`); `prof`, `eja`
  e `esp` não têm razão alunos-docente.
- `NULL` ≠ `0` (R2): ausência é `null` e vem sempre acompanhada da flag real;
  só com as 4 flags falsas/nulas e valor não nulo há número. `bas` continua em
  `razao_alunos_docente` (razão exata por vínculo), inalterado.
- Os campos são preenchidos no **ano de referência** da resposta (o `ano`
  pedido ou o mais recente da série quando `ano` é omitido). A leitura é por
  escola × ano — a tabela é particionada por `nu_ano_censo` e uma partição
  custa ~218 MB —, uma consulta por requisição; itens de outros anos da série
  ficam com os 30 campos `null` (ano não consultado), nunca `false`/`0`.
  `meta.fonte.tabela` segue `mart_escola_indicadores` (a fonte do item).

Política de produto: os indicadores de eficiência servem para
comparar concorrentes e qualificar oportunidades — **não ranquear escola individual**
(não considera carga horária: mede intensidade de pessoal, não qualidade).

### `GET /v1/schools/{co_entidade}/competitors`
Comparação **municipal**: "Escolas privadas ativas no mesmo município e ano
censitário (MG)". Fonte `mart_competidores` (grão `co_entidade × nu_ano_censo`,
nível BAS); sem parâmetros de query (qualquer query string → 400), sem
paginação e ordenado por `nu_ano_censo ASC`. Cabeçalho
(`co_entidade`, `no_entidade`, `co_municipio`) vem do ano mais recente da
resposta.

Campos por ano: `qt_mat_bas`, `rank_mat_bas_municipio`,
`n_concorrentes_privados_municipio`, `n_concorrentes_com_matricula_bas`,
`n_concorrentes_{creche,pre,fund_ai,fund_af,med}_xself`, `lider_no_entidade`,
`lider_qt_mat_bas`, `gap_mat_bas_para_lider`. A mart não fornece lista nominal
de concorrentes, então a resposta **nunca** traz as escolas concorrentes por
nome.

Escola pública, inativa ou fora de MG → 404 `NAO_ENCONTRADO` com o universo no
detalhe; privada ativa sem matrícula BAS observada (portanto sem linha na mart)
→ 404 `NAO_ENCONTRADO` — ausência de dado nunca vira `0` concorrentes.
`gap_mat_bas_para_lider = 0` é medição válida (a própria escola lidera).
A unidade de comparação é o município e o ano censitário: não existe filtro
geográfico além de `co_municipio` e a resposta não traz lista nominal de escolas.

### `GET /v1/schools/{co_entidade}/enem`
Resultado do **ENEM por escola** (MG, 2024–2025), fonte
`mart_escola_resultado` (grão `co_entidade × nu_ano_censo`) — contrato `mvp-6`.
Lista plana ordenada por `nu_ano_censo ASC`, um item por linha do mart
(escola × ano) nas 18 colunas publicadas, sem paginação e sem parâmetros de
query (qualquer query string → 400). `data` é **array** `{data: [...], meta}`
como `/v1/referencias/razao-educacao`, sem `page`.

Campos por ano: identificação (`nu_ano_censo`, `co_entidade`, `sg_uf`,
`co_municipio`, `no_entidade`), `qt_participantes`, `is_sem_participante_enem`,
`is_abaixo_n_minimo`, `qt_nota_{cn,ch,lc,mt,redacao}` e
`media_{cn,ch,lc,mt,redacao}`.

**Sem cálculo.** Nada de média geral composta (só as 5 áreas publicadas), nada
de arredondar: as médias chegam com a precisão do mart. O piso N ≥ 10 e as
flags são do mart — a rota **não** reaplica a regra; repassa
`is_sem_participante_enem` (`qt_participantes = 0` é zero observado, médias
`null`) e `is_abaixo_n_minimo` (`qt_participantes < 10`, linha publicada com o N
e médias `null`). `NULL` nunca vira `0`: área sem piso de 10 notas sai `null`
mesmo com N total ≥ 10. `sg_uf` literal `MG` (sem parametrização de UF nesta
etapa).

`meta`: `ano_referencia` = ano mais recente da resposta, `etapa = bas` (rota sem
dimensão de etapa), `universo = escolas_privadas_ativas_em_mg` (privadas ativas
**com ensino médio** em MG), `fonte = {orgao: INEP, base: "microdados do ENEM",
tabela: "mart_escola_resultado"}`, `avisos: []` e `definicoes` com as 5 notas
metodológicas: `piso_n_minimo`, `participante_nao_matriculado`,
`ausencia_nao_e_zero`, `cobertura` (2024–2025 apenas) e `media_por_area` (sem
média geral).

**Decisão 404 × `200 data: []` (decisão 3 do card `t_1a065e57`, pela convenção
de `docs/contrato-respostas.md` R5):** escola fora do universo do mart
(pública, inativa, sem ensino médio — inclusive `of_med` desconhecido, tri-estado
— ou fora de MG) → **404 `NAO_ENCONTRADO`** com o universo no detalhe, como
`/competitors`; escola privada ativa com EM sem linha no mart (sem resultado
publicado) → 404; escola inexistente no recorte MG → 404. **Não existe
`200 data: []`** nesta rota: o front (`[ENEM-3]`) não chama a rota para escolas
fora do universo (renderiza "não se aplica" sem consulta) e o estado `data: []`
do bloco é defesa do front. Ausência de dado nunca vira `200` zerado.

**Custo:** `--dry_run` real (2026-12-21): **290 656 bytes** (0,3 MB) lidos —
alvo do card ≤ 1 MB (`tabela` de custo abaixo). O BigQuery fatura no mínimo
**10 MB por consulta** independentemente do volume lido.

### `GET /v1/schools/{co_entidade}/potencial`
Estimativa de gasto potencial por aluno e na escola, derivada no mart
`mart_potencial_escola` (grão `co_entidade × nu_ano_censo`) — contrato
`mvp-8` (card `t_1a424fa7`). `ano` opcional (mesma validação de `/indicators`:
inteiro): sem `ano` a série inteira (2020–2025, até 6 itens); com `ano`, 1 item.
Envelope `{data, meta}` (sem `page`): `data = {co_entidade, items[]}`, com
`items` ordenado por `nu_ano_censo` ASC — 1 item por ano, nas 14 colunas de
resposta:

`nu_ano_censo`, `status_estimativa`, `motivo_sem_raio`, `ticket_implicito_min`,
`ticket_implicito_max`, `ticket_implicito_anel_1_5`, `ticket_implicito_anel_3`,
`ticket_implicito_anel_5`, `razao_ticket_aneis`, `flg_divergencia_ticket_anel`,
`qt_mat_bas`, `is_qt_mat_bas_missing`, `estimativa_gasto_escola_min_mensal`,
`estimativa_gasto_escola_max_mensal`.

**Sem cálculo.** Pass-through puro (`row.get`) das 14 colunas: nenhum
`COALESCE`, nenhum arredondamento, nenhuma agregação — o ticket (R$/mês por
aluno) já vem do mart como faixa `min`–`max` entre os três anéis (1,5 / 3 / 5 km)
e a estimativa na escola (`ticket × qt_mat_bas`) também. `NULL` nunca vira `0`:
o estado vem discriminado em `status_estimativa` (6 valores do mart):
`sem_coordenada` e `precisao_insuficiente` (sem coordenada utilizável: `motivo_sem_raio`
e tickets/estimativas `null`), `ticket_implicito_nulo` (há anel, sem base de
cálculo: tudo `null`), `matricula_nao_informada` (`qt_mat_bas` `null` e
`is_qt_mat_bas_missing = true`; tem por aluno, sem estimativa na escola),
`sem_matricula` (`qt_mat_bas = 0` — zero observado, estimativa na escola
`null`) e `ok` (tem as duas). `qt_mat_bas` é o total oficial (`QT_MAT_BAS`,
nunca a soma de subetapas).

`meta`: `etapa = bas` (o número de alunos é o `QT_MAT_BAS` total),
`universo = escolas_privadas_ativas_mg`, `fonte = {orgao: INEP, base: "Censo
Escolar", tabela: "mart_potencial_escola"}`, `ano_referencia` = ano do item mais
recente da resposta, `avisos` com `POTENCIAL_RAIO_CENARIO` quando algum item do
recorte está `ok` (a leitura depende do raio — cenário de distância, não área
de captação) e `POTENCIAL_RAIO_SEM_COORDENADA` quando algum item está sem
coordenada utilizável (status 1/2). Nenhum aviso nasce de condição não
observada; sem `ano`, os códigos refletem a série inteira.

**Erros** (semântica de `/indicators`): `co_entidade` inválido → 422
`PARAMETRO_INVALIDO`; escola fora de `dim_escola` MG ou fora do universo do mart
(pública/inativa) → 404 `NAO_ENCONTRADO`; `ano` sem linha mas com série → 404
`ANO_FORA_DO_CONTRATO` com os anos disponíveis no detalhe; privada ativa sem
linha no mart → 404. **Uma consulta** em `mart_potencial_escola` (sem `JOIN`;
`qt_mat_bas` já vem no mart), `WHERE co_entidade = @co_entidade [AND
nu_ano_censo = @ano] ORDER BY nu_ano_censo ASC`; o caminho 404 faz as mesmas
consultas de checagem de `/indicators` (`get_school` + série quando há `ano`).
Não existe `200 data: []` nesta rota.

**Custo:** `--dry_run` real (2026-12-23, após o publish do `mvp-8`): com
`ano = 2025` **498 350 bytes** (0,5 MB; alvo do card ≤ 1 MiB) e a série sem
`ano` **2 923 442 bytes** (2,9 MB; alvo ≤ 4 MiB, teto 8 MiB). Piso faturado do
BigQuery = 10 MB por consulta. Ver "Custo por consulta" abaixo.

### `GET /v1/markets/{co_municipio}`
`ano` **obrigatório**, `etapa` opcional (sem ela, as 9 etapas do ano).
Município ausente de `dim_geografia` com `is_mg` → 404 `NAO_ENCONTRADO`;
`(município, ano[, etapa])` sem linha → 404 `ANO_FORA_DO_CONTRATO`.
Cada item traz `cobertura` (5 contagens de `mart_mercado`) e `concentracao[]`
(`mart_concentracao` do mesmo recorte, com `hhi`, `share_lider_pct`, `c4_pct`,
`soma_share_pct`, `recorte`, `nivel`, `n_competidores`).
`n_escolas_entraram`/`n_escolas_ativas_com_baseline`/`n_escolas_sairam` são NULL
no primeiro ano da série e continuam `null`.

**Eficiência e sigilo agregado (mvp-5, `t_f9b7b7d0`).** Cada item traz ainda os
**3** campos de eficiência do agregado municipal:

- `n_escolas_razao`: escolas que entraram no Σmat/Σdoc (contagem efetiva que o
  sigilo usa; `null` em etapa sem indicador — nunca `0` implícito);
- `razao_alunos_docente_vinculo`: Σ matrícula / Σ docentes por vínculo (não por
  pessoa) — `null` quando suprimida por sigilo ou em etapa sem indicador, nunca
  `0`;
- `is_sigilo_agregado`: `TRUE` = razão suprimida, `FALSE` = valor publicado **ou**
  etapa sem indicador, `null` = não avaliado. Tri-estado (`NULL ≠ FALSE ≠ 0`).

Regra de sigilo (feita no dbt, mínimo de 3 escolas): `n_escolas_razao` abaixo do
mínimo ⇒ `razao_alunos_docente_vinculo` vem `null`, `is_sigilo_agregado=true` e
`meta.avisos` traz `SIGILO_AGREGADO`. Etapa sem indicador (`prof`/`eja`/`esp`) ⇒
`is_sigilo_agregado=false` com `n_escolas_razao` nulo — ausência de indicador,
não "sem supressão". A API só repassa a linha: não recalcula, não mascara e não
converte `null` em `0`. A regra está declarada em
`meta.definicoes.sigilo_agregado`.

### `GET /v1/markets/{co_municipio}/share`
`ano` e `etapa` **obrigatórios**; `entidade_tipo` default `escola`;
`limit` default 50 (máx 200), `offset` máx 1000.
Ordenação `mat_entidade DESC NULLS LAST, id_entidade ASC`.
Denominadores do mercado são enviados uma vez em `data.mercado`
(`n_escolas_privadas`, `n_escolas_ativas`, `qt_mat_privada`, `qt_mat_total`),
lidos da linha de share e, sem linhas, de `mart_mercado` — nunca zero inventado.
Para `entidade_tipo=mantenedora`, `no_entidade` vem de `dim_mantenedora.no_grupo`
(B5) e `razao_social` de `dim_mantenedora.razao_social` (razão social da
mantenedora na Receita Federal — dados abertos do CNPJ, competência do arquivo
publicado; `null` quando a raiz não tem empresa na RFB). Para
`entidade_tipo=escola`, `razao_social` é sempre `null`. `n_unidades` é NULL
para escola; `no_entidade` pode ser NULL quando não há grupo identificado.
Escolas ausentes da tabela **não** são 0%.
Mercado existente sem linhas de share → `200` com `data.items: []`; mercado
inexistente → 404.

### `GET /v1/mantenedoras/{cnpj_raiz}`
Porta de entrada da mantenedora/rede (grupo econômico) — `A1` do plano.
`cnpj_raiz` = 8 dígitos como **string** (zero à esquerda preservado; nunca vira
número); fora do formato → 422 `PARAMETRO_INVALIDO`. Raiz não publicada em
`dim_mantenedora` → 404 `NAO_ENCONTRADO`.
A resposta traz **exatamente** as 6 colunas da dimensão
(`cnpj_raiz_mantenedora`, `no_grupo`, `razao_social`, `no_municipio_principal`,
`cnpj_completo_amostra`, `nu_ano_ultimo_registro`) e **nada é agregado**: nº de
escolas, matrícula e qualquer KPI da rede não são calculados na API (decisão
D1). A disponibilidade de métrica é respondida por `/share`.
`meta`: `universo = escolas_mg` (a dimensão inclui redes sem escola ativa),
`fonte.tabela = dim_mantenedora`, `ano_referencia = nu_ano_ultimo_registro`.
`razao_social` é a razão social da mantenedora na Receita Federal (dados
abertos do CNPJ, competência do arquivo publicado), repassada como está:
`null` quando a raiz não tem empresa na RFB — nunca um rótulo fabricado
(`meta.definicoes.razao_social`). `meta.definicoes.no_grupo` declara que
`no_grupo` é rótulo estável do censo (`'Rede CNPJ <raiz>'`) e **não** razão
social; ele é o fallback de exibição quando `razao_social` é `null`.

### `GET /v1/mantenedoras/{cnpj_raiz}/share`
Share da rede por CNPJ raiz (`A2`). `ano` **obrigatório** e ao menos um de
`etapa` ou `co_municipio`: sem `ano` ou sem o segundo filtro → 400
`PARAMETRO_INVALIDO` (sem segundo filtro o scan cresce sobre a mart inteira).
`etapa` fora do domínio → 422; `limit` default 50 (máx 200), `offset` máx 1000.
`entidade_tipo` **não é parâmetro**: o SQL fixa literalmente
`s.entidade_tipo = 'mantenedora'` e mandá-lo na query string responde 400 (fora
da allowlist do endpoint).
Item: `id_entidade`, `no_entidade` (= `dim_mantenedora.no_grupo` no JOIN),
`razao_social` (= `dim_mantenedora.razao_social` no JOIN; `null` quando a raiz
não tem empresa na RFB), `co_municipio`, `nu_ano_censo`, `etapa`, `n_unidades`,
`mat_entidade`, `share_privado_pct`, `share_total_pct`, `is_abaixo_porte` —
valores **como publicados** em `mart_market_share`, nunca recalculados.
Ordenação determinística `nu_ano_censo DESC, etapa ASC, co_municipio ASC`
(`NULLS LAST` escrito como `(col IS NULL), col`), `id_entidade ASC`; `has_more`
de `LIMIT L+1`; **sem** `page.total`.
`meta`: `universo = escolas_ativas_mg`, `fonte.tabela = mart_market_share`,
`definicoes.entidade_tipo = "linhas agregadas por CNPJ raiz
(mart_market_share.entidade_tipo='mantenedora')"`, `avisos` com
`IS_ABAIXO_PORTE` quando houver linha marcada.
Raiz inexistente → 404; raiz existente sem linha no recorte → **200** com
`data.items: []` e `page.returned = 0` (ausência ≠ zero).

### `GET /v1/mantenedoras/{cnpj_raiz}/resumo`
Série anual, unidades e oferta da rede (`V7-D R1`). **Duas** consultas
(`rede_serie` + `rede_unidades`): `mart_escola_indicadores` da rede
(`cnpj_raiz_mantenedora = @id`, `etapa = 'bas'` fixa, `NOT is_cnpj_generic`) ⟕
`mart_mercado` (série) e `LEFT JOIN mart_escola` do ano (oferta `of_*`). A
consulta da série faz ainda `LEFT JOIN dim_mantenedora` por
`cnpj_raiz_mantenedora = @id` para trazer `razao_social` (razão social da
mantenedora na Receita Federal, `null` quando a raiz não tem empresa na RFB) na
**mesma** consulta.
`cnpj_raiz` fora de `^\d{8}$` → **422** `PARAMETRO_INVALIDO` (`loc` path).
`co_municipio` opcional (`^31\d{5}$`; inválido → 422): ausente = recorte
**estadual (MG)**, presente = recorte municipal. `ano` opcional: ausente = maior
ano de `APP_ANOS_DISPONIVEIS` (`settings`); fora dessa lista → **404**
`ANO_FORA_DO_CONTRATO` (mesmo tratamento das outras rotas); fora de 2000–2100 →
422. Allowlist de query `MANTENEDORA_RESUMO_PARAMS = {"co_municipio", "ano"}`:
qualquer outro parâmetro → **400** `PARAMETRO_INVALIDO`.
Série vazia (nenhuma escola privada ativa de MG com a raiz em ano algum,
incluindo a raiz genérica `99999999`/`00000000`, que o `NOT is_cnpj_generic`
exclui; ou, no recorte municipal, nenhuma unidade no município em ano algum) →
**404** `NAO_ENCONTRADO` com **1 consulta** (a série). Raiz com série mas sem
unidade no `ano` pedido → **200** com `serie` completa e `unidades: []` (**2**
consultas).
`data`: `cnpj_raiz_mantenedora`, `razao_social` (`null` quando a raiz não tem
empresa na RFB), `co_municipio` (`null` no recorte estadual),
`ano_referencia`, `serie[]` (1 item por `nu_ano_censo` em que a rede tem escola
privada ativa em MG, ascendente) e `unidades[]` (do `ano_referencia`, ordem
`qt_mat_bas DESC NULLS LAST, co_entidade ASC`, escrito como
`(i.qt_mat_bas IS NULL), i.qt_mat_bas DESC, i.co_entidade ASC`).
`serie[]`: comuns `nu_ano_censo`, `mat_rede` (Σ `qt_mat_bas`; `null` se todas
nulas — nunca 0), `n_unid`, `n_unid_com_mat`, `n_unid_missing`; municipal
`qt_mat_privada`, `n_escolas_privadas`; estadual `mat_rede_coberta`, `n_mun`,
`qt_mat_privada_mg`, `n_mun_denominador_nulo`, `municipio_maior`
(`{co_municipio, no_municipio, mat_rede}` do município de maior `mat_rede` do
ano, `null` quando não há).
`unidades[]`: `co_entidade`, `no_entidade`, `co_municipio`, `no_municipio`,
`qt_mat_bas`, `is_qt_mat_bas_missing`, `crescimento_yoy_pct`,
`share_privado_pct`, `is_abaixo_porte`, `rank_mat_municipio` (valores da mart
**como publicados**, não recalculados), os 7 `of_*` como `bool | null`
(tri-estado: `1` → true, `0` → false, `NULL` → null) e `is_oferta_desconhecida`
(`null` quando a unidade não tem linha em `mart_escola` no ano — **nunca**
`false`). O recorte municipal projeta `i.co_municipio`/`i.no_municipio` da
própria linha de indicadores (sem JOIN extra) para o item ter a mesma forma nos
dois recortes.
`share_privado_pct` e `variacao_pct` são **calculados no serviço** com as
regras 3.3 de `rede.md` / macros `inep_pct_porte` e `inep_growth_pct`
(`panorama_escola/dbt/macros/inep_analitica.sql`, piso de porte
`PORTE_MINIMO_MATRICULA = 10`): share = municipal `mat_rede ÷ qt_mat_privada`,
estadual `mat_rede_coberta ÷ qt_mat_privada_mg`, com clamp em [0, 100];
variação = `100 × (t − t−1) ÷ t−1` sobre `mat_rede`, sem clamp. Numerador ou
denominador `NULL`, denominador `≤ 0` ou numerador abaixo do porte → `null`
(nunca 0). No recorte estadual, município com escola privada e `qt_mat_privada`
nulo fica fora do numerador **e** do denominador, e `n_mun_denominador_nulo`
declara quantos.
`meta`: `universo = privadas_ativas_mg`, `etapa = "bas"`, `ano_referencia`,
`fonte.tabela = mart_escola_indicadores`, `definicoes.share_rede` (texto
conforme o recorte) e `definicoes.variacao_anual`, `contract_version = mvp-5`.
Não há `page` (não é endpoint de lista). `200` com `ETag`; `If-None-Match`
igual → `304` (mecanismo existente de `core/http_cache.py`).
Paridade viva contra `panorama-escola-staging` (2026-12-17): SESI `03773834`
em BH → `mat_rede` 4133…4984, `n_unid` 7 em 2025, share 2025 =
`2.892259839138357` % (idêntico ao `share_privado_pct` de
`/v1/mantenedoras/03773834/share?ano=2025&etapa=bas&co_municipio=3106200`);
estadual → `mat_rede` 18313…23217, `n_unid` 42, `n_mun` 31,
`n_mun_denominador_nulo` 3; SENAI `03773700` → 51 unidades em 2025;
`00000001` → 404.

### `GET /v1/municipios/{co_municipio}/contexto`
Contexto populacional e de renda do município (`t_d070bbf0`), a partir de
`mart_contexto_municipio`: **29 colunas**, grão de 1 linha por município × ano
de referência. A rota não tem parâmetro de query — `ano` **não** existe como
filtro: `ORDER BY nu_ano_referencia DESC LIMIT 1` serve a linha mais recente.
Qualquer query string (`ano`, `etapa`, `limit`...) responde **400**
`PARAMETRO_INVALIDO` por estar fora da allowlist (regra 1).
`co_municipio` = 7 dígitos com prefixo 31; fora do formato → **422**
`PARAMETRO_INVALIDO` com `errors[0].loc = ["path", "co_municipio"]` (regra 6).
Município sem linha na mart → **404** `NAO_ENCONTRADO` — ausência de contexto
não vira `200` com zeros.
`data` traz exatamente as colunas publicadas, **sem** `page`: população por
faixa etária (`pop_total`, `pop_0_4` … `pop_70_mais`), `pop_5_14`,
`qt_responsaveis_dpp`, `renda_responsavel_media`/`_mediana`, `pop_estimada` +
`nu_ano_estimativa` e os 9 `fonte_*`/`sha256_*`. **NULL ≠ 0**: campo sem dado
sai `null`; não há `COALESCE` nem default numérico. Nada é agregado na API:
`pop_5_14` (`pop_5_9 + pop_10_14`) já vem derivada da mart e é o único campo
derivado de faixa etária. A resposta **não** publica `renda_per_capita`,
`pop_0_5`, `pop_6_10` nem `pop_11_14`: a mart não tem essas colunas e derivá-las
seria aritmética sobre renda/população. `renda_responsavel_*` é rendimento do
responsável **com rendimento**, não renda per capita. `pop_estimada` é da série
de Estimativas (`nu_ano_estimativa` próprio), distinta do Censo Demográfico
2022 — os anos não são comparáveis.
`meta`: `universo = municipios_mg`, `ano_referencia = nu_ano_referencia`,
`etapa = null` e `cobertura = null` (uma linha, sem agregado a cobrir),
`fonte = {orgao: IBGE, base: Censo Demográfico 2022, tabela:
mart_contexto_municipio}` e `definicoes` com as 5 chaves semânticas (`pop_5_14`,
`pop_15_19`, `renda_responsavel_media`, `renda_responsavel_mediana`,
`pop_estimada`).

### `GET /v1/referencias/razao-educacao`
Tabela de **referência nacional** da POF/IBGE (`t_38ccca44`), a partir de
`dim_razao_educacao`: razão despesa-educação/renda por classe de renda, nas
edições `2024-2025` e `2017-2018`. O grão publicado é
`(edicao, classe_ordem)` — **14 linhas** (2 edições × 7 classes), em **lista
plana, sem paginação**: `data` é um array de itens e a resposta **não** tem
`page`. A `LIMIT` da consulta é uma trava de segurança (`row_cap`), não um
cursor.
Filtro opcional `edicao` no formato `^\d{4}-\d{4}$` (`2024-2025`): é o único
parâmetro aceito. Fora do formato → **400** `PARAMETRO_INVALIDO` com
`errors[0].loc = ["query", "edicao"]`; `ano` e `etapa` **não existem** nesta
rota (a edição cobre dois anos e não há recorte geográfico) e qualquer query
string fora da allowlist responde **400** (regra 1).
Edição com formato válido e **não publicada** (`1999-2000`) → **200** com
`data: []`: ausência legítima, como a busca por nome sem resultado — não é
erro e não vira `404`.
Ordenação determinística: `ORDER BY edicao DESC, classe_ordem ASC` (edição mais
recente primeiro; classes da menor para a maior renda).
`data` traz as **31 colunas** de `dim_razao_educacao`, sem cálculo nenhum na
API: identificação (`edicao`, `fl_edicao_calibracao`, `classe_ordem`,
`classe_rotulo`), limites de renda e a renda/despesa médias
(`renda_lim_inf_brl`, `renda_lim_sup_brl`, `renda_media_mensal_brl`,
`despesa_educacao_media_mensal_brl`, `razao_educacao_renda`), as contagens
(`qt_familias_expandida`, `qt_ucs_amostra`), a data de referência dos preços
(`data_referencia_precos`), o mapeamento para o Censo (`faixa_censo_id`,
`censo_lim_inf_brl`, `censo_lim_sup_brl`) e as referências de salário mínimo
(`sm_ref_pof_brl`, `sm_ref_censo_brl`). **NULL ≠ 0**: `razao_educacao_renda` é
`null` quando algum termo é `null` ou quando a renda é ≤ 0; nada é convertido
em 0 nem arredondado.
`data_referencia_precos` é **STRING** no serving e sai como `str | None` em ISO
`YYYY-MM-DD`: `2017-2018` traz `"2018-01-15"` e `2024-2025` traz `null` (data
não confirmada em fonte oficial). A API **não** converte para `date` e **não**
preenche default. Quando alguma linha devolvida tem `null`, `meta.avisos`
recebe `PRECOS_SEM_DATA_REFERENCIA`.
As 14 colunas de proveniência (`fonte_*` e `sha256_*`) saem **planas, com o
nome do serving**, sem `COALESCE` e sem agrupar em objeto: são URL, membro e
aba do IBGE mais o SHA-256 do ZIP e do membro — a evidência auditável de que o
número foi lido, não recalculado pela API.
`meta`: `universo = pof_brasil` (o dado é **Brasil**, não municipal),
`ano_referencia = null` e `etapa = null` (a edição cobre dois anos e vai no
dado), `cobertura = null` (sem agregado a cobrir),
`fonte = {orgao: IBGE, base: POF, tabela: dim_razao_educacao}` e `definicoes`
com as 5 chaves metodológicas: `razao_educacao_renda`, `conceito_renda`
(rendimento total + não monetário + variação patrimonial na POF × rendimento
nominal monetário no Censo — a equivalência em SM alinha cortes, não
conceitos), `faixa_censo_id`, `fl_edicao_calibracao` e `proveniencia`.
A rota é **pública**: a v1 não tem autenticação por rota (o gate é o IAM do
Cloud Run) e criar uma rota "interna" exigiria um mecanismo que não existe. O
que protege o uso é a documentação metodológica obrigatória em
`meta.definicoes` — em especial `conceito_renda` e `faixa_censo_id`, que
impedem ler a razão da POF como indicador municipal.

## Decisões de implementação (registradas)

1. **Busca por nome com `STRPOS`, não `LIKE`.** O BigQuery Standard SQL não
   aceita a cláusula `ESCAPE` do `LIKE` (verificado por dry-run: `Syntax error:
   Expected end of input but got keyword ESCAPE`). `STRPOS(no_escola_busca,
   @q) > 0` mantém o "contém" e trata `%`/`_` como texto literal, o que remove
   a necessidade de escaping. A coluna `no_escola_busca` já vem normalizada do
   serving (macro dbt `no_escola_busca`: `upper` + sem acento + espaços
   colapsados) e o termo é normalizado em Python pela mesma regra
   (`core/texto.normalizar_busca`) — nenhum `LOWER`/`NORMALIZE` em SQL, para a
   regra não existir em dois lugares (card `t_b69acec0`, M1).
2. **`NULLS LAST` explícito.** A ordenação fixa é escrita como
   `(coluna IS NULL), coluna ...` para não depender de suporte a `NULLS LAST`.
3. **`indicators` faz duas consultas allowlist** (`mart_escola_indicadores` e
   `mart_competidores`) e junta por `nu_ano_censo` em vez de um `LEFT JOIN` com
   prefixos de coluna. `meta.fonte.tabela` aponta a tabela primária.
4. **`mart_escola_indicadores` não tem colunas `of_*`** (confirmado no dataset):
   a oferta tri-estado é exposta em `/v1/schools` e `/history`, e em
   `/indicators` fica só `is_oferta_desconhecida`.
5. **Flags de rendimento não são 1:1 com as taxas.** O mart publica 6 flags
   (`is_tx_aprov_{fund_t,fund_ai,fund_af,med_t}_missing`,
   `is_tx_reprov_fund_t_missing`, `is_tx_aband_fund_t_missing`); não existem
   `is_tx_reprov_fund_ai_missing`, `is_tx_aband_med_t_missing` etc.
6. **`universo = escolas_mg`** em `/v1/schools` e `/history`: `dim_escola` e
   `mart_escola` incluem escolas não ativas, então reutilizar
   `escolas_ativas_mg` seria incorreto.
7. **`meta.etapa = null`** quando a resposta cobre as 9 etapas de um mercado:
   `bas` ali seria mentira (resposta não é só o total oficial).
8. **Validação de schema no startup** compara apenas nome + tipo das colunas
   usadas pela API (colunas novas não derrubam o boot; coluna faltando ou tipo
   trocado derrubam — falha fechada). Tipos de `INFORMATION_SCHEMA` são
   normalizados (`INT64→INTEGER`, `FLOAT64→FLOAT`, `BOOL→BOOLEAN`).
9. **`/competitors` reusa a linha de `mart_competidores` já usada por
   `/indicators`.** O schema `Competicao` virou `schemas/competitors.py` e é
   importado pelos dois endpoints (re-exportado de `schemas/indicators.py`), e o
   mapeamento linha→campos é uma função só, em `services/schools.py`. Assim os
   dois payloads não divergem quando a mart mudar. O endpoint é comparação
   municipal: `meta.definicoes.competidores` carrega a definição obrigatória e
   não há campo, filtro ou parâmetro de proximidade/raio.
10. **Mantenedora é entidade, não agregado.** `/v1/mantenedoras/{cnpj_raiz}`
    devolve a linha de `dim_mantenedora` e **nenhum** KPI da rede: contagem de
    escolas, matrícula somada e share médio não existem nessa rota. Fazer
    `COUNT`/`SUM`/`GROUP BY` ali seria transformar a dimensão em painel e sair do
    escopo do `mvp-5`; o caminho para métrica é `/share`, que entrega as linhas
    já agregadas da mart (`t_b50f6af9`, D1).
11. **`entidade_tipo` é literal no share da rede.** Em
    `/v1/mantenedoras/{cnpj_raiz}/share` o predicado
    `s.entidade_tipo = 'mantenedora'` é constante de código e a allowlist de
    query string não tem `entidade_tipo` (mandá-lo responde 400). No endpoint
    municipal (`/v1/markets/{co}/share`) ele continua sendo parâmetro — são
    rotas diferentes, com contratos diferentes.
12. **`no_grupo` não é razão social.** É rótulo estável do censo
    (`'Rede CNPJ <raiz>'`), publicado assim pelo `dim_mantenedora`. A API expõe
    essa definição em `meta.definicoes.no_grupo` para o campo não ser vendido
    como nome da empresa. A razão social vem da Receita Federal (dados abertos
    do CNPJ) na coluna `dim_mantenedora.razao_social` (`mvp-7`, card
    `t_91a67e85`), exposta como `razao_social` (`null` quando a raiz não tem
    empresa na RFB) e declarada em `meta.definicoes.razao_social`; `no_grupo`
    fica como fallback de exibição na web.

13. **`/v1/meta` não é cacheado pelo middleware.** O corpo depende do run
    publicado (`meta_publicacao`), que muda sem `DATA_VERSION`/`APP_BUILD`; por
    isso o handler responde `Cache-Control: no-store` e o `HttpCacheMiddleware`
    não guarda a resposta no LRU nem emite `ETag`. O snapshot continua em cache
    in-process pelo TTL de `API_META_REFRESH_SECONDS`.
14. **Anos do seletor vêm do snapshot publicado.** `web/routes.py`,
    `web/dados.py`, `services/recorte.py` e `services/indice.py` usam a lista
    resolvida por `dados.anos()` (snapshot > `APP_ANOS_DISPONIVEIS`); o env virou
    fallback explícito, sinalizado por `ANOS_DE_FALLBACK_ENV`. Nenhum endpoint
    dependia de `/v1/markets` para isso — a correção do diagnóstico está aqui.
15. **Detalhe da escola reusa o mapper e a projeção da lista não muda**
    (`t_eed1c14b`). `SchoolDetail` é `School` + 6 campos e `_school_detail()`
    parte de `_school()` — não existe segundo mapper dos mesmos campos. A
    projeção de `/v1/schools` continua com as **25** colunas
    (`queries.DIM_ESCOLA_SELECT` exclui `DIM_ESCOLA_DETAIL_ONLY`): expor as
    novas ali mudaria o contrato da lista, que o card declara fora de escopo.
    O detalhe projeta as 31 (`DIM_ESCOLA_DETAIL_SELECT`).
16. **String vazia do serving vira `null` nos campos novos.** `dim_escola`
    publica `''` em `tp_localizacao_diferenciada`; `''` não é dado (R2). A
    normalização fica no mapper do detalhe e **não** toca nos campos
    compartilhados com a lista, cujo contrato não pode mudar.
17. **Contexto municipal é rota dedicada, não enriquecimento de `/markets`**
    (`t_d070bbf0`). `GET /v1/municipios/{co_municipio}/contexto` responde uma
    linha de `mart_contexto_municipio`, que difere de `/markets` em tudo o que
    importa: grão (município × ano de **referência**, não × etapa), fonte (IBGE
    — Censo Demográfico 2022 — e não INEP/Censo Escolar), universo
    (`municipios_mg`) e ano (2022, o do censo demográfico, não `nu_ano_censo`).
    Juntar as duas coisas faria `/markets` carregar um scan de outra tabela por
    etapa. O **ano não é parâmetro**: a mart tem uma linha por ano e a rota
    serve a mais recente (`ORDER BY nu_ano_referencia DESC LIMIT 1`), sem
    agregar; mandar `ano` na query string é 400 por estar fora da allowlist.
    `pop_estimada`/`nu_ano_estimativa` ficam em **colunas próprias** porque são
    da série de Estimativas (2026), não do Censo 2022 — empilhá-las em
    `pop_total` misturaria séries de anos diferentes. `meta.definicoes` publica
    as **5** chaves do card (o card agrupa as duas de renda como uma definição
    cada), incluindo `pop_5_14` como único derivado de faixa etária e
    `pop_15_19` como proxy que superestima 15–17. Município sem linha na mart
    responde **404** — ausência não vira `200` com zeros.
18. **Tabela de referência da POF é rota própria, lista plana e pública**
    (`t_38ccca44`). `GET /v1/referencias/razao-educacao` não é endpoint de
    escola nem de município: o grão é `(edicao, classe_ordem)` (14 linhas), a
    fonte é a POF/IBGE e o universo é o **Brasil** (`universo = pof_brasil`).
    Por isso o caminho é `/v1/referencias/*` — morar em `/v1/municipios/*`
    sugeriria um recorte geográfico que o dado não tem, e juntá-lo a `/markets`
    misturaria fontes e grãos. Sem paginação: a resposta é `{data, meta}` com
    `data` array, e a `LIMIT` da consulta é trava de segurança
    (`RAZAO_EDUCACAO_ROW_CAP`), não cursor — um `page` implicaria um total que
    não existe. **`edicao` fora do formato responde 400**, e não o 422 da regra
    6: o card fixa 400 para este parâmetro de query, e o 422 da regra 6 vale
    para os parâmetros de **path** (`co_entidade`, `co_municipio`), validados
    pelos helpers respectivos. A edição é o identificador da pesquisa (cobre
    dois anos), então `ano` não existe como filtro; edição válida e não
    publicada é **200** com `data: []` — ausência legítima, não erro.
    `data_referencia_precos` fica **STRING** em ISO, sem conversão para `date`
    e sem default: o `null` da edição `2024-2025` é informação (data não
    confirmada em fonte oficial), e `meta.avisos` o sinaliza com
    `PRECOS_SEM_DATA_REFERENCIA` em vez de inventar uma data. As colunas
    `fonte_*`/`sha256_*` saem **planas**, sem `COALESCE` e sem objeto
    agrupado: são o pino auditável de que o número foi lido do insumo do IBGE,
    não recalculado pela API. A rota é pública porque a v1 não tem
    autenticação por rota (o gate é o IAM do Cloud Run); o que protege o uso é
    `meta.definicoes` (`razao_educacao_renda`, `conceito_renda`,
    `faixa_censo_id`, `fl_edicao_calibracao`, `proveniencia`).
19. **`/resumo` é a vista da rede em duas consultas, não o share por ano**
    (`V7-D R1`, card `t_72c36f4f`). A série (municipal ou estadual) e as
    unidades do ano saem de `mart_escola_indicadores` (+ `mart_mercado` /
    `mart_escola` no JOIN), com `etapa = 'bas'` fixa e `NOT is_cnpj_generic`
    nas duas: o universo é `privadas_ativas_mg` e a raiz genérica fica fora
    (404). O share e a variação anual são calculados no serviço com as regras
    3.3 de `rede.md` (porte mínimo 10), não lidos de `mart_market_share` —
    montar a série pela rota `/share` custaria uma chamada por ano (6 × 30 MiB
    = 180 MiB contra 60 MiB desta rota). `n_mun_denominador_nulo` é explícito
    porque o share estadual não é completo (3 municípios sem total privado em
    2025). O recorte municipal projeta `co_municipio`/`no_municipio` da própria
    linha de indicadores (sem JOIN extra) para o item de unidade ter a mesma
    forma nos dois recortes; `municipio_maior` usa `ROW_NUMBER` sobre a mesma
    leitura (`no_municipio` de `mart_escola_indicadores`, `NULLS LAST` no
    desempate). Nada de `expected_schema.py` mudou: todas as colunas já estão
    em `_MART_ESCOLA_INDICADORES`, `_MART_ESCOLA` e `_MART_MERCADO`.
20. **Eficiência estende os endpoints existentes, sem rota nova**
    (`t_517adc32`, `t_f9b7b7d0`). As 41 colunas entram em
    `/v1/schools/{co_entidade}/indicators` (38) e `/v1/markets/{co_municipio}`
    (3) porque o grão é o mesmo dos endpoints — escola × ano Censo e
    município × ano Censo × etapa — e o `SELECT` é derivado de
    `EXPECTED_COLUMNS` (`queries._columns`), então a projeção acompanha o
    schema sem um segundo caminho de consulta. Nenhuma rota, parâmetro ou
    tabela nova.
21. **`BIGINT` do contrato vira `INTEGER` na API** (normalização de
    `INFORMATION_SCHEMA`). `n_escolas_razao` chega do serving como INT64 e o
    `INFORMATION_SCHEMA` o reporta assim; a normalização de tipos do startup
    (decisão 8) traduz `INT64 → INTEGER` e o campo é declarado `int | None`
    (`INTEGER`), como os demais contadores — sem conversão de valor nem
    mudança no contrato de dados.
22. **Razão por etapa aproximada, sem rota nova** (`t_fb487c9d`). Os 30 campos
    flat por etapa (`razao_alunos_docente_aprox_<etapa>`, `tem_*` e as 4 flags
    D3) entram em `/v1/schools/{co_entidade}/indicators` a partir de
    `fato_escola_etapa_ano`, com projeção mínima derivada de
    `EXPECTED_COLUMNS` (9 das 43 colunas — projetar todas passa do teto de
    256 MB). A consulta é sempre por ano (`co_entidade` + `nu_ano_censo` + as 5
    etapas fixas): sem `ano` na query vale o ano de referência da resposta e os
    demais itens da série ficam com esses campos `null` (ano não consultado).
    `fato_escola_etapa_ano` entra no `expected_schema.py` (validação de startup
    fail-closed). `bas` continua vindo de `mart_escola_indicadores`, inalterado.
23. **ENEM por escola é rota dedicada, lista plana e pass-through** (`t_1a065e57`).
    `GET /v1/schools/{co_entidade}/enem` lê `mart_escola_resultado` (contrato
    `mvp-6` publicado no serving em 2026-12-21, geração 13) e devolve `data`
    **array** (sem `page`), um item por linha do mart nas 18 colunas publicadas,
    ordenado por `nu_ano_censo` ASC — mesmo formato da lista plana de
    `/v1/referencias/razao-educacao`, não o objeto com `items` de
    `/history`/`/competitors`. **Nenhum cálculo na API:** não há média geral
    composta, nenhum arredondamento e nenhum `COALESCE`; o piso N ≥ 10 e as
    flags (`is_abaixo_n_minimo`, `is_sem_participante_enem`) vêm do mart e são
    repassados. A tabela entra em `expected_schema.py` (fail-closed: ausência
    derruba o boot), a projeção é `_columns("mart_escola_resultado")` e a
    consulta tem `sg_uf = 'MG'` literal (sem UF parametrizada nesta etapa).
    `meta.universo` é o literal do card, `escolas_privadas_ativas_em_mg` (recorte
    com ensino médio, mais estreito que `privadas_ativas_mg`), e `meta.fonte.base`
    é `microdados do ENEM` (o dado não é do Censo Escolar). Decisão 3 (404 ×
    `200 data: []`): fora do universo (pública, inativa, sem EM — inclusive
    `of_med` desconhecido — ou fora de MG) → **404 `NAO_ENCONTRADO`** com o
    universo no detalhe, pela convenção R5 de `docs/contrato-respostas.md` e
    igual a `/competitors`; privada ativa com EM sem linha → 404.
    `200 data: []` não existe nesta rota (o front `[ENEM-3]` não consulta escolas
    fora do universo). O caminho 404 da escola de MG faz 2 consultas
    (`get_school_enem` + `get_school`), como `/competitors`. O **bump** da versão
    declarada (`mvp-5` → `mvp-6`/`mvp-7`) **não** entra neste card: é o mesmo
    trabalho de 21 arquivos de `t_51b49fa2` e o contrato publicado hoje é
    `mvp-7` (não `mvp-6`), então o bump precisa do seu próprio card com o alvo
    correto.
24. **Potencial do entorno é rota dedicada, pass-through puro e uma consulta**
    (`t_1a424fa7`). `GET /v1/schools/{co_entidade}/potencial` lê
    `mart_potencial_escola` (contrato `mvp-8` publicado no serving em
    2026-12-23, geração 14, 16 colunas) com `ano` opcional (mesma validação de
    `/indicators`): sem `ano`, a série inteira (2020–2025); com `ano`, 1 item.
    Envelope `{data, meta}` com `data = {co_entidade, items[]}` (sem `page`),
    `items` ordenado por `nu_ano_censo` ASC, 14 colunas de resposta **sem
    cálculo**: nenhum `COALESCE`, nenhum arredondamento, nenhuma agregação —
    `is_geocode_utilizavel` fica fora da projeção (redundante com
    `status_estimativa`) e `co_entidade` sai no `data`. `meta.universo` é o
    literal do card, `escolas_privadas_ativas_mg`; `meta.etapa = bas`;
    `meta.fonte.tabela = mart_potencial_escola`; `meta.avisos` traz
    `POTENCIAL_RAIO_CENARIO` quando algum item do recorte está `ok` e
    `POTENCIAL_RAIO_SEM_COORDENADA` quando algum está em status 1/2
    (`sem_coordenada`/`precisao_insuficiente`). A tabela entra em
    `expected_schema.py` (16 colunas, fail-closed no boot). Erros na semântica
    de `/indicators`: fora do recorte MG ou fora do universo → 404
    `NAO_ENCONTRADO`; `ano` sem linha mas com série → 404
    `ANO_FORA_DO_CONTRATO`; o caminho 200 faz **uma** consulta e nunca existe
    `200 data: []`. `scripts/dry_run_templates.py` mede os dois caminhos
    (`school_potencial` com `ano`, teto 1 MiB; `school_potencial_serie` sem
    `ano`, teto 8 MiB). O bump da versão declarada (`mvp-5`) não entra neste
    card (mesma decisão 23).

## Custo por consulta (dry-run contra `panorama-escola-staging`, sem faturamento)

| consulta | bytes |
|---|---|
| `share` (escola ou mantenedora) | 181,1 MB |
| `school_detail` (`dim_escola`, 31 colunas) | **113 490 449 bytes** (113,5 MB) |
| busca `q` / por `co_municipio` / por `co_entidade` (`dim_escola`) | 152,4 MB |
| busca `q` (`STRPOS(no_escola_busca, @q)`, pós-M1 — card `t_b69acec0`) | **109,7 MB** (109 729 772 bytes; teto 268 435 456) |
| `history` | 123,0 MB |
| `concentracao` | 41,3 MB |
| `mantenedora_share` (`ano` + `etapa`) | **25,2 MB** (25 185 335 bytes) |
| `rede_serie` / `rede_unidades` (`/v1/mantenedoras/{cnpj_raiz}/resumo`, `V7-D R1`) | **31 457 280 bytes faturados cada** (10 053 781 / 6 095 091 / 10 672 067 / 5 709 987 processados; vista = 62 914 560 faturados) — jobs reais `--nouse_cache` de 17/12/2026 |
| `indicators` (runtime, 82 colunas) | **15 910 375 bytes** (15,9 MB) — medido em 2026-12-15 (card `t_517adc32`); baseline runtime 14 549 471 bytes (44 colunas) |
| `school_etapa_razao` (`fato_escola_etapa_ano`, 9 colunas, escola × ano) | **218 406 865 bytes** (218,4 MB) — `--dry_run` de 2026-12-20 (card `t_fb487c9d`), teto 268 435 456 bytes; sem o filtro de `nu_ano_censo` o scan é ~1,56 GB e estoura o teto |
| `school_enem` (`mart_escola_resultado`, 18 colunas, escola × ano) | **290 656 bytes** (0,3 MB; alvo do card ≤ 1 MiB) — `--dry_run` de 2026-12-21 (card `t_1a065e57`), teto do script 1 048 576 bytes; mínimo faturado do BigQuery = 10 MB por consulta |
| `school_potencial` (`mart_potencial_escola`, com `ano = 2025`) | **498 350 bytes** (0,5 MB; alvo do card ≤ 1 MiB, teto duro do script 1 048 576 bytes) — `--dry_run` de 2026-12-23 (card `t_1a424fa7`), pós-publish do `mvp-8`; mínimo faturado de 10 MB por consulta |
| `school_potencial_serie` (`mart_potencial_escola`, sem `ano`) | **2 923 442 bytes** (2,9 MB; alvo do card ≤ 4 MiB, teto duro do script 8 388 608 bytes) — `--dry_run` de 2026-12-23 (card `t_1a424fa7`); o dry-run não desconta a poda por cluster, mede a tabela inteira |
| `school_evolution` (`mart_escola`, 9 colunas) | **19 106 592 bytes** (19,1 MB) |
| `market` (runtime) | **2 503 989 bytes** (2,5 MB) — medido em 2026-12-17 (card `t_f9b7b7d0`); `market_concentration` no mesmo dry-run = 4 630 469 bytes |
| `competidores` | 14,6 MB |
| `meta_publicacao` (snapshot de `/v1/meta`) | 13.049.783 bytes (13,0 MB) |
| `mantenedora` (lookup em `dim_mantenedora`) | **8,8 MB** (8 827 382 bytes) |
| `municipio` | 1,2 MB |
| `contexto_municipio` (`mart_contexto_municipio`, 29 colunas) | **529 750 bytes** (0,5 MB; alvo ≤ 2 MiB) — baseline do planejamento (529 750 B, 2026-12-06) confirmado pelo `--dry_run` de 2026-12-07 (`t_d070bbf0`) |
| `school_location` (`dim_escola_geolocalizacao`, 11 colunas) | **1 850 903 bytes** (1,9 MB) |
| `school_exists` (`mart_escola`, projeção mínima) | **13 919 749 bytes** (13,9 MB) |
| `razao_educacao` / `razao_educacao_edicao` (`dim_razao_educacao`, 31 colunas) | **15 742 bytes** (0,02 MB; alvo ≤ 1 MiB, teto duro 8 MiB) — **idêntico com e sem** filtro de `edicao` (tabela de 14 linhas); `--dry_run` de 2026-12-07 (`t_38ccca44`), igual ao baseline do planejamento |

Os dois valores em **negrito** foram medidos em 2026-12-01 (card `t_b50f6af9`)
na seção `consultas do /v1` de `scripts/dry_run_templates.py`, que faz dry-run
das consultas reais de `repositories/queries.py`:

```bash
GCP_PROJECT=panorama-escola-staging BQ_SERVING_DATASET=panorama_serving \
BQ_LOCATION=us-central1 .venv/bin/python scripts/dry_run_templates.py
```

O `share` da rede foi medido **sem** `co_municipio` (só `ano` + `etapa`), que é
o caso mais largo da rota: 25,2 MB, bem abaixo do gatilho de revisão de 192 MB.

O `school_detail` foi medido em 2026-12-04 (card `t_eed1c14b`): **113 490 449
bytes** (113,5 MB), abaixo do teto de 256 MB e do gatilho de 192 MB. A projeção
da lista (`DIM_ESCOLA_SELECT`, 25 colunas) não foi alterada neste card — a linha
de 152,4 MB é a medição anterior dessa projeção e a de 109,7 MB é a da busca
pós-M1 (`t_b69acec0`). As 6 colunas do detalhe são a diferença de projeção; o
custo é cobrado pelas colunas lidas, não pelas linhas devolvidas.

O `meta_publicacao` foi medido em 2026-12-01 (card `t_a47b53c7`) pelo mesmo
`dry_run_templates.py`: `13.049.783` bytes, abaixo do teto de 256 MB. É a
leitura mais frequente da API em número de requisições, mas **não** por
requisição: um snapshot por instância a cada `API_META_REFRESH_SECONDS`
(default 300 s), com refresh *single-flight* — N requisições concorrentes com o
TTL vencido geram **uma** consulta.

O `indicators` e o `market` foram remedidos em **runtime** pelo mesmo
`dry_run_templates.py` (linhas novas de `production_queries`, que espelham o
`SELECT` real do endpoint) contra `panorama-escola-staging`: `indicators` em
2026-12-15 (card `t_517adc32`), **15 910 375 bytes** com as 82 colunas (eram
14 549 471 bytes com as 44 anteriores; o valor antigo de 21,8 MB media o
template legado, não o runtime) e `market` em 2026-12-17 (card `t_f9b7b7d0`),
**2 503 989 bytes** — `market_concentration` no mesmo dry-run deu
**4 630 469 bytes**. O `indicators` fica abaixo do gatilho de 40 MiB
(`41 943 040` bytes) e o `market` abaixo do teto de 32 MiB (`33 554 432` bytes).

`school_enem` (ENEM por escola, card `t_1a065e57`) foi medido no
`dry_run_templates.py` de 2026-12-21 com `co_entidade = 31000000`: **290 656
bytes** (0,3 MB), abaixo do alvo do card (1 MiB = `1 048 576` bytes, teto
duro do script) e de qualquer teto global. A view tem 1 624 linhas publicadas
(2024–2025) e a consulta é o pass-through das 18 colunas com filtro por escola:
o custo é dominado pela leitura das colunas do filtro, não pela projeção. O
`--dry_run` real com `co_entidade = 31000001` deu o mesmo valor
(`290 656` bytes). O **mínimo faturado** do BigQuery (10 MB por consulta) vale
mesmo assim para uma requisição — o dry-run não fatura.

`school_etapa_razao` (razão aproximada por etapa, card `t_fb487c9d`) foi medido
no `dry_run_templates.py` de 2026-12-20 com `co_entidade = 31000000` e
`nu_ano_censo = 2025`: **218 406 865 bytes** (218,4 MB), abaixo do teto global
de 256 MB (`268 435 456` bytes) e do gatilho de revisão de 192 MB já superado
pelo detalhe da escola. A view é particionada por `nu_ano_censo`: o filtro de
ano é obrigatório — sem ele o dry-run fica em ~1,56 GB e o job falha no teto
(`queries.school_etapa_razao` não tem forma sem `ano`). Variantes medidas no
mesmo dry-run: só `co_entidade` + `ano` = 176 978 377 bytes (a coluna
`co_entidade` domina o scan da partição), valor único = 181 938 601 bytes e a
projeção de 9 colunas = 218 406 865 bytes; restringir a `etapa` não muda o
custo (não há clusterização por etapa). Por isso a consulta é **uma por
requisição**, no ano de referência da resposta.

### Custo medido do `/location` (card `t_b721d810`)

`GET /v1/schools/{co_entidade}/location` faz **duas** consultas (decisão D5, sem
`JOIN`), medidas em 2026-12-02 pelo `dry_run_templates.py` contra
`panorama-escola-staging`:

| consulta | SQL | bytes |
|---|---|---|
| `school_exists` | `SELECT co_entidade FROM mart_escola WHERE co_entidade = @co_entidade AND is_mg = TRUE LIMIT 1` | 13 919 749 |
| `school_location` | `SELECT <11 colunas> FROM dim_escola_geolocalizacao WHERE co_entidade = @co_entidade LIMIT 1` | 1 850 903 |
| **soma** | | **15 770 652** (15,8 MB) |

A soma cabe no orçamento de 16 MiB (`16 777 216` bytes) fixado como critério de
aceite do card, com folga de ~1,0 MB. O script falha (exit 1) se a soma passar
do orçamento; o teto global por consulta continua sendo 256 MB.

O custo da checagem de existência **não** é ajustável pela projeção: ele é
dominado pelo scan das colunas do filtro. Por isso a fonte é `mart_escola` e não
`dim_escola` — medições no mesmo dry-run:

| variante da consulta de existência | bytes |
|---|---|
| `SELECT co_entidade FROM mart_escola ... AND is_mg = TRUE` (implementada) | **13 919 749** |
| `SELECT co_entidade FROM dim_escola ... AND sg_uf = 'MG'` | 25 017 263 |
| `SELECT 1 FROM dim_escola ... AND sg_uf = 'MG'` | 25 017 263 |
| `SELECT co_entidade FROM dim_escola ...` (sem filtro MG) | 23 055 135 |
| `SELECT co_entidade FROM dim_escola ... AND STARTS_WITH(co_municipio, '31')` | 27 469 941 |

A troca de `dim_escola` por `mart_escola` foi **autorizada pelo dono no card**
após a medição mostrar que nenhuma variante em `dim_escola` caberia no
orçamento (piso ~23 MB). A cobertura do recorte é idêntica: **25 952** escolas
MG em cada tabela e **0** escolas de `dim_escola` (MG) ausentes de `mart_escola`
(`is_mg`), verificado por query em `panorama-escola-staging`.

`school_location` isolada custa 0,4 MB com `co_entidade` como única coluna e
1,85 MB com as 11 colunas — a laje geo está dentro do previsto (~2 MB).

### Custo medido do `/evolution` (card `t_84c5cd5d`)

`GET /v1/schools/{co_entidade}/evolution` faz **uma** consulta com projeção
mínima (9 colunas), medida em 2026-12-04 pelo `dry_run_templates.py` contra
`panorama-escola-staging`:

| consulta | SQL | bytes |
|---|---|---|
| `school_evolution` | `SELECT co_entidade, nu_ano_censo, n_etapas_metodologia_incomparavel, flg_*_mudou (6) FROM mart_escola WHERE co_entidade = @co_entidade AND is_mg = TRUE ORDER BY nu_ano_censo ASC` | **19 106 592** |

O teto do card é **33 554 432 bytes (32 MiB)** por escola (baseline do mart:
16,9 MB), com folga de ~13,4 MB. O `dry_run_templates.py` falha (exit 1) se a
consulta passar do teto, e a projeção do `/history` (60+ colunas, 123 MB) é
proibida aqui — é o principal risco de custo desta rota.

### Custo medido do `/resumo` (card `t_72c36f4f`)

`GET /v1/mantenedoras/{cnpj_raiz}/resumo` faz **duas** consultas; cada uma
fatura 30 MiB (piso de 10 MiB por tabela/vista do BigQuery), então a vista
fatura **62 914 560 bytes (60 MiB)** nos dois recortes. Medido em 2026-12-17
com jobs reais (`--nouse_cache`, `--maximum_bytes_billed=300000000`) e
`bq show -j` contra `panorama-escola-staging` (SESI `03773834`, BH `3106200`,
ano 2025):

| consulta | job (amostra) | processado (B) | **faturado (B)** | linhas |
|---|---|---:|---:|---:|
| `rede_serie` municipal | `rede_serie_municipal_1797506373_15487` | 10 053 781 | **31 457 280** | 6 |
| `rede_unidades` municipal | `rede_unid_municipal_1797506378_29159` | 6 095 091 | **31 457 280** | 7 |
| `rede_serie` estadual | `rede_serie_estadual_1797506383_3540` | 10 672 067 | **31 457 280** | 6 |
| `rede_unidades` estadual | `rede_unid_estadual_1797506388_2555` | 5 709 987 | **31 457 280** | 42 |
| **vista (2 consultas)** | | | **62 914 560** | |

Cada consulta cabe no teto do card (**31 457 280 B + 10 %** = 34 603 008 B) e a
vista no dela (**62 914 560 B + 10 %** = 69 206 016 B). O faturado é dominado
pelo piso de 10 MiB por tabela do BigQuery, não pela projeção: as colunas a
mais (`no_municipio`, `is_qt_mat_bas_missing`, `municipio_maior_*`) e o
`NOT is_cnpj_generic` mudaram apenas o processado (5,7 a 10,7 MB).

O teto canônico é **256 MB** (`API_BQ_MAX_BYTES_BILLED` = `268435456`), decisão
D2 do `t_ec4d1b26`: todas as consultas acima passam, com folga menor na de share
(~29%).

**Gatilho de revisão.** Quando a clusterização do `t_cfe70dd5` entrar em
staging, remedir o pior caso por endpoint e fixar o teto em
`max(10 MB, menor potência de 2 em MB ≥ 2× pior caso)`. Até lá, 256 MB.
Referências que não são teto: **100 MB** (plano 2d original, superado pelo pior
caso medido) e **10 MB** (mínimo faturado por tabela, piso de faturamento, não
teto).

Reduzir o custo por consulta depende da clusterização por
`(__publish_run_id, co_municipio, co_entidade, nu_ano_censo)` no publish.
