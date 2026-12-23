"""Fixtures dos testes herméticos da camada BigQuery (sem rede/credencial)."""

from __future__ import annotations

from typing import Any, Mapping, Sequence

import pytest

from panorama_api.repositories.bigquery import BigQuerySettings
from panorama_api.repositories.bigquery.parameters import ParamType


class FakeQueryClient:
    """Client falso: registra as chamadas e devolve linhas pré-definidas."""

    def __init__(self, rows: Sequence[Mapping[str, Any]] = (), error: Exception | None = None):
        self.rows = [dict(row) for row in rows]
        self.error = error
        self.calls: list[dict[str, Any]] = []

    def run_query(
        self,
        *,
        sql: str,
        endpoint: str,
        parameters: Sequence[tuple[str, ParamType, Any]],
        timeout_s: float,
    ) -> list[Mapping[str, Any]]:
        self.calls.append(
            {
                "sql": sql,
                "endpoint": endpoint,
                "parameters": tuple(parameters),
                "timeout_s": timeout_s,
            }
        )
        if self.error is not None:
            raise self.error
        return [dict(row) for row in self.rows]

    @property
    def last_sql(self) -> str:
        return self.calls[-1]["sql"]

    @property
    def last_params(self) -> dict[str, Any]:
        return {name: value for name, _type, value in self.calls[-1]["parameters"]}


@pytest.fixture
def settings() -> BigQuerySettings:
    return BigQuerySettings(project="panorama-escola-staging", dataset="panorama_serving")


@pytest.fixture
def fake_client() -> FakeQueryClient:
    return FakeQueryClient()

"""Fixtures hermética: repositório fake no lugar do BigQuery (sem rede, sem dataset)."""


from datetime import UTC, datetime
from typing import Any, Iterator

import pytest
from fastapi.testclient import TestClient

from panorama_api.config import Settings
from panorama_api.contract import OFERTA_ETAPAS
from panorama_api.core.texto import normalizar_busca
from panorama_api.main import create_app
from panorama_api.repositories.expected_schema import EXPECTED_COLUMNS

#: Chamadas do repositório que não são consulta de dados do render:
#: validação de schema do startup e snapshot de publicação (amortizado por TTL).
CHAMADAS_DE_INFRA = frozenset({"get_table_columns", "get_meta_publicacao"})


def null_row(table: str, **overrides: Any) -> dict[str, Any]:
    """Linha com todas as colunas do mart em NULL; overrides preenchem só o que importa."""
    row: dict[str, Any] = {column: None for column in EXPECTED_COLUMNS[table]}
    row.update(overrides)
    return row


def school_row(**overrides: Any) -> dict[str, Any]:
    #: `no_escola_busca` é derivada de `no_entidade` pela regra do macro
    #: (como no serving); overrides podem fixá-la explicitamente.
    no_entidade = overrides.get("no_entidade", "ESCOLA MODELO")
    no_escola_busca = overrides.get(
        "no_escola_busca",
        None if no_entidade is None else normalizar_busca(no_entidade),
    )
    row = null_row(
        "dim_escola",
        co_entidade="31000001",
        no_entidade=no_entidade,
        no_escola_busca=no_escola_busca,
        co_municipio="3106200",
        no_municipio="BELO HORIZONTE",
        sg_uf="MG",
        tp_dependencia="4",
        tp_categoria_escola_privada="1",
        tp_localizacao="1",
        tp_situacao_funcionamento="1",
        cnpj_raiz_mantenedora="00012345",
        is_cnpj_generic=False,
        is_oferta_desconhecida=False,
        nu_ano_ultimo_registro=2025,
        n_anos_serie=6,
        ano_primeiro_registro=2020,
        ano_ultimo_registro=2025,
    )
    for etapa in OFERTA_ETAPAS:
        row[f"of_{etapa}"] = 1
    row.update(overrides)
    return row


def recorte_row(**overrides: Any) -> dict[str, Any]:
    """Linha do recorte da busca web: `dim_escola` + métricas do ano.

    As colunas de oferta (`of_*`) ficam na linha só para o fake filtrar por
    etapa — o SQL as usa no `WHERE`, não no `SELECT`.
    """
    row: dict[str, Any] = {
        "co_entidade": "31000001",
        "no_entidade": "ESCOLA MODELO",
        "co_municipio": "3106200",
        "no_municipio": "BELO HORIZONTE",
        "tp_dependencia": "4",
        "tp_situacao_funcionamento": "1",
        "qt_mat_bas": 680,
        "is_qt_mat_bas_missing": False,
        "share_privado_pct": 12.5,
        "crescimento_yoy_pct": 3.2,
    }
    for etapa in OFERTA_ETAPAS:
        row[f"of_{etapa}"] = 1
    row.update(overrides)
    return row


def history_row(**overrides: Any) -> dict[str, Any]:
    row = null_row(
        "mart_escola",
        nu_ano_censo=2025,
        co_entidade="31000001",
        no_entidade="ESCOLA MODELO",
        co_municipio="3106200",
        no_municipio="BELO HORIZONTE",
        is_mg=True,
        tp_dependencia="4",
        is_cnpj_generic=False,
        is_oferta_desconhecida=False,
        qt_mat_bas=120,
        is_qt_mat_bas_missing=False,
        n_etapas_metodologia_incomparavel=0,
        latitude=-19.9,
        longitude=-43.9,
        geocode_precision="rua",
        confidence_score=0.95,
        needs_review=0,
    )
    for etapa in OFERTA_ETAPAS:
        row[f"of_{etapa}"] = 1
    row.update(overrides)
    return row


def indicator_row(**overrides: Any) -> dict[str, Any]:
    row = null_row(
        "mart_escola_indicadores",
        co_entidade="31000001",
        nu_ano_censo=2025,
        no_entidade="ESCOLA MODELO",
        co_municipio="3106200",
        no_municipio="BELO HORIZONTE",
        cnpj_raiz_mantenedora="00012345",
        is_cnpj_generic=False,
        is_oferta_desconhecida=False,
        qt_mat_bas=120,
        is_qt_mat_bas_missing=False,
        retencao_liquida_proxy_pct=98.5,
        is_abaixo_porte=False,
        n_etapas_metodologia_incomparavel=0,
        # -- 38 colunas de eficiência do serving mvp-5 (V9-E2) ---------------
        razao_alunos_docente=9.8,
        is_razao_alunos_docente_missing=False,
        is_razao_alunos_docente_nao_aplicavel=False,
        is_razao_alunos_docente_inconsistente=False,
        is_razao_alunos_docente_abaixo_porte=False,
        possui_atu=True,
        possui_had=True,
        possui_dsu=True,
        atu_media_alunos_turma_creche=14.2,
        is_atu_media_alunos_turma_creche_missing=False,
        atu_media_alunos_turma_pre=16.8,
        is_atu_media_alunos_turma_pre_missing=False,
        atu_media_alunos_turma_fund_ai=15.3,
        is_atu_media_alunos_turma_fund_ai_missing=False,
        atu_media_alunos_turma_fund_af=14.1,
        is_atu_media_alunos_turma_fund_af_missing=False,
        atu_media_alunos_turma_med=13.5,
        is_atu_media_alunos_turma_med_missing=False,
        had_media_horas_aula_creche=4.6,
        is_had_media_horas_aula_creche_missing=False,
        had_media_horas_aula_pre=5.0,
        is_had_media_horas_aula_pre_missing=False,
        had_media_horas_aula_fund_ai=5.2,
        is_had_media_horas_aula_fund_ai_missing=False,
        had_media_horas_aula_fund_af=5.1,
        is_had_media_horas_aula_fund_af_missing=False,
        had_media_horas_aula_med=4.8,
        is_had_media_horas_aula_med_missing=False,
        dsu_pct_docentes_superior_creche=55.0,
        is_dsu_pct_docentes_superior_creche_missing=False,
        dsu_pct_docentes_superior_pre=60.0,
        is_dsu_pct_docentes_superior_pre_missing=False,
        dsu_pct_docentes_superior_fund_ai=62.0,
        is_dsu_pct_docentes_superior_fund_ai_missing=False,
        dsu_pct_docentes_superior_fund_af=58.0,
        is_dsu_pct_docentes_superior_fund_af_missing=False,
        dsu_pct_docentes_superior_med=64.0,
        is_dsu_pct_docentes_superior_med_missing=False,
    )
    row.update(overrides)
    return row


#: Valores reais da escola 31004651 em 2025 (amostra do card `t_fb487c9d`):
#: creche não ofertada (flag `nao_aplicavel`); as demais etapas com razão
#: aproximada publicada no `fato_escola_etapa_ano`.
_RAZAO_ETAPA_PADRAO: dict[str, dict[str, Any]] = {
    "creche": {
        "razao_alunos_docente_aprox": None,
        "is_razao_alunos_docente_nao_aplicavel": True,
    },
    "pre": {"razao_alunos_docente_aprox": 6.909090909090909},
    "fund_ai": {"razao_alunos_docente_aprox": 15.277777777777779},
    "fund_af": {"razao_alunos_docente_aprox": 20.25},
    "med": {"razao_alunos_docente_aprox": 18.135593220338983},
}


def etapa_razao_row(etapa: str = "fund_ai", **overrides: Any) -> dict[str, Any]:
    """Linha de `fato_escola_etapa_ano` (razão aproximada por etapa)."""
    padrao = _RAZAO_ETAPA_PADRAO.get(etapa, {})
    row = null_row(
        "fato_escola_etapa_ano",
        nu_ano_censo=2025,
        co_entidade="31000001",
        etapa=etapa,
        razao_alunos_docente_aprox=padrao.get("razao_alunos_docente_aprox"),
        tem_razao_alunos_docente=True,
        is_razao_alunos_docente_missing=False,
        is_razao_alunos_docente_nao_aplicavel=padrao.get(
            "is_razao_alunos_docente_nao_aplicavel", False
        ),
        is_razao_alunos_docente_inconsistente=False,
        is_razao_alunos_docente_abaixo_porte=False,
    )
    row.update(overrides)
    return row


def etapa_razao_rows(**overrides: Any) -> list[dict[str, Any]]:
    """As 5 etapas de `etapa_razao_row` para o mesmo ano/escola."""
    return [
        etapa_razao_row(etapa, **overrides)
        for etapa in ("creche", "pre", "fund_ai", "fund_af", "med")
    ]


def evolution_row(**overrides: Any) -> dict[str, Any]:
    """Linha de `mart_escola` para `/evolution` (flags NULL por padrão)."""
    row = null_row(
        "mart_escola",
        co_entidade="31000001",
        nu_ano_censo=2025,
        is_mg=True,
        n_etapas_metodologia_incomparavel=0,
    )
    row.update(overrides)
    return row


def competidor_row(**overrides: Any) -> dict[str, Any]:
    row = null_row(
        "mart_competidores",
        nu_ano_censo=2025,
        co_entidade="31000001",
        no_entidade="ESCOLA MODELO",
        co_municipio="3106200",
        qt_mat_bas=120,
        rank_mat_bas_municipio=3,
        n_concorrentes_privados_municipio=10,
        n_concorrentes_com_matricula_bas=8,
        lider_no_entidade="ESCOLA LIDER",
        lider_qt_mat_bas=300,
        gap_mat_bas_para_lider=-180,
    )
    row.update(overrides)
    return row


def enem_row(**overrides: Any) -> dict[str, Any]:
    """Linha de `mart_escola_resultado` (escola × ano).

    Default = resultado de 2025 (`qt_participantes=68`, médias publicadas) para
    que overrides provem flags, NULL e zero observado. Os valores das médias
    são os publicados pelo mart (precisão cheia — nada é arredondado pela API).
    """
    row = null_row(
        "mart_escola_resultado",
        nu_ano_censo=2025,
        co_entidade="31000001",
        sg_uf="MG",
        co_municipio="3106200",
        no_entidade="ESCOLA MODELO",
        qt_participantes=68,
        is_sem_participante_enem=False,
        is_abaixo_n_minimo=False,
        qt_nota_cn=68,
        qt_nota_ch=68,
        qt_nota_lc=68,
        qt_nota_mt=68,
        qt_nota_redacao=68,
        media_cn=654.9161764705879,
        media_ch=652.6617647058822,
        media_lc=650.0911764705883,
        media_mt=815.5867647058824,
        media_redacao=875.8823529411765,
    )
    row.update(overrides)
    return row


def potencial_row(**overrides: Any) -> dict[str, Any]:
    """Linha de `mart_potencial_escola` (escola × ano) no estado `ok`.

    Default = uma escola privada ativa geocodificada em 2025 (3 anéis, 518
    alunos): overrides provam os 6 `status_estimativa`, o `NULL ≠ 0` e o
    zero observado (`qt_mat_bas = 0`). Valores pass-through — a API não
    recalcula nem arredonda.
    """
    row = null_row(
        "mart_potencial_escola",
        co_entidade="31000001",
        nu_ano_censo=2025,
        is_geocode_utilizavel=True,
        motivo_sem_raio=None,
        ticket_implicito_min=2380.52,
        ticket_implicito_max=2591.13,
        ticket_implicito_anel_1_5=2380.52,
        ticket_implicito_anel_3=2419.65,
        ticket_implicito_anel_5=2591.13,
        razao_ticket_aneis=1.088475,
        flg_divergencia_ticket_anel=False,
        qt_mat_bas=518,
        is_qt_mat_bas_missing=False,
        estimativa_gasto_escola_min_mensal=1233109.36,
        estimativa_gasto_escola_max_mensal=1342205.34,
        status_estimativa="ok",
    )
    row.update(overrides)
    return row


def market_row(**overrides: Any) -> dict[str, Any]:
    row = null_row(
        "mart_mercado",
        co_municipio="3106200",
        nu_ano_censo=2025,
        etapa="bas",
        n_escolas_ativas=100,
        n_escolas_publicas=70,
        n_escolas_privadas=30,
        n_escolas_mat_linha_missing=1,
        n_escolas_mat_valor_missing=2,
        n_escolas_mat_missing=3,
        n_escolas_com_linha_matricula=99,
        qt_mat_total=50000.0,
        qt_mat_publica=35000.0,
        qt_mat_privada=15000.0,
        pct_privada_no_total_pct=30.0,
        n_escolas_entraram=None,
        n_escolas_ativas_com_baseline=None,
        n_escolas_sairam=None,
    )
    row.update(overrides)
    return row


def concentracao_row(**overrides: Any) -> dict[str, Any]:
    row = null_row(
        "mart_concentracao",
        co_municipio="3106200",
        nu_ano_censo=2025,
        etapa="bas",
        recorte="privadas",
        nivel="municipio",
        n_competidores=30,
        hhi=1200.0,
        share_lider_pct=22.5,
        c4_pct=60.0,
        soma_share_pct=100.0,
    )
    row.update(overrides)
    return row


def share_row(**overrides: Any) -> dict[str, Any]:
    row = null_row(
        "mart_market_share",
        co_municipio="3106200",
        nu_ano_censo=2025,
        etapa="bas",
        entidade_tipo="escola",
        id_entidade="31000001",
        no_entidade="ESCOLA MODELO",
        n_unidades=None,
        mat_entidade=120.0,
        n_escolas_privadas=30,
        n_escolas_ativas=100,
        qt_mat_privada=15000.0,
        qt_mat_total=50000.0,
        share_privado_pct=0.8,
        share_total_pct=0.24,
        is_abaixo_porte=False,
        no_grupo=None,
        razao_social=None,
    )
    row.update(overrides)
    return row


def mantenedora_row(**overrides: Any) -> dict[str, Any]:
    """Linha de `dim_mantenedora` (as 6 colunas publicadas)."""
    row = null_row(
        "dim_mantenedora",
        cnpj_raiz_mantenedora="00012345",
        cnpj_completo_amostra="00012345000190",
        no_municipio_principal="BELO HORIZONTE",
        nu_ano_ultimo_registro=2025,
        no_grupo="Rede CNPJ 00012345",
        razao_social="MANTENEDORA MODELO LTDA",
    )
    row.update(overrides)
    return row


def rede_serie_municipal_row(**overrides: Any) -> dict[str, Any]:
    """Linha agregada de `queries.rede_serie` no recorte municipal (V7-D R1/R2)."""
    row: dict[str, Any] = {
        "nu_ano_censo": 2025,
        "mat_rede": 4984,
        "n_unid": 7,
        "n_unid_com_mat": 7,
        "n_unid_missing": 0,
        "qt_mat_privada": 172322.0,
        "n_escolas_privadas": 819,
        "razao_social": None,
    }
    row.update(overrides)
    return row


def rede_serie_estadual_row(**overrides: Any) -> dict[str, Any]:
    """Linha agregada de `queries.rede_serie` no recorte estadual (MG)."""
    row: dict[str, Any] = {
        "nu_ano_censo": 2025,
        "mat_rede": 23217,
        "mat_rede_coberta": 23217,
        "n_unid": 42,
        "n_unid_com_mat": 42,
        "n_unid_missing": 0,
        "n_mun": 31,
        "qt_mat_privada_mg": 731981.0,
        "n_mun_denominador_nulo": 3,
        "municipio_maior_co_municipio": "3106200",
        "municipio_maior_no_municipio": "Belo Horizonte",
        "municipio_maior_mat_rede": 4984,
        "razao_social": None,
    }
    row.update(overrides)
    return row


def rede_unidade_row(**overrides: Any) -> dict[str, Any]:
    """Linha de unidade da rede (`mart_escola_indicadores` ⟕ `mart_escola`)."""
    row: dict[str, Any] = {
        "co_entidade": "31005347",
        "no_entidade": "ESCOLA SESI MARIZA ARAUJO",
        "co_municipio": "3106200",
        "no_municipio": "Belo Horizonte",
        "qt_mat_bas": 1383,
        "is_qt_mat_bas_missing": False,
        "crescimento_yoy_pct": 17.10414902624894,
        "share_privado_pct": 0.8025672868235049,
        "is_abaixo_porte": False,
        "rank_mat_municipio": 15,
        "of_creche": 0,
        "of_pre": 0,
        "of_fund_ai": 1,
        "of_fund_af": 1,
        "of_med": 1,
        "of_prof": 0,
        "of_esp": 1,
        "is_oferta_desconhecida": False,
    }
    row.update(overrides)
    return row


def municipio_row(**overrides: Any) -> dict[str, Any]:
    row = null_row(
        "dim_geografia",
        co_municipio="3106200",
        no_municipio="BELO HORIZONTE",
        co_uf="31",
        sg_uf="MG",
        is_mg=True,
    )
    row.update(overrides)
    return row


def contexto_row(**overrides: Any) -> dict[str, Any]:
    """Linha de `mart_contexto_municipio` (Censo 2022 + Estimativas) de BH.

    `pop_5_14` é derivada na mart (`pop_5_9 + pop_10_14`); os demais são valores
    publicados. Overrides com `None` provam que NULL continua NULL (nunca 0).
    """
    row = null_row(
        "mart_contexto_municipio",
        co_municipio="3106200",
        nu_ano_referencia=2022,
        pop_total=2315560,
        pop_0_4=140000,
        pop_5_9=170000,
        pop_10_14=200000,
        pop_15_19=190000,
        pop_20_24=200000,
        pop_25_29=210000,
        pop_30_39=380000,
        pop_40_49=330000,
        pop_50_59=250000,
        pop_60_69=160000,
        pop_70_mais=105560,
        pop_5_14=370000,
        qt_responsaveis_dpp=900000,
        renda_responsavel_media=3500.0,
        renda_responsavel_mediana=2500.0,
        pop_estimada=2420000,
        nu_ano_estimativa=2026,
        fonte_edicao_demografia="2022",
        fonte_arquivo_demografia="Censo2022_Demografia.xlsx",
        sha256_insumo_demografia=(
            "b9aa8dbd44a2c15c91a0bcb3f4b2b4638a8813c84d57f277b57735ae4e44d4e3"
        ),
        fonte_edicao_renda="2022",
        fonte_arquivo_renda="Censo2022_Renda_Responsavel.xlsx",
        sha256_insumo_renda=(
            "39f802a93ee87d6a9d323c082484d87df260c18d739cfcc227efbc9edc3ffb93"
        ),
        fonte_edicao_pop="2026",
        fonte_arquivo_pop="Estimativas_POP2026.xlsx",
        sha256_insumo_pop=(
            "de70fa60cac227cbc13270a26ccde291af94df086959f0958122aedf154d90b5"
        ),
    )
    row.update(overrides)
    return row


def razao_row(**overrides: Any) -> dict[str, Any]:
    """Linha de `dim_razao_educacao` (POF): edição de calibração, classe 1.

    Default `2024-2025` porque é a edição publicada **sem**
    `data_referencia_precos` (o caso que gera `PRECOS_SEM_DATA_REFERENCIA`);
    os testes da edição histórica sobrescrevem `edicao`, `fl_edicao_calibracao`
    e `data_referencia_precos`. NULL ≠ 0: overrides com `None` provam que a
    razão ausente continua `null`.
    """
    row = null_row(
        "dim_razao_educacao",
        edicao="2024-2025",
        fl_edicao_calibracao=True,
        classe_ordem=1,
        classe_rotulo="Até 1 salário mínimo",
        renda_lim_inf_brl=0.0,
        renda_lim_sup_brl=1518.0,
        renda_media_mensal_brl=980.55,
        despesa_educacao_media_mensal_brl=27.42,
        razao_educacao_renda=0.027964,
        qt_familias_expandida=18234911,
        qt_ucs_amostra=5321,
        data_referencia_precos=None,
        faixa_censo_id="censo_faixa_1",
        censo_lim_inf_brl=0.0,
        censo_lim_sup_brl=1518.0,
        sm_ref_pof_brl=1518.0,
        sm_ref_censo_brl=1212.0,
        fonte_despesa_url="https://ftp.ibge.gov.br/Orcamentos_Familiares/POF_2024_2025/despesa.zip",
        fonte_despesa_membro="despesa_coletiva.xlsx",
        fonte_despesa_aba="Despesa",
        sha256_despesa_zip=(
            "0e0c1c0b9f9b2c1f1b6f8f2f6a1a0b8c7d6e5f4a3b2c1d0e9f8a7b6c5d4e3f2a"
        ),
        sha256_despesa_membro=(
            "1f1f2e2d3c4b5a69788796a5b4c3d2e1f0a9b8c7d6e5f4a3b2c1d0e9f8a7b6c5"
        ),
        fonte_renda_url="https://ftp.ibge.gov.br/Orcamentos_Familiares/POF_2024_2025/renda.zip",
        fonte_renda_membro="renda_total.xlsx",
        fonte_renda_aba="Rendimento",
        sha256_renda_zip=(
            "2a2b3c4d5e6f708192a3b4c5d6e7f8091a2b3c4d5e6f708192a3b4c5d6e7f809"
        ),
        sha256_renda_membro=(
            "3b3c4d5e6f708192a3b4c5d6e7f8091a2b3c4d5e6f708192a3b4c5d6e7f8091a2"
        ),
        fonte_microdados_url=(
            "https://ftp.ibge.gov.br/Orcamentos_Familiares/POF_2024_2025/microdados.zip"
        ),
        fonte_microdados_membro="Dados_UC.csv",
        sha256_microdados_zip=(
            "4c4d5e6f708192a3b4c5d6e7f8091a2b3c4d5e6f708192a3b4c5d6e7f8091a2b3"
        ),
        sha256_microdados_membro=(
            "5d5e6f708192a3b4c5d6e7f8091a2b3c4d5e6f708192a3b4c5d6e7f8091a2b3c4"
        ),
    )
    row.update(overrides)
    return row


def full_schema() -> dict[str, dict[str, str]]:
    return {table: dict(columns) for table, columns in EXPECTED_COLUMNS.items()}


def location_row(**overrides: Any) -> dict[str, Any]:
    """Linha de `dim_escola_geolocalizacao` com coordenada (overrides mudam o resto)."""
    row = null_row(
        "dim_escola_geolocalizacao",
        co_entidade="31000001",
        endereco_origem="RUA MODELO 100, BELO HORIZONTE - MG",
        ano_endereco_origem=2024,
        latitude=-19.9167,
        longitude=-43.9345,
        geocoder="nominatim",
        geocode_precision="rua",
        confidence_score=0.95,
        geocoded_at="2026-08-01T12:00:00",
        address_hash="hash-interno",
        is_current=1,
        needs_review=0,
    )
    row.update(overrides)
    return row


def meta_publicacao_row(**overrides: Any) -> dict[str, Any]:
    """Linha de `meta_publicacao` (snapshot publicado) para o repositório fake."""
    row: dict[str, Any] = {
        "active_run_id": "20261124T135047757810Z-f25f186dd6f5",
        "generation": 9,
        "published_at": datetime(2026, 11, 24, 13, 50, 47, tzinfo=UTC),
        "anos_disponiveis": [2020, 2021, 2022, 2023, 2024, 2025],
        "ano_mais_recente": 2025,
    }
    row.update(overrides)
    return row


class FakeRepository:
    """Implementação em memória do contrato de repositório (hermética)."""

    def __init__(
        self,
        *,
        schema: dict[str, dict[str, str]] | None = None,
        schools: list[dict[str, Any]] | None = None,
        history: list[dict[str, Any]] | None = None,
        indicators: list[dict[str, Any]] | None = None,
        competidores: list[dict[str, Any]] | None = None,
        enem: list[dict[str, Any]] | None = None,
        potencial: list[dict[str, Any]] | None = None,
        municipios: list[dict[str, Any]] | None = None,
        markets: list[dict[str, Any]] | None = None,
        concentracao: list[dict[str, Any]] | None = None,
        share: list[dict[str, Any]] | None = None,
        indice: list[dict[str, Any]] | None = None,
        recorte: list[dict[str, Any]] | None = None,
        meta_publicacao: dict[str, Any] | None = None,
        mantenedoras: list[dict[str, Any]] | None = None,
        locations: list[dict[str, Any]] | None = None,
        evolution: list[dict[str, Any]] | None = None,
        contexto: list[dict[str, Any]] | None = None,
        razao_educacao: list[dict[str, Any]] | None = None,
        rede_serie: list[dict[str, Any]] | None = None,
        rede_unidades: list[dict[str, Any]] | None = None,
        redes_indice: list[dict[str, Any]] | None = None,
        etapa_razao: list[dict[str, Any]] | None = None,
    ) -> None:
        self.schema = schema if schema is not None else full_schema()
        self.schools = schools or []
        self.history = history or []
        self.indicators = indicators or []
        self.competidores = competidores or []
        #: Linhas de `mart_escola_resultado` (ENEM por escola, escola × ano).
        self.enem = enem or []
        #: Linhas de `mart_potencial_escola` (potencial do entorno, escola × ano).
        self.potencial = potencial or []
        self.municipios = municipios or []
        self.markets = markets or []
        self.concentracao = concentracao or []
        self.share = share or []
        self.indice = indice if indice is not None else []
        #: Linhas do recorte da busca web (`dim_escola` ⟕ indicadores do ano).
        self.recorte = recorte or []
        #: Linha de `meta_publicacao` (None = nada publicado ⇒ `/v1/meta` 503).
        self.meta_publicacao = meta_publicacao
        #: Linhas de `dim_mantenedora` (dimensão da rede).
        self.mantenedoras = mantenedoras or []
        #: Linhas de `dim_escola_geolocalizacao` (dimensão geo corrente).
        self.locations = locations or []
        #: Linhas de `mart_escola` para `/evolution` (flags tri-estado).
        self.evolution = evolution or []
        #: Linhas de `mart_contexto_municipio` (contexto populacional/renda).
        self.contexto = contexto or []
        #: Linhas de `dim_razao_educacao` (classes de renda da POF).
        self.razao_educacao = razao_educacao or []
        #: Linhas já agregadas da série da rede (`queries.rede_serie`, V7-D R1).
        self.rede_serie = rede_serie or []
        #: Linhas de unidades da rede (`queries.rede_unidades`, V7-D R1).
        self.rede_unidades = rede_unidades or []
        #: Linhas de `mart_market_share` das mantenedoras (grão rede ×
        #: município) para o índice de redes (`queries.redes_indice`, V7-D R3).
        self.redes_indice = redes_indice or []
        #: Linhas de `fato_escola_etapa_ano` (razão aproximada por etapa).
        self.etapa_razao = (
            etapa_razao if etapa_razao is not None else etapa_razao_rows()
        )
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.errors: dict[str, Exception] = {}

    # -- helpers --------------------------------------------------------
    def _record(self, name: str, kwargs: dict[str, Any]) -> None:
        self.calls.append((name, kwargs))
        if name in self.errors:
            raise self.errors[name]

    @staticmethod
    def _page(rows: list[dict[str, Any]], limit: int, offset: int) -> list[dict[str, Any]]:
        # Espelha o SQL: `LIMIT limit + 1 OFFSET offset`.
        return rows[offset : offset + limit + 1]

    def methods_called(self) -> list[str]:
        return [name for name, _ in self.calls]

    def chamadas_de_dados(self) -> list[tuple[str, dict[str, Any]]]:
        """Chamadas do render, sem as de infraestrutura.

        Dois métodos do contrato não são consulta de dados do render:

        * `get_table_columns` — validação de schema do startup (uma vez por app);
        * `get_meta_publicacao` — snapshot de `meta_publicacao`, amortizado pelo
          TTL (`API_META_REFRESH_SECONDS`, default 300 s), não por página.

        Os testes de custo por render usam este recorte e afirmam o snapshot
        separadamente (no máximo 1 leitura por instância/TTL).
        """
        return [item for item in self.calls if item[0] not in CHAMADAS_DE_INFRA]

    # -- leituras -------------------------------------------------------
    def search_schools(self, **kwargs: Any) -> list[dict[str, Any]]:
        self._record("search_schools", kwargs)
        rows = self.schools
        if kwargs.get("co_entidade") is not None:
            rows = [r for r in rows if r["co_entidade"] == kwargs["co_entidade"]]
        if kwargs.get("co_municipio") is not None:
            rows = [r for r in rows if r["co_municipio"] == kwargs["co_municipio"]]
        if kwargs.get("q") is not None:
            termo = normalizar_busca(kwargs["q"])
            rows = [
                r
                for r in rows
                if termo
                in (r.get("no_escola_busca") or normalizar_busca(r.get("no_entidade") or ""))
            ]
        if kwargs.get("tp_dependencia") is not None:
            rows = [r for r in rows if r["tp_dependencia"] == kwargs["tp_dependencia"]]
        if kwargs.get("apenas_ativas"):
            rows = [r for r in rows if r["tp_situacao_funcionamento"] == "1"]
        return self._page(rows, kwargs["limit"], kwargs["offset"])

    def get_school(self, co_entidade: str) -> dict[str, Any] | None:
        self._record("get_school", {"co_entidade": co_entidade})
        for row in self.schools:
            if row["co_entidade"] == co_entidade:
                return row
        return None

    def get_school_detail(self, co_entidade: str) -> dict[str, Any] | None:
        """Espelha `queries.school_detail`: linha de `dim_escola` no recorte MG."""
        self._record("get_school_detail", {"co_entidade": co_entidade})
        for row in self.schools:
            if row["co_entidade"] == co_entidade and row.get("sg_uf") == "MG":
                return row
        return None

    def list_escolas_recorte(self, **kwargs: Any) -> list[dict[str, Any]]:
        """Espelha `queries.escolas_recorte`: filtros, `NULLS LAST` e LIMIT L+1."""
        self._record("list_escolas_recorte", kwargs)
        rows = [r for r in self.recorte if r.get("nu_ano_censo", kwargs["ano"]) == kwargs["ano"]]
        if kwargs.get("q") is not None:
            termo = kwargs["q"].lower()
            rows = [r for r in rows if termo in (r.get("no_entidade") or "").lower()]
        if kwargs.get("co_municipio") is not None:
            rows = [r for r in rows if r.get("co_municipio") == kwargs["co_municipio"]]
        if kwargs.get("etapa") is not None:
            rows = [r for r in rows if r.get(f"of_{kwargs['etapa']}") == 1]
        if kwargs.get("situacao") is not None:
            rows = [r for r in rows if r.get("tp_situacao_funcionamento") == kwargs["situacao"]]
        campo = {
            "nome": "no_entidade",
            "municipio": "no_municipio",
            "dependencia": "tp_dependencia",
            "matricula": "qt_mat_bas",
            "share": "share_privado_pct",
            "variacao": "crescimento_yoy_pct",
            "situacao": "tp_situacao_funcionamento",
        }[kwargs["ordem"]]
        com_valor = [r for r in rows if r.get(campo) is not None]
        sem_valor = [r for r in rows if r.get(campo) is None]
        com_valor.sort(key=lambda r: r["co_entidade"])
        com_valor.sort(key=lambda r: r[campo], reverse=kwargs["direcao"] == "desc")
        sem_valor.sort(key=lambda r: r["co_entidade"])
        return self._page(com_valor + sem_valor, kwargs["limit"], kwargs["offset"])

    def get_school_history(self, **kwargs: Any) -> list[dict[str, Any]]:
        self._record("get_school_history", kwargs)
        rows = [r for r in self.history if r["co_entidade"] == kwargs["co_entidade"]]
        if kwargs.get("ano_inicio") is not None:
            rows = [r for r in rows if r["nu_ano_censo"] >= kwargs["ano_inicio"]]
        if kwargs.get("ano_fim") is not None:
            rows = [r for r in rows if r["nu_ano_censo"] <= kwargs["ano_fim"]]
        return sorted(rows, key=lambda r: r["nu_ano_censo"])

    def get_school_indicators(self, **kwargs: Any) -> list[dict[str, Any]]:
        self._record("get_school_indicators", kwargs)
        rows = [r for r in self.indicators if r["co_entidade"] == kwargs["co_entidade"]]
        if kwargs.get("ano") is not None:
            rows = [r for r in rows if r["nu_ano_censo"] == kwargs["ano"]]
        return sorted(rows, key=lambda r: r["nu_ano_censo"])

    def get_school_etapa_razao(self, **kwargs: Any) -> list[dict[str, Any]]:
        """Espelha o SQL: `co_entidade` + ano obrigatórios, etapas ordenadas."""
        self._record("get_school_etapa_razao", kwargs)
        rows = [
            r
            for r in self.etapa_razao
            if r["co_entidade"] == kwargs["co_entidade"]
            and r["nu_ano_censo"] == kwargs["ano"]
        ]
        return sorted(rows, key=lambda r: r["etapa"])

    def get_school_evolution(self, **kwargs: Any) -> list[dict[str, Any]]:
        """Espelha o SQL: filtra por `co_entidade` (e só MG) e ordena por ano."""
        self._record("get_school_evolution", kwargs)
        rows = [
            r
            for r in self.evolution
            if r["co_entidade"] == kwargs["co_entidade"] and r.get("is_mg") is not False
        ]
        return sorted(rows, key=lambda r: r["nu_ano_censo"])

    def get_school_competidores(self, **kwargs: Any) -> list[dict[str, Any]]:
        self._record("get_school_competidores", kwargs)
        rows = [r for r in self.competidores if r["co_entidade"] == kwargs["co_entidade"]]
        return sorted(rows, key=lambda r: r["nu_ano_censo"])

    def get_school_enem(self, co_entidade: str) -> list[dict[str, Any]]:
        """Espelha `queries.school_enem`: filtro por escola + `sg_uf='MG'`, ano ASC."""
        self._record("get_school_enem", {"co_entidade": co_entidade})
        rows = [
            r
            for r in self.enem
            if r["co_entidade"] == co_entidade and r.get("sg_uf") == "MG"
        ]
        return sorted(rows, key=lambda r: r["nu_ano_censo"])

    def get_school_potencial(
        self, *, co_entidade: str, ano: int | None
    ) -> list[dict[str, Any]]:
        """Espelha `queries.school_potencial`: filtro por escola (+ ano), ano ASC."""
        self._record(
            "get_school_potencial", {"co_entidade": co_entidade, "ano": ano}
        )
        rows = [r for r in self.potencial if r["co_entidade"] == co_entidade]
        if ano is not None:
            rows = [r for r in rows if r["nu_ano_censo"] == ano]
        return sorted(rows, key=lambda r: r["nu_ano_censo"])

    def school_exists(self, co_entidade: str) -> bool:
        """Espelha `queries.school_exists_min`: só escola de MG conta.

        A consulta real checa `mart_escola` com `is_mg = TRUE`; o fake replica a
        semântica (escola de MG), não a tabela.
        """
        self._record("school_exists", {"co_entidade": co_entidade})
        return any(
            row["co_entidade"] == co_entidade and row.get("sg_uf") == "MG"
            for row in self.schools
        )

    def get_school_location(self, co_entidade: str) -> dict[str, Any] | None:
        self._record("get_school_location", {"co_entidade": co_entidade})
        for row in self.locations:
            if row["co_entidade"] == co_entidade:
                return row
        return None

    def get_municipio(self, co_municipio: str) -> dict[str, Any] | None:
        self._record("get_municipio", {"co_municipio": co_municipio})
        for row in self.municipios:
            if row["co_municipio"] == co_municipio:
                return row
        return None

    def get_contexto_municipio(self, co_municipio: str) -> dict[str, Any] | None:
        self._record("get_contexto_municipio", {"co_municipio": co_municipio})
        for row in self.contexto:
            if row["co_municipio"] == co_municipio:
                return row
        return None

    def get_razao_educacao(self, *, edicao: str | None) -> list[dict[str, Any]]:
        """Espelha `queries.razao_educacao`: filtro por edição + ordem do SQL."""
        self._record("get_razao_educacao", {"edicao": edicao})
        rows = [
            r for r in self.razao_educacao if edicao is None or r["edicao"] == edicao
        ]
        # Ordenação do SQL: `edicao DESC, classe_ordem ASC`. Sorts estáveis
        # compostos (o segundo é o critério primário).
        rows.sort(key=lambda r: r["classe_ordem"])
        rows.sort(key=lambda r: r["edicao"], reverse=True)
        return rows

    def get_market(self, **kwargs: Any) -> list[dict[str, Any]]:
        self._record("get_market", kwargs)
        rows = [
            r
            for r in self.markets
            if r["co_municipio"] == kwargs["co_municipio"]
            and r["nu_ano_censo"] == kwargs["ano"]
        ]
        if kwargs.get("etapa") is not None:
            rows = [r for r in rows if r["etapa"] == kwargs["etapa"]]
        return sorted(rows, key=lambda r: r["etapa"])

    def get_concentracao(self, **kwargs: Any) -> list[dict[str, Any]]:
        self._record("get_concentracao", kwargs)
        rows = [
            r
            for r in self.concentracao
            if r["co_municipio"] == kwargs["co_municipio"]
            and r["nu_ano_censo"] == kwargs["ano"]
        ]
        if kwargs.get("etapa") is not None:
            rows = [r for r in rows if r["etapa"] == kwargs["etapa"]]
        return rows

    def get_market_share(self, **kwargs: Any) -> list[dict[str, Any]]:
        self._record("get_market_share", kwargs)
        rows = [
            r
            for r in self.share
            if r["co_municipio"] == kwargs["co_municipio"]
            and r["nu_ano_censo"] == kwargs["ano"]
            and r["etapa"] == kwargs["etapa"]
            and r["entidade_tipo"] == kwargs["entidade_tipo"]
        ]
        return self._page(rows, kwargs["limit"], kwargs["offset"])

    def get_indice_municipios(self, **kwargs: Any) -> list[dict[str, Any]]:
        self._record("get_indice_municipios", kwargs)
        return [dict(row) for row in self.indice]

    def get_mantenedora(self, cnpj_raiz: str) -> dict[str, Any] | None:
        self._record("get_mantenedora", {"cnpj_raiz": cnpj_raiz})
        for row in self.mantenedoras:
            if row["cnpj_raiz_mantenedora"] == cnpj_raiz:
                return row
        return None

    def get_mantenedora_share(self, **kwargs: Any) -> list[dict[str, Any]]:
        """Espelha `queries.mantenedora_share`: tipo fixo, ordenação e LIMIT L+1."""
        self._record("get_mantenedora_share", kwargs)
        rows = [
            r
            for r in self.share
            if r["id_entidade"] == kwargs["cnpj_raiz"]
            and r["entidade_tipo"] == "mantenedora"
            and r["nu_ano_censo"] == kwargs["ano"]
        ]
        if kwargs.get("etapa") is not None:
            rows = [r for r in rows if r["etapa"] == kwargs["etapa"]]
        if kwargs.get("co_municipio") is not None:
            rows = [r for r in rows if r["co_municipio"] == kwargs["co_municipio"]]

        # Ordenação do SQL: nu_ano_censo DESC, etapa ASC, co_municipio ASC
        # (NULLS LAST), id_entidade ASC. Sorts estáveis compostos.
        rows.sort(key=lambda r: r["id_entidade"])
        rows.sort(key=lambda r: r["etapa"])
        rows.sort(key=lambda r: (r["co_municipio"] is None, r["co_municipio"] or ""))
        rows.sort(key=lambda r: r["nu_ano_censo"], reverse=True)
        return self._page(rows, kwargs["limit"], kwargs["offset"])

    def get_rede_serie(self, **kwargs: Any) -> list[dict[str, Any]]:
        """Espelha `queries.rede_serie`: filtros por chave presente na linha + ano asc.

        As linhas do fake são a **saída agregada** da consulta (grão anual). Uma
        linha pode trazer `cnpj_raiz_mantenedora`/`co_municipio` para o filtro;
        sem a chave, ela vale para qualquer valor.
        """
        self._record("get_rede_serie", kwargs)
        rows = list(self.rede_serie)
        if kwargs.get("cnpj_raiz") is not None:
            rows = [
                row
                for row in rows
                if row.get("cnpj_raiz_mantenedora", kwargs["cnpj_raiz"])
                == kwargs["cnpj_raiz"]
            ]
        if kwargs.get("co_municipio") is not None:
            rows = [
                row
                for row in rows
                if row.get("co_municipio", kwargs["co_municipio"])
                == kwargs["co_municipio"]
            ]
        return sorted(rows, key=lambda row: row["nu_ano_censo"])

    def get_rede_unidades(self, **kwargs: Any) -> list[dict[str, Any]]:
        """Espelha `queries.rede_unidades`: ano/recorte e ordem `qt_mat_bas` desc.

        `qt_mat_bas` NULL por último; `co_entidade ASC` no desempate. Linhas do
        fake podem trazer `nu_ano_censo`/`cnpj_raiz_mantenedora`/`co_municipio`
        para o filtro (sem a chave, a linha vale para qualquer valor).
        """
        self._record("get_rede_unidades", kwargs)
        rows = list(self.rede_unidades)
        if kwargs.get("ano") is not None:
            rows = [
                row
                for row in rows
                if row.get("nu_ano_censo", kwargs["ano"]) == kwargs["ano"]
            ]
        if kwargs.get("cnpj_raiz") is not None:
            rows = [
                row
                for row in rows
                if row.get("cnpj_raiz_mantenedora", kwargs["cnpj_raiz"])
                == kwargs["cnpj_raiz"]
            ]
        if kwargs.get("co_municipio") is not None:
            rows = [
                row
                for row in rows
                if row.get("co_municipio", kwargs["co_municipio"])
                == kwargs["co_municipio"]
            ]
        com_valor = [row for row in rows if row.get("qt_mat_bas") is not None]
        sem_valor = [row for row in rows if row.get("qt_mat_bas") is None]
        com_valor.sort(key=lambda row: row["co_entidade"])
        com_valor.sort(key=lambda row: row["qt_mat_bas"], reverse=True)
        sem_valor.sort(key=lambda row: row["co_entidade"])
        return com_valor + sem_valor

    def get_redes_indice(self, **kwargs: Any) -> list[dict[str, Any]]:
        """Espelha `queries.redes_indice`: agrega por raiz com `HAVING > 1`.

        As linhas do fake têm o grão de `mart_market_share` (rede ×
        município): `id_entidade`, `co_municipio`, `n_unidades`,
        `mat_entidade` (+ `nu_ano_censo`/`etapa`/`entidade_tipo` opcionais).
        Filtra ano, `etapa='bas'`, `entidade_tipo='mantenedora'` e o
        `co_municipio` opcional **antes** de agrupar; depois aplica
        `HAVING SUM(n_unidades) > 1` e ordena
        `(mat_rede IS NULL), mat_rede DESC, id_entidade ASC`.
        """
        self._record("get_redes_indice", kwargs)
        rows = [
            row
            for row in self.redes_indice
            if row.get("nu_ano_censo", kwargs["ano"]) == kwargs["ano"]
            and row.get("etapa", "bas") == "bas"
            and row.get("entidade_tipo", "mantenedora") == "mantenedora"
        ]
        if kwargs.get("co_municipio") is not None:
            rows = [row for row in rows if row.get("co_municipio") == kwargs["co_municipio"]]
        agregadas: dict[str, dict[str, Any]] = {}
        for row in rows:
            chave = row["id_entidade"]
            atual = agregadas.setdefault(
                chave,
                {
                    "id_entidade": chave,
                    "n_unid": 0,
                    "municipios": set(),
                    "mat_rede": None,
                    "razao_social": None,
                },
            )
            atual["n_unid"] += row.get("n_unidades") or 0
            if row.get("co_municipio") is not None:
                atual["municipios"].add(row["co_municipio"])
            if row.get("mat_entidade") is not None:
                atual["mat_rede"] = (atual["mat_rede"] or 0) + row["mat_entidade"]
            # `LEFT JOIN dim_mantenedora`: o mesmo valor em todas as linhas da
            # raiz; NULL quando a raiz não tem empresa na RFB.
            if row.get("razao_social") is not None:
                atual["razao_social"] = row["razao_social"]
        linhas = [
            {
                "id_entidade": item["id_entidade"],
                "n_unid": item["n_unid"],
                "n_mun": len(item["municipios"]),
                "mat_rede": item["mat_rede"],
                "razao_social": item["razao_social"],
            }
            for item in agregadas.values()
            if item["n_unid"] > 1
        ]
        com_valor = [row for row in linhas if row["mat_rede"] is not None]
        sem_valor = [row for row in linhas if row["mat_rede"] is None]
        com_valor.sort(key=lambda row: row["id_entidade"])
        com_valor.sort(key=lambda row: row["mat_rede"], reverse=True)
        sem_valor.sort(key=lambda row: row["id_entidade"])
        return com_valor + sem_valor

    def get_meta_publicacao(self) -> dict[str, Any] | None:
        self._record("get_meta_publicacao", {})
        return self.meta_publicacao

    def get_table_columns(self) -> dict[str, dict[str, str]]:
        self._record("get_table_columns", {})
        return self.schema


@pytest.fixture
def repository() -> FakeRepository:
    return FakeRepository()


@pytest.fixture
def settings() -> Settings:
    return Settings(
        bq_project="panorama-escola-staging",
        bq_dataset="panorama_serving",
        bq_location="us-central1",
        max_bytes_billed=256 * 1024 * 1024,
        validate_schema_on_startup=True,
        contract_version="mvp-5",
    )


@pytest.fixture
def client(repository: FakeRepository, settings: Settings) -> Iterator[TestClient]:
    app = create_app(settings=settings, repository=repository)
    with TestClient(app) as test_client:
        yield test_client
