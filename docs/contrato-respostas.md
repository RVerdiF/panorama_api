# Regras comuns de resposta — contrato `serving-marts` / `mvp-5`

Regras que valem para **toda** resposta de dados da API. O detalhe por endpoint e
as decisões de implementação estão em `docs/api-v1.md`; o escopo que ficou fora da
v1 está em `docs/escopo-adiado-v1.md`.

Origem: plano 2b (`t_7761f96d` — `~/hermes/docs/panorama-api/t_7761f96d-regras-resposta.md`),
registrado neste repositório pelo card `t_e6cd849e`.

Todo nome de coluna citado aqui existe em `panorama_escola/dbt/models/marts`
(`*.sql` + `schema.yml`) e foi conferido por grep nessa árvore. Quando uma regra
depende de algo que **não** está nos marts, isso é dito explicitamente — nenhuma
coluna fora do contrato é apresentada como servida.

## R1. Envelope e metadados (`meta`)

```json
{ "data": <objeto ou lista>, "meta": { ... }, "page": { ... } }
```

`data` e `meta` existem em toda resposta de dados; `page` existe **somente** em
endpoint de lista. Requisição inválida nunca produz `200` com `data` vazio nem com
zeros (ver R5).

| campo `meta` | origem real | regra |
|---|---|---|
| `contract` / `contract_version` | `panorama_escola/publish/marts_contract.json` → `serving-marts` / `mvp-5` | par declarado fixado em um único ponto do código (`src/panorama_api/contract.py`), sobrescrevível por `API_CONTRACT_VERSION` no manifesto. A versão declarada **não** é a verdade de runtime: quem prova que o dataset corresponde é a validação de schema do startup (`expected_schema.py` + `core/startup.py`). O que está publicado de fato (run, geração, anos) vem de `meta_publicacao` (`GET /v1/meta`) |
| `ano_referencia` | `nu_ano_censo` (not_null em todos os marts) | ano efetivamente servido; `null` quando a resposta não tem recorte de ano (ex.: dimensão corrente, `/v1/meta`) |
| `etapa` | `etapa` | enum `bas`, `creche`, `pre`, `fund_ai`, `fund_af`, `med`, `prof`, `eja`, `esp`. `bas` é o total oficial (`qt_mat_bas`) — **nunca** somar subetapas para obtê-lo. `null` quando a resposta cobre as 9 etapas |
| `universo` | recorte populacional do endpoint | `escolas_ativas_mg` (mercado, share, share de mantenedora), `privadas_ativas_mg` (indicadores, competidores), `escolas_privadas_ativas_em_mg` (ENEM por escola — privadas ativas **com ensino médio** em MG), `escolas_privadas_ativas_mg` (potencial do entorno — privadas ativas de MG com estimativa de gasto potencial), `escolas_mg` (`dim_escola`/`mart_escola`/`dim_mantenedora`, que incluem escolas inativas e redes sem escola ativa), `publicacao` (só `/v1/meta`, que descreve a publicação) |
| `fonte` | INEP — Censo Escolar, via `serving-marts` (INEP — microdados do ENEM no `/enem`) | `{"orgao":"INEP","base":"Censo Escolar","tabela":"<mart ou view>"}` — a tabela apontada é sempre uma view estável do contrato; no `/v1/schools/{co_entidade}/enem` a `base` é `microdados do ENEM` (`mart_escola_resultado`) |
| `cobertura` | contagens `n_escolas_*` do `mart_mercado` | obrigatório onde a resposta tem agregado; ver R3 |
| `avisos` | `is_abaixo_porte`, `flg_metodologia_incomparavel`, fallback de anos, `status_estimativa` do potencial | lista de códigos aplicáveis (ex.: `IS_ABAIXO_PORTE`, `METODOLOGIA_INCOMPARAVEL_<ano>`, `ANOS_DE_FALLBACK_ENV`, `POTENCIAL_RAIO_CENARIO`, `POTENCIAL_RAIO_SEM_COORDENADA`); lista vazia quando não há |
| `definicoes` | texto contratual | definições semânticas obrigatórias do payload (ex.: `retencao_liquida_proxy_pct`, ver R4) |

`meta.universo` não tem valor `brasil`: a v1 é MG-only e nenhum endpoint serve
recorte nacional. `escolas_mg` é um valor adicional ao plano 2b, necessário porque
`dim_escola`/`mart_escola` incluem escolas não ativas — reutilizar
`escolas_ativas_mg` nesses endpoints seria incorreto. Vale o mesmo para
`dim_mantenedora`: a dimensão publica 4.050 redes e não é um recorte de "ativas".

### Mantenedora (`/v1/mantenedoras`)
- `GET /v1/mantenedoras/{cnpj_raiz}` devolve **só** as 6 colunas de
  `dim_mantenedora` (`cnpj_raiz_mantenedora`, `cnpj_completo_amostra`,
  `no_municipio_principal`, `nu_ano_ultimo_registro`, `no_grupo`,
  `razao_social`): nenhum `COUNT`/`SUM`/`GROUP BY`, nenhum KPI da rede.
  `meta.universo = escolas_mg` e `meta.ano_referencia = nu_ano_ultimo_registro`.
- `razao_social` é a razão social da mantenedora na Receita Federal (dados
  abertos do CNPJ, competência do arquivo publicado, `dim_mantenedora.razao_social`),
  exposta como está: `null` quando a raiz não tem empresa na RFB — nunca um
  rótulo fabricado; a definição vai em `meta.definicoes.razao_social`.
- `no_grupo` é **rótulo estável do censo** (`'Rede CNPJ <raiz>'`), não razão
  social nem nome fantasia do grupo econômico. A definição vai em
  `meta.definicoes.no_grupo`; ele é o fallback de exibição na web quando
  `razao_social` é `null`.
- `GET /v1/mantenedoras/{cnpj_raiz}/share` usa
  `mart_market_share.entidade_tipo = 'mantenedora'` **fixo no SQL** (não é
  parâmetro de query) e expõe isso em `meta.definicoes.entidade_tipo`. O item
  traz também `razao_social` (do JOIN com `dim_mantenedora`); em
  `GET /v1/markets/{co_municipio}/share?entidade_tipo=escola` o campo é `null`.
- `GET /v1/mantenedoras/{cnpj_raiz}/resumo` (`V7-D R1`) devolve a série anual
  da rede (recorte municipal com `co_municipio` ou estadual MG sem ele), as
  unidades do ano com oferta tri-estado e os percentuais **calculados no
  serviço** pela regra 3.3 de `rede.md` (porte mínimo 10): `meta.definicoes`
  traz `share_rede` e `variacao_anual`; `meta.universo = privadas_ativas_mg`,
  `meta.etapa = bas` fixa e `meta.fonte.tabela = mart_escola_indicadores`.
  `NULL` de matrícula, denominador ou numerador abaixo do porte continua
  `null` — nunca 0 (`mat_rede` é `null` se todas as matrículas forem nulas;
  denominador `0`/`null` ou numerador `< 10` → `share_privado_pct: null`; sem
  ano anterior na série ou base `0` → `variacao_pct: null`). Série sem linha
  nenhuma (inclui a raiz genérica, excluída por `NOT is_cnpj_generic`) ou
  nenhuma unidade no município em ano algum → 404 com **1 consulta**; ano sem
  unidade com a série existente → 200 com `unidades: []` (**2 consultas**).
  No share estadual, município com escola privada e `qt_mat_privada` nulo fica
  fora do numerador e do denominador, declarado em
  `n_mun_denominador_nulo`; `municipio_maior` é o município de maior
  `mat_rede` do ano. Os `of_*` das unidades saem como `bool | null`
  (tri-estado) e `is_oferta_desconhecida` nunca vira `false` quando a flag é
  `NULL`.

### R1.1 O que está publicado e de onde vêm os anos

Duas coisas diferentes, com fontes diferentes:

| pergunta | fonte | onde aparece |
|---|---|---|
| "qual versão do contrato a API **declara** servir?" | `contract.py` (`mvp-5`) / `API_CONTRACT_VERSION` | `meta.contract_version`, `/health.contract` |
| "o dataset corresponde mesmo a esse contrato?" | validação de schema do startup (`INFORMATION_SCHEMA`) | derruba o boot se divergir |
| "o que está **publicado** agora (run, geração, anos)?" | view `meta_publicacao` (1 linha, derivada de `__publish_pointer`) | `GET /v1/meta`; `generation`/`active_run_id` em `/health` |

- A API **não** lê `__publish_pointer`: só a view `meta_publicacao`.
- `meta_publicacao` é lida de forma lazy e cacheada in-process pelo TTL
  `API_META_REFRESH_SECONDS` (default 300 s), com refresh *single-flight*. Falha
  do BigQuery não gera `5xx` em `/health` nem derruba a API; `/v1/meta` só
  responde `503 FONTE_INDISPONIVEL` quando **nunca** houve snapshot.
- A lista de anos do seletor do front e da validação de `ano` é
  `meta_publicacao.anos_disponiveis`. `APP_ANOS_DISPONIVEIS` continua
  **obrigatória** no boot (falha fechada), mas passou a ser fallback: quando a
  resposta cai nela, `meta.avisos` traz `ANOS_DE_FALLBACK_ENV`.
- Nenhum endpoint de dados expõe a lista de anos: `/v1/markets/{co_municipio}`
  nunca a teve, e continua sem.

## R2. NULL ≠ 0 (AGENTS.md §6)

- `NULL` do mart é serializado como JSON `null`. É proibido `COALESCE(..., 0)`,
  default `0` em schema de resposta e omissão do campo.
- Toda métrica anulável é exposta **junto da flag real** que explica a ausência:

| família | métrica | flag do mart |
|---|---|---|
| matrícula escola-ano (`mart_escola`) | `qt_mat_bas` | `is_qt_mat_bas_missing` |
| matrícula por etapa (`mart_escola`) | `qt_mat_<etapa>` | `is_qt_mat_<etapa>_missing` (creche, pre, fund_ai, fund_af, med, prof, eja, esp) |
| matrícula escola×etapa (`fato_escola_etapa_ano`) | `qt_matricula` | `is_missing` |
| rendimento (`fato_escola_ano`, `mart_escola`) | `tx_aprov_*`, `tx_reprov_*`, `tx_aband_*` | `is_tx_aprov_fund_t_missing`, `is_tx_reprov_fund_t_missing`, `is_tx_aband_fund_t_missing`, `is_tx_aprov_med_t_missing`, `is_tx_aprov_fund_ai_missing`, `is_tx_aprov_fund_af_missing` |
| rendimento escola×etapa (`fato_escola_etapa_ano`) | `tx_rendimento_*` | `is_tx_rendimento_missing` + `tem_rendimento_mapeado` |
| razão aproximada por etapa (`fato_escola_etapa_ano`) | `razao_alunos_docente_aprox_<etapa>` (`<etapa>` em `{creche, pre, fund_ai, fund_af, med}`) | `is_razao_alunos_docente_aprox_<etapa>_missing`, `..._nao_aplicavel`, `..._inconsistente`, `..._abaixo_porte` + `tem_razao_alunos_docente_aprox_<etapa>` (precedência `missing` → `nao_aplicavel` → `inconsistente` → `abaixo_porte`) |
| oferta (`dim_escola`, `mart_escola`) | `of_<etapa>` tri-estado | `is_oferta_desconhecida` |
| share / KPIs (`mart_market_share`, `mart_escola_indicadores`) | `share_privado_pct`, `share_total_pct`, `crescimento_yoy_pct` | `is_abaixo_porte` (ou ausência de ano anterior) |
| mantenedora (`dim_escola`, `mart_escola`) | CNPJ da mantenedora | `is_cnpj_mantenedora_missing`, `is_cnpj_generic` |
| denominadores (`mart_mercado`, `mart_market_share`) | `qt_mat_privada`, `qt_mat_total` | podem ser `null` ("nenhuma escola com valor declarado"); as contagens `n_escolas_*` são not_null |

- **Oferta é tri-estado.** `of_<etapa>` = `1` (matrícula > 0), `0` (zero
  declarado), `NULL` (desconhecido). A API expõe `oferta.<etapa>` como
  `true` / `false` / `null`. `is_oferta_desconhecida = true` **não** significa
  "sem oferta", e `null` não pode ser lido como `false`.
- **Razão alunos/docente por etapa é aproximação**
  (`/v1/schools/{co_entidade}/indicators`, card `t_fb487c9d`):
  `razao_alunos_docente_aprox_<etapa>` é pass-through de
  `fato_escola_etapa_ano.razao_alunos_docente_aprox` — o docente que leciona em
  várias etapas é contado em cada uma (nota `eficiencia_etapa_aproximacao` em
  `meta.definicoes`) — e a API não recalcula nem arredonda. `prof`/`eja`/`esp`
  não têm razão alunos-docente; `bas` continua na razão exata
  `razao_alunos_docente` (`mart_escola_indicadores`), inalterado. As 4 flags D3
  são mutuamente exclusivas e seguem a mesma precedência do BAS
  (`missing` → `nao_aplicavel` → `inconsistente` → `abaixo_porte`); ausência é
  `null`, nunca `0`. Os campos valem para o **ano de referência** da resposta (o
  `ano` pedido ou o mais recente da série): nos demais anos da série ficam
  `null` (ano não consultado), nunca `false` — a leitura é por escola × ano
  (~218 MB por partição, uma consulta por requisição).
- **As flags de rendimento não são 1:1 com as taxas.** O mart publica 6 flags de
  rendimento; não existem `is_tx_reprov_fund_ai_missing`,
  `is_tx_aband_med_t_missing` etc. A API não inventa flag que o mart não tem.
- Ausência legítima de linha é `200` com `data: []` (ex.: busca por nome sem
  resultado). Ausência de **dado** nunca é convertida em zero.
- **Geolocalização** (`/v1/schools/{co_entidade}/location`, dimensão
  `dim_escola_geolocalizacao`): escola em MG sem linha ou sem coordenada é `200`
  com `latitude`, `longitude` e `geom` em `null` e `is_geolocalizada = false`.
  Não existe `COALESCE(latitude, 0)`: `0` seria uma coordenada real (Golfo da
  Guiné), não "sem coordenada". `needs_review` é exposto como o inteiro cru do
  serving (`0`/`1`), sem tradução para booleano ou texto, e `ano_endereco_origem`
  é o ano do endereço que originou a coordenada — não é ano censitário.
- **Detalhe da escola (`/v1/schools/{co_entidade}`, `dim_escola`).** Os CNPJs
  (`cnpj_completo_mantenedora`, `nu_cnpj_escola_privada`) e a raiz
  (`cnpj_raiz_mantenedora`) são `null` quando não informados — **nunca** "sem
  mantenedora" — e vêm sempre com a flag real que explica a ausência:
  `is_cnpj_mantenedora_missing` (não informado no censo) e `is_cnpj_generic`
  (raiz genérica/placeholder). Medido em `panorama-escola-staging`: 200 459
  linhas sem CNPJ, todas com `is_cnpj_mantenedora_missing = true`. O campo de
  código `tp_localizacao_diferenciada` vem `''` em parte das escolas de MG e é
  serializado como `null` — string vazia não é dado, do mesmo modo que `0` não é
  ausência. Campos compartilhados com `/v1/schools` mantêm a serialização atual.
- **Mantenedora (rede).** `razao_social` nulo continua `null` (raiz sem empresa
  na RFB) e não vira string vazia nem o rótulo do Censo; `no_grupo` nulo
  continua `null` (rede sem rótulo de grupo publicado) e não vira string vazia.
  No share da rede, raiz existente sem linha no recorte responde **200** com
  `data.items: []` e `page.returned: 0`; um item presente traz os valores da
  mart **sem recalcular** percentuais — e um município ausente da resposta não é
  0% de share.
- **ENEM por escola** (`/v1/schools/{co_entidade}/enem`, card `t_1a065e57`,
  fonte `mart_escola_resultado`, `mvp-6`). O piso N ≥ 10 e as flags moram no
  mart e a API **não** reaplica a regra: repassa `is_abaixo_n_minimo`
  (`qt_participantes < 10`, linha publicada com o N e médias `null`),
  `is_sem_participante_enem` (`qt_participantes = 0` é zero observado, médias
  `null` — nunca nota zero) e as médias já condicionadas por área. `NULL` de
  área (N de notas da área < 10) sai `null`, nunca `0`; `NULL` nunca vira `0`.
  Sem cálculo: não existe média geral composta e as médias não são arredondadas
  (o valor e a precisão são do mart). A fonte é o microdado do ENEM
  (`meta.fonte.base = "microdados do ENEM"`), não o Censo Escolar; a cobertura é
  2024–2025 apenas e `meta.definicoes` traz as 5 notas metodológicas
  (`piso_n_minimo`, `participante_nao_matriculado`, `ausencia_nao_e_zero`,
  `cobertura`, `media_por_area`). As 18 colunas da view saem como publicadas.
  O endpoint **não** responde `200 data: []`: escolas fora do universo (pública,
  inativa, sem EM ou fora de MG) recebem **404 `NAO_ENCONTRADO`** (R5), nunca
  `200` com lista zerada — e o front não as consulta.
- **Potencial do entorno** (`/v1/schools/{co_entidade}/potencial`, card
  `t_1a424fa7`, fonte `mart_potencial_escola`, `mvp-8`). Pass-through puro das
  14 colunas de resposta: `ticket_implicito_*` e `estimativa_gasto_escola_*_mensal`
  saem como publicados (sem `COALESCE`, sem arredondar, sem recalcular
  `ticket × qt_mat_bas`). `NULL` nunca vira `0`: ausência de coordenada
  utilizável (status `sem_coordenada`/`precisao_insuficiente`), de base de
  cálculo (`ticket_implicito_nulo`), de matrícula informada
  (`matricula_nao_informada`: `qt_mat_bas` `null` + `is_qt_mat_bas_missing =
  true`) ou de matrícula observada (`sem_matricula`: `qt_mat_bas = 0` é zero
  observado) chegam com os campos numéricos `null` e o estado em
  `status_estimativa` (6 valores). `motivo_sem_raio` acompanha os estados sem
  raio. `meta.avisos` traz `POTENCIAL_RAIO_CENARIO` quando algum item do recorte
  está `ok` e `POTENCIAL_RAIO_SEM_COORDENADA` quando algum está em status 1/2 —
  só condição observada, nunca `0`. `ano` sem linha mas com série → 404
  `ANO_FORA_DO_CONTRATO`; fora do universo → 404 `NAO_ENCONTRADO`; não existe
  `200 data: []`.

## R3. Histórico da escola e `mart_mercado`

- **Histórico** (`/v1/schools/{co_entidade}/history`): série por `nu_ano_censo`,
  com identificação, oferta, matrícula + flags, rendimento + flags e
  geolocalização, sempre a partir das tabelas do contrato (`fato_escola_ano`,
  `fato_escola_etapa_ano`, `mart_escola_indicadores` — inclusive
  `flg_entrou_mercado`).
- **Mudanças de atributo da escola.** `GET /v1/schools/{co_entidade}/evolution`
  publica as 6 flags de descontinuidade histórica (`flg_nome_mudou`,
  `flg_mantenedora_mudou`, `flg_situacao_mudou`, `flg_categoria_mudou`,
  `flg_municipio_mudou`, `flg_oferta_mudou`) publicadas em `mart_escola` pelo
  contrato `mvp-4`; a API não as deriva nem as infere. Tri-estado: `NULL` =
  sem baseline (primeiro ano da escola, início da série ou retorno após lacuna)
  **ou** oferta desconhecida em algum dos dois anos; `FALSE` = comparado e
  igual; `TRUE` = mudou. `null` nunca é convertido em `false`. `flg_oferta_mudou`
  ignora PROF e EJA na transição 2024→2025 (quebra metodológica INEP) e a
  definição acompanha a resposta em `meta.definicoes`.
- **`mart_mercado`**: `cobertura` é sempre presente e traz as 5 contagens
  `n_escolas_ativas`, `n_escolas_com_linha_matricula`,
  `n_escolas_mat_linha_missing`, `n_escolas_mat_valor_missing`,
  `n_escolas_mat_missing`. O mart serve **9 etapas** (`bas` + 8 subetapas), e a
  cobertura é por etapa: não se agregam etapas somando-as.
- `n_escolas_entraram`, `n_escolas_sairam` e `n_escolas_ativas_com_baseline` são
  `null` no primeiro ano da série (sem baseline) e continuam `null`.

## R4. "Evasão" não é exposta

- Nenhum campo, rota, filtro, label ou aviso chamado `evasao`/`evasão`.
- O único indicador correlato é `retencao_liquida_proxy_pct`
  (`mart_escola_indicadores`), sempre acompanhado da definição em `meta.definicoes`
  e no OpenAPI:
  > Proxy de retenção líquida (saldo de série): mat_t / mat_{t-1} × 100.
  > **Não é taxa de evasão.**
- `tx_aband_fund_t` / `tx_aband_med_t` são **taxa de abandono** (rendimento INEP),
  não evasão.

## R5. Erro — RFC 9457 (`application/problem+json`)

```json
{
  "type": "https://api.panorama/erros/parametro-invalido",
  "title": "Parâmetro inválido",
  "status": 422,
  "detail": "etapa 'xyz' não pertence a {bas,creche,pre,fund_ai,fund_af,med,prof,eja,esp}",
  "instance": "/v1/markets/3106200",
  "code": "PARAMETRO_INVALIDO",
  "errors": [{ "loc": ["query", "etapa"], "msg": "..." }]
}
```

| HTTP | `code` | quando |
|---|---|---|
| 400 | `PARAMETRO_INVALIDO` | busca sem critério; parâmetro fora da allowlist do endpoint |
| 404 | `NAO_ENCONTRADO` | escola/município inexistente no recorte MG; escola fora do universo do endpoint |
| 404 | `ANO_FORA_DO_CONTRATO` | ano/etapa sem linha no mart |
| 422 | `PARAMETRO_INVALIDO` | formato ou domínio inválido; `limit`/`offset` fora do teto |
| 503 | `FONTE_INDISPONIVEL` | BigQuery indisponível, timeout ou teto de bytes |
| 500 | `ERRO_INTERNO` | fallback, sem stack nem SQL no corpo |

`code` é sempre um dos cinco valores acima (enum fechado em `core/errors.py`), de
modo que o cliente pode ramificar sem parsear `detail`. Erro nunca vira `200` com
lista vazia nem com zeros.

## R6. Paginação

> `GET /v1/schools/{co_entidade}` (detalhe de uma linha) **não** é lista: não tem
> `page`, `limit` ou `offset`, e qualquer query string responde 400. As regras
> abaixo valem só para os endpoints de lista.

- Offset/limit: `limit` (default e teto **por endpoint**, conforme o custo da
  consulta) e `offset` (default `0`), com `offset ≤ 1000`.
  - `/v1/schools`: `limit` default 20, máx 100.
  - `/v1/markets/{co_municipio}/share`: `limit` default 50, máx 200.
- Resposta de lista: `page = {"limit", "offset", "returned", "has_more"}`.
  `has_more` vem de `LIMIT L+1` (uma linha extra, descartada). O próximo offset é
  `offset + returned` quando `has_more` é `true`.
- **Não existe `page.total`.** Um `COUNT(*)` no BigQuery seria um scan extra por
  requisição; ver "Emendas ao plano 2b" abaixo.
- Ordenação determinística obrigatória para que `offset` seja estável: chave
  natural do `unique_composite` do mart, sempre com desempate explícito por
  identificador, e `NULL` sempre por último.

## Exemplos de estrutura (sem valores inventados)

Escola com matrícula suprimida e oferta desconhecida:

```json
{
  "data": {
    "co_entidade": "<co_entidade>",
    "nu_ano_censo": "<ano>",
    "matricula": { "qt_mat_bas": null, "is_qt_mat_bas_missing": true },
    "oferta": { "fund_ai": null, "fund_af": null, "med": null, "is_oferta_desconhecida": true },
    "rendimento": { "tx_aprov_fund_t": null, "is_tx_aprov_fund_t_missing": true }
  },
  "meta": {
    "contract": "serving-marts",
    "contract_version": "mvp-5",
    "ano_referencia": "<ano>",
    "etapa": "bas",
    "universo": "escolas_mg",
    "fonte": { "orgao": "INEP", "base": "Censo Escolar", "tabela": "mart_escola" },
    "cobertura": null,
    "avisos": []
  }
}
```

Mercado municipal com denominador ausente:

```json
{
  "data": {
    "co_municipio": "<co_municipio>",
    "nu_ano_censo": "<ano>",
    "etapa": "med",
    "qt_mat_privada": null,
    "qt_mat_total": "<valor ou null>"
  },
  "meta": {
    "contract": "serving-marts",
    "contract_version": "mvp-5",
    "ano_referencia": "<ano>",
    "etapa": "med",
    "universo": "escolas_ativas_mg",
    "fonte": { "orgao": "INEP", "base": "Censo Escolar", "tabela": "mart_mercado" },
    "cobertura": {
      "n_escolas_ativas": "<n>",
      "n_escolas_com_linha_matricula": "<n>",
      "n_escolas_mat_linha_missing": "<n>",
      "n_escolas_mat_valor_missing": "<n>",
      "n_escolas_mat_missing": "<n>"
    },
    "avisos": ["IS_ABAIXO_PORTE"]
  }
}
```

`<...>` marca valor que vem do mart: nenhum número é inventado neste documento.

## Emendas ao plano 2b (registro)

Três pontos do plano 2b foram decididos de outra forma durante a implementação da
v1. Ficam registrados aqui para que a documentação não descreva um contrato que o
serviço não serve:

| plano 2b (`t_7761f96d`) | regra em vigor | motivo |
|---|---|---|
| `page = {limit, offset, total, next_offset}` | `page = {limit, offset, returned, has_more}`; próximo offset = `offset + returned` | `COUNT(*)` no BigQuery é scan extra por requisição; `has_more` usa `LIMIT L+1` (decisão registrada em `docs/api-v1.md` e em `schemas/common.py`) |
| `limit` default 50 / máx 500 para toda a API | default e teto por endpoint (20/100 em `/v1/schools`, 50/200 em `/share`), `offset ≤ 1000` | teto calibrado pelo custo da consulta de cada endpoint |
| `universo` incluía `brasil` (endpoints de `fato_*`) | v1 é MG-only: `brasil` não existe; `escolas_mg` foi acrescentado | `dim_escola`/`mart_escola` incluem escolas não ativas, então `escolas_ativas_mg` mentiria nesses endpoints |

## Como verificar

```bash
# todo identificador citado neste documento existe nos marts?
grep -rnoE 'is_qt_mat_[a-z_]+_missing|is_tx_[a-z_]+_missing|of_(creche|pre|fund_ai|fund_af|med|prof|eja|esp)|n_escolas_[a-z_]+' \
  ../../panorama_escola/dbt/models/marts/
```

O contrato implementado (tipos, validações e custo por consulta) está em
`docs/api-v1.md`.
