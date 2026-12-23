#!/usr/bin/env python3
"""Dry-run de todos os templates contra o serving: valida SQL e mede custo.

Custo zero (``dry_run=True`` não fatura). Falha (exit 1) se algum template
estourar ``BQ_MAX_BYTES_BILLED`` — é o mesmo teto aplicado em produção.

Uso::

    GCP_PROJECT=panorama-escola-staging \
    BQ_SERVING_DATASET=panorama_serving \
    BQ_LOCATION=us-central1 \
    .venv/bin/python scripts/dry_run_templates.py
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from google.cloud import bigquery  # noqa: E402

from panorama_api.repositories import queries  # noqa: E402
from panorama_api.repositories.bigquery import (  # noqa: E402
    BigQuerySettings,
    GoogleBigQueryClient,
    PageRequest,
    QueryExecutor,
)
from panorama_api.repositories.bigquery.templates import TEMPLATES  # noqa: E402
from panorama_api.repositories.queries import Params, TableRef  # noqa: E402

#: Filtros representativos por template (mesmos recortes da medição de 2026-11-17).
SAMPLES: dict[str, dict[str, object]] = {
    "schools": {"co_municipio": "3106200"},
    "school": {"co_entidade": "31000000"},
    "school_exists": {"co_entidade": "31000000"},
    "school_location": {"co_entidade": "31000000"},
    "school_history": {"co_entidade": "31000000"},
    "school_indicators": {"co_entidade": "31000000"},
    "market": {"co_municipio": "3106200", "nu_ano_censo": 2024},
    "market_share": {"co_municipio": "3106200", "nu_ano_censo": 2024, "etapa": "fund_ai"},
    "market_concentration": {
        "co_municipio": "3106200",
        "nu_ano_censo": 2024,
        "etapa": "fund_ai",
    },
}

#: Orçamento que precisa fechar (card `t_b721d810`, decisão D5): as duas
#: consultas de `/v1/schools/{co_entidade}/location`, somadas, não podem passar
#: de 16 MiB. A existência projeta só `co_entidade` em `mart_escola` (filtro
#: `is_mg`); em `dim_escola` o filtro sozinho custa ~25 MB e estoura o teto.
#: Reusar `get_school()` (todas as colunas) estouraria ainda mais.
ORCAMENTO_LOCATION = ("school_exists", "school_location")
ORCAMENTO_LOCATION_MAX_BYTES = 16777216

#: Detalhe da escola (`t_eed1c14b`): teto do endpoint é o teto global de
#: faturamento (256 MB). Acima de 192 MB o valor precisa ser registrado e
#: devolvido ao planner antes de continuar — o gatilho não falha o script, só
#: sinaliza.
SCHOOL_DETAIL_MAX_BYTES = 268435456
SCHOOL_DETAIL_GATILHO_REVISAO_BYTES = 192 * 1024 * 1024

#: CNPJ raiz usado nas amostras de mantenedora (8 dígitos, zero à esquerda).
SAMPLE_CNPJ_RAIZ = "00012345"

#: Orçamento do `/schools/{co_entidade}/evolution` (`A5`, decisão D8): a série
#: das 6 flags com projeção mínima (9 colunas) precisa caber em 32 MiB por
#: escola. Baseline do mart: 16,9 MB. Reusar `MART_ESCOLA_SELECT` no histórico
#: custa 123 MB e estouraria o teto.
ORCAMENTO_EVOLUTION = ("school_evolution",)
ORCAMENTO_EVOLUTION_MAX_BYTES = 33554432

#: Orçamento do `/municipios/{co_municipio}/contexto` (`t_d070bbf0`): a linha de
#: `mart_contexto_municipio` (29 colunas, 1 linha por município) precisa caber em
#: 2 MiB. Baseline do planejamento (2026-12-06): 529 750 bytes (0,5 MB).
ORCAMENTO_CONTEXTO = ("contexto_municipio",)
ORCAMENTO_CONTEXTO_MAX_BYTES = 2097152

#: Referência da POF (`t_38ccca44`): `dim_razao_educacao` tem 14 linhas e o
#: alvo do card é ≤ 1 MiB (baseline do planejamento: 15 742 bytes, igual com e
#: sem filtro de `edicao`). Acima de 8 MiB o card manda parar e devolver ao
#: planner — por isso o teto duro é esse, e não o `BQ_MAX_BYTES_BILLED`.
RAZAO_EDUCACAO_ALVO_BYTES = 1048576
RAZAO_EDUCACAO_MAX_BYTES = 8388608
RAZAO_EDUCACAO_CONSULTAS = ("razao_educacao", "razao_educacao_edicao")

#: Orçamento do ENEM por escola (`t_1a065e57`): `mart_escola_resultado`
#: (18 colunas, 1 624 linhas publicadas). O card fixa alvo ≤ 1 MiB lidos —
#: `--dry_run` mediu 290 656 bytes; o piso de faturamento do BigQuery é 10 MiB
#: por consulta. O teto duro aqui é o próprio alvo do card: acima dele o
#: script falha (exit 1) para a medição ser registrada e devolvida ao planner.
ORCAMENTO_ENEM = ("school_enem",)
ORCAMENTO_ENEM_MAX_BYTES = 1048576

#: Orçamento do potencial do entorno (`t_1a424fa7`): a rota aceita `ano`
#: opcional e o dry-run do BigQuery não desconta a poda por cluster
#: (`co_entidade`) — só a partição (`nu_ano_censo`). Por isso dois templates:
#: com `ano` (uma partição, ~0,53 MB estimados) e a série inteira (pior caso =
#: tabela inteira: 22.576 linhas × 16 colunas × 8,8 B/célula ≈ 3,2 MB).
#: Alvos do card: ≤ 1 MiB com `ano` e ≤ 4 MiB sem `ano`; tetos duros de
#: 1 MiB e 8 MiB (acima deles o script falha e devolve ao planner).
ORCAMENTO_POTENCIAL = ("school_potencial",)
ORCAMENTO_POTENCIAL_MAX_BYTES = 1048576
ORCAMENTO_POTENCIAL_SERIE = ("school_potencial_serie",)
ORCAMENTO_POTENCIAL_SERIE_MAX_BYTES = 8388608

#: Orçamentos por conjunto de consultas medidas em `production_queries`.
#: Cada entrada é `(consultas, teto em bytes, rótulo)`.
ORCAMENTOS: tuple[tuple[tuple[str, ...], int, str], ...] = (
    (
        ORCAMENTO_LOCATION,
        ORCAMENTO_LOCATION_MAX_BYTES,
        "orçamento do /location",
    ),
    (
        ORCAMENTO_EVOLUTION,
        ORCAMENTO_EVOLUTION_MAX_BYTES,
        "orçamento do /evolution",
    ),
    (
        ORCAMENTO_CONTEXTO,
        ORCAMENTO_CONTEXTO_MAX_BYTES,
        "orçamento do /contexto",
    ),
    (
        ORCAMENTO_ENEM,
        ORCAMENTO_ENEM_MAX_BYTES,
        "orçamento do /enem",
    ),
    (
        ORCAMENTO_POTENCIAL,
        ORCAMENTO_POTENCIAL_MAX_BYTES,
        "orçamento do /potencial (com ano)",
    ),
    (
        ORCAMENTO_POTENCIAL_SERIE,
        ORCAMENTO_POTENCIAL_SERIE_MAX_BYTES,
        "orçamento do /potencial (série)",
    ),
)

#: Escola usada nas amostras de escola/geolocalização (8 dígitos).
SAMPLE_CO_ENTIDADE = "31000000"
#: Município usado nas amostras de mercado/contexto (7 dígitos, MG).
SAMPLE_CO_MUNICIPIO = "3106200"
#: Edição da POF usada na amostra filtrada da tabela de referência
#: (`t_38ccca44`): a edição de calibração, publicada sem `data_referencia_precos`.
SAMPLE_EDICAO_POF = "2024-2025"


def production_queries(project: str, dataset: str) -> dict[str, tuple[str, Params]]:
    """Consultas de `repositories/queries.py` — o caminho real do `/v1`.

    O registry `TEMPLATES` acima é a camada de consulta parametrizada; as
    consultas abaixo são as que a API executa hoje. Os endpoints de mantenedora
    são medidos por aqui porque reusam `SHARE_SELECT`/`LEFT JOIN` da camada real
    — medir um segundo SQL equivalente mediria outra coisa (D9).
    """

    def fq(table: str) -> str:
        return f"`{project}.{dataset}.{table}`"

    tabela: TableRef = fq
    return {
        # View de publicação (1 linha): é o SQL real que `/v1/meta`, o
        # `/health` e o seletor de ano consomem (card t_a47b53c7).
        "meta_publicacao": queries.meta_publicacao(tabela),
        # `/v1/schools/{co_entidade}/location` (A3): existência com projeção
        # mínima + dimensão geo. A soma das duas é o orçamento de 16 MiB.
        "school_exists": queries.school_exists_min(
            tabela, co_entidade=SAMPLE_CO_ENTIDADE
        ),
        # `/v1/schools/{co_entidade}` (card `t_eed1c14b`): detalhe com as 31
        # colunas de `dim_escola`; é a 2ª consulta mais cara da v1.
        "school_detail": queries.school_detail(
            tabela, co_entidade=SAMPLE_CO_ENTIDADE
        ),
        "school_location": queries.school_location(
            tabela, co_entidade=SAMPLE_CO_ENTIDADE
        ),
        # `/v1/schools/{co_entidade}/evolution` (A5): projeção mínima das 6
        # flags de mudança. O teto de 32 MiB é checado depois da medição.
        "school_evolution": queries.school_evolution(
            tabela, co_entidade=SAMPLE_CO_ENTIDADE
        ),
        # `/v1/schools/{co_entidade}/indicators` (card `t_517adc32`): projeção
        # derivada de `EXPECTED_COLUMNS["mart_escola_indicadores"]` (82 colunas
        # com as 38 de eficiência do mvp-5). O dry-run falha se alguma coluna
        # nova não existir no serving (fail-closed).
        "indicators": queries.school_indicators(
            tabela, co_entidade=SAMPLE_CO_ENTIDADE, ano=None
        ),
        # Razão alunos/docente aproximada por etapa (`fato_escola_etapa_ano`,
        # card `t_fb487c9d`): projeção mínima de 9 colunas, por escola × ano.
        # A view é particionada por `nu_ano_censo`: uma partição custa ~218 MB
        # (sem o filtro de ano o scan passa do teto de 256 MB).
        "school_etapa_razao": queries.school_etapa_razao(
            tabela, co_entidade=SAMPLE_CO_ENTIDADE, ano=2025
        ),
        # `/v1/schools/{co_entidade}/enem` (card `t_1a065e57`): lista plana da
        # `mart_escola_resultado` (18 colunas, 2024–2025). Alvo ≤ 1 MiB lidos.
        "school_enem": queries.school_enem(
            tabela, co_entidade=SAMPLE_CO_ENTIDADE
        ),
        # `/v1/schools/{co_entidade}/potencial` (card `t_1a424fa7`): os dois
        # caminhos do endpoint — com `ano` (uma partição de `nu_ano_censo`) e
        # a série inteira (sem `ano`). Cenário por raio 1,5/3/5 km.
        "school_potencial": queries.school_potencial(
            tabela, co_entidade=SAMPLE_CO_ENTIDADE, ano=2025
        ),
        "school_potencial_serie": queries.school_potencial(
            tabela, co_entidade=SAMPLE_CO_ENTIDADE, ano=None
        ),
        # `/v1/municipios/{co_municipio}/contexto` (card `t_d070bbf0`): uma linha
        # de `mart_contexto_municipio` (29 colunas), orçamento de 2 MiB.
        "contexto_municipio": queries.contexto_municipio(
            tabela, co_municipio=SAMPLE_CO_MUNICIPIO
        ),
        # `/v1/markets/{co_municipio}` (card `t_f9b7b7d0`): projeção derivada
        # de `EXPECTED_COLUMNS["mart_mercado"]` (inclui as 3 colunas de
        # eficiência do mvp-5: n_escolas_razao, razao_alunos_docente_vinculo,
        # is_sigilo_agregado). Medir as duas consultas do endpoint — a da mart
        # de mercado e a de concentração (que não mudou).
        "market": queries.market(
            tabela, co_municipio=SAMPLE_CO_MUNICIPIO, ano=2024, etapa=None
        ),
        "market_concentration": queries.concentracao(
            tabela, co_municipio=SAMPLE_CO_MUNICIPIO, ano=2024, etapa=None
        ),
        # `/v1/referencias/razao-educacao` (card `t_38ccca44`): lista plana da
        # `dim_razao_educacao` (14 linhas). Mede as duas formas do endpoint —
        # sem filtro e com `edicao` — porque a cláusula `WHERE edicao = @edicao`
        # só existe no caminho filtrado.
        "razao_educacao": queries.razao_educacao(tabela, edicao=None),
        "razao_educacao_edicao": queries.razao_educacao(
            tabela, edicao=SAMPLE_EDICAO_POF
        ),
        "mantenedora": queries.dim_mantenedora(tabela, cnpj_raiz=SAMPLE_CNPJ_RAIZ),
        "mantenedora_share": queries.mantenedora_share(
            tabela,
            cnpj_raiz=SAMPLE_CNPJ_RAIZ,
            ano=2024,
            etapa="bas",
            co_municipio=None,
            limit=50,
            offset=0,
        ),
        # Busca livre de `/v1/schools` (M1, card t_b69acec0): mede a cláusula
        # `STRPOS(no_escola_busca, @q)` com o teto de `BQ_MAX_BYTES_BILLED`.
        "schools_busca": queries.search_schools(
            tabela,
            q="joao",
            co_entidade=None,
            co_municipio=None,
            tp_dependencia=None,
            apenas_ativas=False,
            limit=20,
            offset=0,
        ),
    }


def measure_sql(bq, sql: str, params: Params) -> int:  # noqa: ANN001
    """Dry-run de um SQL já montado (`@param` do template): custo zero."""
    config = bigquery.QueryJobConfig(
        dry_run=True,
        use_query_cache=False,
        query_parameters=[
            bigquery.ScalarQueryParameter(name, type_, value) for name, type_, value in params
        ],
    )
    return int(bq.query(sql, job_config=config).total_bytes_processed or 0)


class DryRunClient:
    """Executa dry-run e guarda ``total_bytes_processed`` por endpoint."""

    def __init__(self, settings: BigQuerySettings) -> None:
        self._settings = settings
        self._bq = bigquery.Client(project=settings.project, location=settings.location)
        self._configs = GoogleBigQueryClient(settings, client=self._bq)
        self.bytes_processed: dict[str, int] = {}

    @property
    def bq(self):  # noqa: ANN201
        return self._bq

    def run_query(self, *, sql, endpoint, parameters, timeout_s):  # noqa: ANN001
        config = self._configs.build_job_config(endpoint=endpoint, parameters=parameters)
        config.dry_run = True
        job = self._bq.query(sql, job_config=config)
        self.bytes_processed[endpoint] = int(job.total_bytes_processed or 0)
        return []


def main() -> int:
    env = dict(os.environ)
    settings = BigQuerySettings.from_env(env)
    client = DryRunClient(settings)
    executor = QueryExecutor(settings=settings, client=client)

    print(
        f"projeto={settings.project} dataset={settings.dataset} "
        f"location={settings.location} teto={settings.max_bytes_billed} bytes"
    )
    print(f"{'template':<22}{'bytes':>14}{'MB':>8}  status")

    failures: list[str] = []
    for name in sorted(TEMPLATES):
        try:
            executor.execute(name, SAMPLES[name], PageRequest())
        except Exception as exc:  # noqa: BLE001 - relatório precisa seguir
            failures.append(f"{name}: {type(exc).__name__}: {exc}")
            print(f"{name:<22}{'-':>14}{'-':>8}  ERRO: {type(exc).__name__}: {exc}")
            continue
        measured = client.bytes_processed.get(name, 0)
        status = "ok" if measured <= settings.max_bytes_billed else "ACIMA DO TETO"
        if status != "ok":
            failures.append(f"{name}: {measured} bytes > teto {settings.max_bytes_billed}")
        print(f"{name:<22}{measured:>14}{measured / 1e6:>8.1f}  {status}")

    print()
    print("consultas do /v1 (repositories/queries.py)")
    print(f"{'consulta':<22}{'bytes':>14}{'MB':>8}  status")
    medidos_prod: dict[str, int] = {}
    for name, (sql, params) in sorted(
        production_queries(settings.project, settings.dataset).items()
    ):
        try:
            measured = measure_sql(client.bq, sql, params)
        except Exception as exc:  # noqa: BLE001 - relatório precisa seguir
            failures.append(f"{name}: {type(exc).__name__}: {exc}")
            print(f"{name:<22}{'-':>14}{'-':>8}  ERRO: {type(exc).__name__}: {exc}")
            continue
        medidos_prod[name] = measured
        status = "ok" if measured <= settings.max_bytes_billed else "ACIMA DO TETO"
        if status != "ok":
            failures.append(f"{name}: {measured} bytes > teto {settings.max_bytes_billed}")
        print(f"{name:<22}{measured:>14}{measured / 1e6:>8.1f}  {status}")

    #: Orçamentos por endpoint (ex.: `/location` = soma de duas consultas).
    for consultas, teto, rotulo in ORCAMENTOS:
        if not all(name in medidos_prod for name in consultas):
            continue
        total = sum(medidos_prod[name] for name in consultas)
        dentro = total <= teto
        print()
        print(
            f"{rotulo}: {' + '.join(consultas)} = {total} bytes "
            f"({total / 1e6:.1f} MB) teto={teto} bytes  "
            f"{'ok' if dentro else 'ACIMA DO ORÇAMENTO'}"
        )
        if not dentro:
            failures.append(
                f"{' + '.join(consultas)}: {total} bytes > orçamento {teto}"
            )

    #: Detalhe da escola (`t_eed1c14b`): teto do endpoint + gatilho de revisão.
    medido_detalhe = medidos_prod.get("school_detail")
    if medido_detalhe is not None:
        dentro_detalhe = medido_detalhe <= SCHOOL_DETAIL_MAX_BYTES
        print()
        print(
            f"school_detail = {medido_detalhe} bytes "
            f"({medido_detalhe / 1e6:.1f} MB) teto={SCHOOL_DETAIL_MAX_BYTES} bytes  "
            f"{'ok' if dentro_detalhe else 'ACIMA DO TETO'}"
        )
        if medido_detalhe > SCHOOL_DETAIL_GATILHO_REVISAO_BYTES:
            print(
                "ATENCAO: school_detail acima do gatilho de revisao "
                f"({SCHOOL_DETAIL_GATILHO_REVISAO_BYTES} bytes) — registrar a "
                "medicao em docs/api-v1.md e devolver ao planner."
            )
        if not dentro_detalhe:
            failures.append(
                f"school_detail: {medido_detalhe} bytes > teto {SCHOOL_DETAIL_MAX_BYTES}"
            )

    #: Referência da POF (`t_38ccca44`): alvo ≤ 1 MiB por consulta e teto duro
    #: de 8 MiB. Estourar o alvo só avisa (registrar no `docs/api-v1.md`);
    #: estourar o teto duro falha o script e devolve ao planner.
    for consulta in RAZAO_EDUCACAO_CONSULTAS:
        medido = medidos_prod.get(consulta)
        if medido is None:
            continue
        dentro = medido <= RAZAO_EDUCACAO_MAX_BYTES
        print()
        print(
            f"{consulta} = {medido} bytes ({medido / 1e6:.2f} MB) "
            f"alvo={RAZAO_EDUCACAO_ALVO_BYTES} teto={RAZAO_EDUCACAO_MAX_BYTES} bytes  "
            f"{'ok' if dentro else 'ACIMA DO TETO'}"
        )
        if medido > RAZAO_EDUCACAO_ALVO_BYTES:
            print(
                "ATENCAO: acima do alvo do card (1 MiB) — registrar a medicao "
                "em docs/api-v1.md e justificar antes do review."
            )
        if not dentro:
            failures.append(
                f"{consulta}: {medido} bytes > teto {RAZAO_EDUCACAO_MAX_BYTES}"
            )

    if failures:
        print("\nFALHAS:")
        for failure in failures:
            print(f"  - {failure}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
