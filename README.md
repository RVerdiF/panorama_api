# panorama_api

API read-only do Panorama Escola (FastAPI) sobre as views do contrato de serving
`serving-marts` / `mvp-5` no BigQuery.

## Endpoints da v1

| método | rota | origem |
|---|---|---|
| GET | `/health` | nenhuma (liveness, sem BigQuery) |
| GET | `/v1/meta` | `meta_publicacao` (run, geração e anos publicados) |
| GET | `/v1/schools` | `dim_escola` (MG) |
| GET | `/v1/schools/{co_entidade}/history` | `mart_escola` |
| GET | `/v1/schools/{co_entidade}/indicators` | `mart_escola_indicadores` + `mart_competidores` |
| GET | `/v1/schools/{co_entidade}/competitors` | `mart_competidores` (comparação municipal) |
| GET | `/v1/schools/{co_entidade}/enem` | `mart_escola_resultado` (ENEM por escola, 2024–2025) |
| GET | `/v1/markets/{co_municipio}` | `mart_mercado` + `mart_concentracao` + `dim_geografia` |
| GET | `/v1/markets/{co_municipio}/share` | `mart_market_share` + `dim_mantenedora` |

Envelope de dados: `{ "data": ..., "meta": {...}, "page"?: {...} }`.
Erros: RFC 9457 `application/problem+json` (`type`, `title`, `status`, `detail`,
`instance`, `code`, `errors[]`).

Contrato detalhado (campos, validações, decisões): `docs/api-v1.md`.
OpenAPI interativo: `/docs` e `/openapi.json`.

## Ambiente

```bash
bash scripts/bootstrap_env.sh     # cria .venv (Python 3.12) e instala deps
```

## Testes

Camada hermética — não acessa BigQuery, rede nem dataset:

```bash
.venv/bin/python -m pytest
```

## Executar

```bash
APP_ANOS_DISPONIVEIS=2020,2021,2022,2023,2024,2025 \
  .venv/bin/uvicorn panorama_api.main:app --host 0.0.0.0 --port 8080
```

Variáveis de ambiente:

| variável | default | efeito |
|---|---|---|
| `BQ_PROJECT` | `panorama-escola-staging` | projeto das views |
| `BQ_DATASET` | `panorama_serving` | dataset do contrato (só tabelas fixas no código) |
| `BQ_LOCATION` | `us-central1` | localização das consultas (dataset está lá) |
| `API_BQ_MAX_BYTES_BILLED` | `268435456` (256 MB) | teto canônico de bytes por consulta |
| `API_VALIDATE_SCHEMA_ON_STARTUP` | `true` | validação nome+tipo das colunas no boot |
| `API_CONTRACT_VERSION` | `mvp-5` | versão do contrato **declarada** em `meta` e em `/health` (não é o que está publicado — isso é `/v1/meta`) |
| `API_META_REFRESH_SECONDS` | `300` | TTL do snapshot de `meta_publicacao` por instância (leitura lazy, refresh *single-flight*) |
| `APP_ANOS_DISPONIVEIS` | **obrigatória** (sem default) | CSV de anos do seletor (`2020,2021,2022,2023,2024,2025`); só anos do contrato, sem repetição — ausência ou valor inválido derruba o boot. É **fallback**: o runtime prefere `meta_publicacao.anos_disponiveis` e sinaliza `ANOS_DE_FALLBACK_ENV` quando cai aqui |

A autenticação no BigQuery usa Application Default Credentials. A identidade
dedicada da API (IAM mínimo, sem chave JSON) está em
[`docs/gcp-api-runtime-sa.md`](docs/gcp-api-runtime-sa.md) — spec em
`infra/gcp/api-runtime-sa.yaml` e aplicação/verificação em
`scripts/gcp_api_runtime_sa.py`.

## Imagem e deploy

```bash
docker build -t panorama-api:local .                          # imagem local
bash infra/artifact-registry/ensure.sh --yes                  # repo AR + política
bash infra/cloud-run/build.sh                                 # build no Cloud Build
bash infra/cloud-run/deploy.sh                                # Cloud Run (staging)
```

Runbook completo (imagem, Artifact Registry, Cloud Build, parâmetros do serviço
e autenticação): [`docs/deploy-api.md`](docs/deploy-api.md). Todos os comandos
que tocam GCP são manuais e exigem autorização do dono.

## Estrutura

```text
src/panorama_api/
├── api/v1/          # Rotas HTTP (health, escolas, mercados)
├── core/            # Erros RFC 9457, validação de entrada, validação de schema
├── repositories/    # Consultas allowlist + cliente BigQuery
├── schemas/         # Envelope, meta, paginação e payloads
└── services/        # Mapeamento linha do mart → resposta

tests/unit/          # Suíte hermética (repositório fake)
tests/integration/   # (vazio — integração com BQ fica fora da v1)
scripts/             # bootstrap_env.sh, gcp_api_runtime_sa.py
infra/cloud-run/     # Manifesto do serviço, deploy.sh, build.sh
infra/artifact-registry/  # Criação do repo AR + política de limpeza
docs/                # Documentação técnica
```
