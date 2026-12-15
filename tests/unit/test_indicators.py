"""`GET /v1/schools/{co_entidade}/indicators`."""

from __future__ import annotations

import pytest

from panorama_api.contract import NOTAS_EFICIENCIA
from panorama_api.repositories.expected_schema import EXPECTED_COLUMNS
from panorama_api.schemas.indicators import IndicatorItem
from tests.unit.conftest import competidor_row, indicator_row, school_row

ETAPAS_EFICIENCIA = ("creche", "pre", "fund_ai", "fund_af", "med")
VALORES_EFICIENCIA = ("razao_alunos_docente",) + tuple(
    f"{metrica}_{etapa}"
    for etapa in ETAPAS_EFICIENCIA
    for metrica in (
        "atu_media_alunos_turma",
        "had_media_horas_aula",
        "dsu_pct_docentes_superior",
    )
)
FLAGS_EFICIENCIA = (
    "possui_atu",
    "possui_had",
    "possui_dsu",
    "is_razao_alunos_docente_missing",
    "is_razao_alunos_docente_nao_aplicavel",
    "is_razao_alunos_docente_inconsistente",
    "is_razao_alunos_docente_abaixo_porte",
) + tuple(
    f"is_{metrica}_{etapa}_missing"
    for etapa in ETAPAS_EFICIENCIA
    for metrica in (
        "atu_media_alunos_turma",
        "had_media_horas_aula",
        "dsu_pct_docentes_superior",
    )
)


@pytest.mark.parametrize("coluna", VALORES_EFICIENCIA)
def test_valores_de_eficiencia_estao_no_schema_e_no_item(coluna):
    assert EXPECTED_COLUMNS["mart_escola_indicadores"][coluna] == "FLOAT"
    assert coluna in IndicatorItem.model_fields


@pytest.mark.parametrize("coluna", FLAGS_EFICIENCIA)
def test_flags_de_eficiencia_estao_no_schema_e_no_item(coluna):
    assert EXPECTED_COLUMNS["mart_escola_indicadores"][coluna] == "BOOLEAN"
    assert coluna in IndicatorItem.model_fields


def test_item_cobre_exatamente_as_colunas_do_mart_de_indicadores():
    assert set(IndicatorItem.model_fields) - {"competicao"} == set(
        EXPECTED_COLUMNS["mart_escola_indicadores"]
    )


def test_razao_null_com_flag_inconsistente_vira_null_e_true(client, repository):
    repository.indicators = [
        indicator_row(
            razao_alunos_docente=None,
            is_razao_alunos_docente_inconsistente=True,
        )
    ]
    repository.competidores = [competidor_row()]

    item = client.get("/v1/schools/31000001/indicators").json()["data"]["items"][0]

    assert item["razao_alunos_docente"] is None
    assert item["is_razao_alunos_docente_inconsistente"] is True


def test_atu_null_com_flag_missing_null_preserva_null_nunca_false(client, repository):
    repository.indicators = [
        indicator_row(
            atu_media_alunos_turma_creche=None,
            is_atu_media_alunos_turma_creche_missing=None,
        )
    ]
    repository.competidores = [competidor_row()]

    item = client.get("/v1/schools/31000001/indicators").json()["data"]["items"][0]

    assert item["atu_media_alunos_turma_creche"] is None
    assert item["is_atu_media_alunos_turma_creche_missing"] is None


def test_razao_com_valor_preserva_float_e_flags_d3_false(client, repository):
    repository.indicators = [
        indicator_row(
            razao_alunos_docente=8.75,
            is_razao_alunos_docente_missing=False,
            is_razao_alunos_docente_nao_aplicavel=False,
            is_razao_alunos_docente_inconsistente=False,
            is_razao_alunos_docente_abaixo_porte=False,
        )
    ]
    repository.competidores = [competidor_row()]

    item = client.get("/v1/schools/31000001/indicators").json()["data"]["items"][0]

    assert item["razao_alunos_docente"] == 8.75
    assert item["is_razao_alunos_docente_missing"] is False
    assert item["is_razao_alunos_docente_nao_aplicavel"] is False
    assert item["is_razao_alunos_docente_inconsistente"] is False
    assert item["is_razao_alunos_docente_abaixo_porte"] is False


def test_meta_definicoes_traz_notas_de_eficiencia_em_toda_resposta(client, repository):
    repository.indicators = [indicator_row(nu_ano_censo=2025)]
    repository.competidores = [competidor_row(nu_ano_censo=2025)]

    for params in ({}, {"ano": 2025}):
        response = client.get("/v1/schools/31000001/indicators", params=params)

        assert response.status_code == 200
        definicoes = response.json()["meta"]["definicoes"]
        for chave, texto in NOTAS_EFICIENCIA.items():
            assert definicoes[chave] == texto
        assert "retencao_liquida_proxy_pct" in definicoes


def test_indicadores_com_competicao(client, repository):
    repository.indicators = [indicator_row()]
    repository.competidores = [competidor_row()]

    response = client.get("/v1/schools/31000001/indicators")

    assert response.status_code == 200
    body = response.json()
    item = body["data"]["items"][0]
    assert item["retencao_liquida_proxy_pct"] == 98.5
    assert item["competicao"]["rank_mat_bas_municipio"] == 3
    assert item["competicao"]["lider_no_entidade"] == "ESCOLA LIDER"
    assert body["meta"]["universo"] == "privadas_ativas_mg"
    assert body["meta"]["fonte"]["tabela"] == "mart_escola_indicadores"
    assert body["meta"]["etapa"] == "bas"
    assert "retencao_liquida_proxy_pct" in body["meta"]["definicoes"]
    assert "evasão" in body["meta"]["definicoes"]["retencao_liquida_proxy_pct"]


def test_competicao_ausente_vira_null(client, repository):
    repository.indicators = [indicator_row()]

    item = client.get("/v1/schools/31000001/indicators").json()["data"]["items"][0]

    assert item["competicao"] is None


def test_avisos_de_porte_e_metodologia(client, repository):
    repository.indicators = [
        indicator_row(is_abaixo_porte=True, n_etapas_metodologia_incomparavel=1)
    ]
    repository.competidores = [competidor_row()]

    avisos = client.get("/v1/schools/31000001/indicators").json()["meta"]["avisos"]

    assert "IS_ABAIXO_PORTE" in avisos
    assert "METODOLOGIA_INCOMPARAVEL_2025" in avisos


def test_null_preservado_nos_indicadores(client, repository):
    repository.indicators = [
        indicator_row(
            share_total_pct=None,
            crescimento_yoy_pct=None,
            is_qt_mat_bas_missing=True,
            qt_mat_bas=None,
        )
    ]
    repository.competidores = [competidor_row()]

    item = client.get("/v1/schools/31000001/indicators").json()["data"]["items"][0]

    assert item["share_total_pct"] is None
    assert item["crescimento_yoy_pct"] is None
    assert item["qt_mat_bas"] is None
    assert item["is_qt_mat_bas_missing"] is True


def test_escola_fora_do_universo_e_404(client, repository):
    repository.schools = [school_row(tp_dependencia="3")]  # pública, sem indicadores

    response = client.get("/v1/schools/31000001/indicators")

    assert response.status_code == 404
    body = response.json()
    assert body["code"] == "NAO_ENCONTRADO"
    assert "universo" in body["detail"]


def test_escola_inexistente_e_404(client, repository):
    response = client.get("/v1/schools/99999999/indicators")

    assert response.status_code == 404
    assert response.json()["code"] == "NAO_ENCONTRADO"


def test_ano_sem_dado_mas_escola_tem_serie_e_404_ano_fora_do_contrato(
    client, repository
):
    repository.schools = [school_row()]
    repository.indicators = [indicator_row(nu_ano_censo=2025)]

    response = client.get("/v1/schools/31000001/indicators", params={"ano": 2020})

    assert response.status_code == 404
    body = response.json()
    assert body["code"] == "ANO_FORA_DO_CONTRATO"
    assert "2025" in body["detail"]


def test_ano_especifico_filtra(client, repository):
    repository.indicators = [
        indicator_row(nu_ano_censo=2024),
        indicator_row(nu_ano_censo=2025),
    ]
    repository.competidores = [competidor_row(nu_ano_censo=2025)]

    body = client.get(
        "/v1/schools/31000001/indicators", params={"ano": 2025}
    ).json()

    assert [item["nu_ano_censo"] for item in body["data"]["items"]] == [2025]


def test_ano_fora_da_faixa_e_422(client):
    response = client.get("/v1/schools/31000001/indicators", params={"ano": 1999})

    assert response.status_code == 422
    assert response.json()["errors"][0]["loc"] == ["query", "ano"]
