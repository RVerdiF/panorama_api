# Deploy da API: imagem, Artifact Registry e Cloud Run

Card `t_cab24513` (origem: decisões D1/D2 do `t_ec4d1b26`).

Este documento é o runbook do caminho **código → imagem → serviço**. Nenhum
passo daqui roda sozinho: os comandos que tocam GCP são manuais e exigem
autorização do dono.

| etapa | arquivo | onde executa |
|---|---|---|
| imagem | `Dockerfile`, `.dockerignore` | local (`docker build`) ou Cloud Build |
| build/publicação | `cloudbuild.yaml`, `infra/cloud-run/build.sh` | Cloud Build (manual) |
| repositório de imagens | `infra/artifact-registry/ensure.sh`, `cleanup-policy.json` | `gcloud` (manual) |
| serviço | `infra/cloud-run/service.yaml`, `deploy.sh` | `gcloud run services replace` |

## Imagem

Multi-stage (`builder` → `runtime`), base `python:3.11-slim`, usuário
`app` (UID 10001), sem shell de login. O estágio final copia apenas o venv, sem
`pip`, wheel ou cache.

- **Nenhuma credencial na imagem.** O BigQuery é acessado por ADC; no Cloud Run
  o ADC resolve para a SA `panorama-api-runtime` (sem chave JSON, ver
  [`gcp-api-runtime-sa.md`](gcp-api-runtime-sa.md)).
- A aplicação escuta em `$PORT` (`sh -c 'exec uvicorn … --port ${PORT}'`), com
  `PORT=8080` como default local.
- `.dockerignore` exclui `.venv`, `tests`, `data`, `evidence` e `.git`: o
  contexto de build é só `pyproject.toml`, `README.md` e `src/`.

```bash
docker build -t panorama-api:local .
docker run --rm -p 8080:8080 -e API_VALIDATE_SCHEMA_ON_STARTUP=false panorama-api:local
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8080/health   # 200
```

`API_VALIDATE_SCHEMA_ON_STARTUP=false` só serve para provar o container sem
credencial; em produção o valor default (`true`) falha fechado se o schema do
serving divergir do contrato.

## Artifact Registry

| item | valor |
|---|---|
| repositório | `panorama-api` (DOCKER) |
| região | `us-central1` |
| imagem | `us-central1-docker.pkg.dev/panorama-escola-staging/panorama-api/api` |
| tag | SHA curto do commit (`git rev-parse --short=7 HEAD`) + `latest` |
| política de limpeza | manter as **3** tags mais recentes (`KEEP`, `keepCount: 3`) |

```bash
bash infra/artifact-registry/ensure.sh        # dry-run: mostra o estado
bash infra/artifact-registry/ensure.sh --yes  # cria o repo e aplica a política
```

A política vem de `infra/artifact-registry/cleanup-policy.json` — fonte única do
número 3. O limite de 0,5 GB de storage da franquia é o motivo do teto.

## Build (Cloud Build, disparo manual)

`cloudbuild.yaml` é um pipeline **próprio**, separado do pipeline de dados do
repo `panorama_escola`. Sem trigger automático nesta fase; máquina default
(franquia de 120 min/dia).

```bash
bash infra/cloud-run/build.sh              # tag = SHA curto do HEAD
TAG=manual-1 bash infra/cloud-run/build.sh # tag explícita
```

Equivalente direto:

```bash
gcloud builds submit . \
  --config cloudbuild.yaml \
  --project panorama-escola-staging \
  --substitutions="_TAG=$(git rev-parse --short=7 HEAD)"
```

O primeiro passo (`valida-tag`) **falha fechado** com `_TAG` vazia: build sem
tag explícita produziria uma imagem não rastreável até o commit.

### Pré-requisito de IAM (resolvido em 2026-11-22)

`gcloud builds submit` falha antes de compilar se a service account do build não
puder ler o bucket de staging do Cloud Build
(`gs://<projeto>_cloudbuild`). Estado encontrado no projeto de staging:

| item | estado |
|---|---|
| `gcloud builds get-default-service-account` | `1033890592060-compute@developer.gserviceaccount.com` |
| papel `roles/cloudbuild.builds.builder` no projeto | só em `1033890592060@cloudbuild.gserviceaccount.com` |
| SA `panorama-escola-build` (declarada no Terraform do repo `panorama_escola`) | **não existe** no projeto |
| resultado | `403 storage.objects.get` em `..._cloudbuild/source/*.tgz` |

**Estado atual:** o papel `roles/cloudbuild.builds.builder` foi concedido à SA
de CI/CD `panorama-data-build@panorama-escola-staging.iam.gserviceaccount.com`
(declarado em `infra/envs/staging/main.tf` do repo `panorama_escola`). O build
deve rodar **com essa identidade**, explicitamente:

```bash
gcloud builds submit . \
  --config cloudbuild.yaml \
  --project panorama-escola-staging \
  --service-account projects/panorama-escola-staging/serviceAccounts/panorama-data-build@panorama-escola-staging.iam.gserviceaccount.com \
  --substitutions=_TAG=$(git rev-parse --short=7 HEAD)
```

Sem `--service-account`, o build usa a SA default (`…-compute`), que **não**
tem o papel e falha com o mesmo 403. `infra/cloud-run/build.sh` já passa a
flag — use o script, não o comando cru.

Evidência de publicação:

```bash
gcloud artifacts docker images list \
  us-central1-docker.pkg.dev/panorama-escola-staging/panorama-api/api \
  --include-tags --format="table(version,tags,create_time)"
```

Resultado do primeiro build real (commit `0435550`, 2026-11-22):

```text
DIGEST                                                                   TAGS            CREATE_TIME
sha256:e679078bb2ac50ea6066ef987ea18aa142d821e5d04071fdb1a1ab1e2b1d9005  0435550,latest  2026-11-22T17:41:10Z
```

Build id `a5820b08-76d8-4981-9f49-004b37cedfec`, status `SUCCESS`, 1M11S.

## Serviço Cloud Run

Parâmetros em `infra/cloud-run/service.yaml` (fonte única, guardado por
`tests/unit/test_infra_config.py` e `tests/unit/test_deploy_iac.py`):

| parâmetro | valor | regra |
|---|---|---|
| região | `us-central1` | mesma do dataset e do AR |
| `minScale` | `0` | scale-to-zero obrigatório (franquia) |
| `maxScale` | `3` | teto de instâncias |
| `containerConcurrency` | `20` | — |
| `timeoutSeconds` | `15` | — |
| CPU / memória | `1` / `512Mi` | CPU só durante a requisição |
| service account | `panorama-api-runtime@…` | IAM mínimo, sem chave |
| porta | `8080` (via `$PORT`) | — |

`env` do manifesto: `BQ_PROJECT`, `BQ_DATASET`, `BQ_LOCATION`,
`API_BQ_MAX_BYTES_BILLED` (256 MB, decisão D2), `API_CONTRACT_VERSION` (`mvp-3`,
versão **declarada**), `API_META_REFRESH_SECONDS` (300 s: TTL do snapshot de
`meta_publicacao` por instância — a leitura é lazy e *single-flight*, então o
boot nunca espera o BigQuery), `DATA_VERSION`, `APP_BUILD` (identificador do
deploy de código; invalida ETag/LRU, card F8), `APP_ANOS_DISPONIVEIS` (anos do
seletor das telas de mercado, CSV crescente; ausência/invalidade derruba o boot
— card F5). Desde o card `t_a47b53c7` o env de anos é **fallback**: o runtime
usa `meta_publicacao.anos_disponiveis` e só cai nele (com o aviso
`ANOS_DE_FALLBACK_ENV`) quando não há snapshot publicado.

**Autenticação:** o serviço sobe **sem** acesso público. Não há binding
`allUsers`/`roles/run.invoker` para `allUsers` e o deploy não usa
`--allow-unauthenticated`. Abrir ao público é decisão do dono, não default.

**Staging é privado por IAM, sem IAP** (decisão D2 revisada pelo dono em
2026-11-23: login só quando o sistema for ao ar). O manifesto **não** declara
`run.googleapis.com/iap-enabled`; o gate é a policy de IAM do serviço —
`roles/run.invoker` por pessoa, sem `allUsers`:

```bash
gcloud run services add-iam-policy-binding panorama-api \
  --region us-central1 --project panorama-escola-staging \
  --member user:rafaelverdifreitas@hotmail.com --role roles/run.invoker
```

O runbook de IAP/OAuth/allowlist fica em [`iap-cloud-run.md`](iap-cloud-run.md)
para a fase de publicação.

```bash
IMAGE=us-central1-docker.pkg.dev/panorama-escola-staging/panorama-api/api:<sha> \
DATA_VERSION=<run de publicação> \
APP_BUILD=<sha curto do deploy> \
bash infra/cloud-run/deploy.sh
```

`deploy.sh` valida o manifesto antes de aplicar: placeholder não substituído,
`minScale != 0` e `maxScale > 3` abortam o deploy; `APP_BUILD` e `DATA_VERSION`
ausentes também (o script não deixa o app subir com o default `dev`).

Chamada ao endpoint com autenticação exigida:

```bash
TOKEN=$(gcloud auth print-identity-token)
curl -s -o /dev/null -w '%{http_code}\n' \
  -H "Authorization: Bearer ${TOKEN}" "$SERVICE_URL/health"   # 200
```

### Estado verificado em staging (2026-11-22)

O serviço está no ar:

| item | valor |
|---|---|
| URL | `https://panorama-api-juskqqhdya-uc.a.run.app` |
| imagem | `…/panorama-api/api@sha256:e679078bb2ac50ea…` (tag `0435550`) |
| `minScale` / `maxScale` | `0` / `3` |
| `containerConcurrency` / `timeoutSeconds` | `20` / `15` |
| service account | `panorama-api-runtime@panorama-escola-staging.iam.gserviceaccount.com` |
| autenticação | exigida: `/health` → **403** sem token, **200** com `print-identity-token` |

```bash
URL=$(gcloud run services describe panorama-api --region us-central1 \
        --project panorama-escola-staging --format='value(status.url)')
TOKEN=$(gcloud auth print-identity-token)
curl -s -w '\nHTTP=%{http_code}\n' -H "Authorization: Bearer $TOKEN" "$URL/health"
# {"status":"ok","version":"0.1.0","contract":"serving-marts/mvp-3","generation":null,"active_run_id":null}
# HTTP=200
```

`generation`/`active_run_id` são `null` enquanto nenhum snapshot de
`meta_publicacao` estiver em memória (o `/health` não consulta o BigQuery). Para
ver o que está publicado — e a idade do snapshot — use `/v1/meta`:

```bash
curl -s -H "Authorization: Bearer $TOKEN" "$URL/v1/meta"
# {"data":{"active_run_id":"<run>","generation":N,"published_at":"...","anos_disponiveis":[...],
#          "ano_mais_recente":AAAA,"snapshot_idade_segundos":N},"meta":{...}}
```
