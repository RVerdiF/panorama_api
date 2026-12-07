"""`GET /v1/referencias/razao-educacao` (card `t_38ccca44`).

A rota publica `dim_razao_educacao` como tabela de referência **nacional**:
14 linhas no grão `(edicao, classe_ordem)`, lista plana, sem paginação.
"""

from __future__ import annotations

from typing import get_args

import pytest

from panorama_api.repositories.expected_schema import EXPECTED_COLUMNS
from panorama_api.schemas.razao import RazaoEducacaoItem
from tests.unit.conftest import razao_row

URL = "/v1/referencias/razao-educacao"

#: As 7 classes de renda de cada edição publicada (ordem do serving).
CLASSES = (1, 2, 3, 4, 5, 6, 7)


def _linhas(edicao: str, *, data_precos: str | None, calibracao: bool) -> list[dict]:
    return [
        razao_row(
            edicao=edicao,
            fl_edicao_calibracao=calibracao,
            classe_ordem=ordem,
            classe_rotulo=f"Classe {ordem}",
            data_referencia_precos=data_precos,
        )
        for ordem in CLASSES
    ]


@pytest.fixture
def tabela_completa() -> list[dict]:
    """As 14 linhas publicadas: 2 edições × 7 classes."""
    return _linhas("2024-2025", data_precos=None, calibracao=True) + _linhas(
        "2017-2018", data_precos="2018-01-15", calibracao=False
    )


def test_devolve_as_14_linhas_ordenadas_por_edicao_desc_e_classe_asc(
    client, repository, tabela_completa
):
    # Inserção fora de ordem: a ordenação é da consulta, não do fake.
    repository.razao_educacao = list(reversed(tabela_completa))

    response = client.get(URL)

    assert response.status_code == 200
    body = response.json()
    assert len(body["data"]) == 14
    # Lista plana: sem `page` (não é endpoint paginado).
    assert "page" not in body
    assert [(item["edicao"], item["classe_ordem"]) for item in body["data"]] == [
        (edicao, ordem)
        for edicao in ("2024-2025", "2017-2018")
        for ordem in CLASSES
    ]


def test_cada_item_tem_as_31_colunas_do_serving(client, repository, tabela_completa):
    repository.razao_educacao = tabela_completa

    body = client.get(URL).json()

    esperadas = set(EXPECTED_COLUMNS["dim_razao_educacao"])
    for item in body["data"]:
        assert set(item) == esperadas
        assert len(item) == 31


def test_meta_declara_universo_nacional_e_fonte_ibge_pof(
    client, repository, tabela_completa
):
    repository.razao_educacao = tabela_completa

    meta = client.get(URL).json()["meta"]

    assert meta["universo"] == "pof_brasil"  # Brasil, não municipal
    assert meta["ano_referencia"] is None  # a edição cobre dois anos
    assert meta["etapa"] is None
    assert meta["cobertura"] is None
    assert meta["fonte"] == {
        "orgao": "IBGE",
        "base": "POF",
        "tabela": "dim_razao_educacao",
    }
    assert set(meta["definicoes"]) == {
        "razao_educacao_renda",
        "conceito_renda",
        "faixa_censo_id",
        "fl_edicao_calibracao",
        "proveniencia",
    }


def test_edicao_2024_2025_sem_data_de_precos_emite_aviso(client, repository):
    repository.razao_educacao = _linhas(
        "2024-2025", data_precos=None, calibracao=True
    )

    body = client.get(URL, params={"edicao": "2024-2025"}).json()

    assert len(body["data"]) == 7
    assert all(item["data_referencia_precos"] is None for item in body["data"])
    assert "PRECOS_SEM_DATA_REFERENCIA" in body["meta"]["avisos"]


def test_edicao_2017_2018_com_data_de_precos_nao_emite_aviso(client, repository):
    repository.razao_educacao = _linhas(
        "2017-2018", data_precos="2018-01-15", calibracao=False
    )

    body = client.get(URL, params={"edicao": "2017-2018"}).json()

    assert len(body["data"]) == 7
    assert all(
        item["data_referencia_precos"] == "2018-01-15" for item in body["data"]
    )
    assert "PRECOS_SEM_DATA_REFERENCIA" not in body["meta"]["avisos"]
    assert body["meta"]["avisos"] == []


def test_edicao_nao_publicada_e_200_com_data_vazia(client, repository):
    repository.razao_educacao = _linhas(
        "2024-2025", data_precos=None, calibracao=True
    )

    response = client.get(URL, params={"edicao": "1999-2000"})

    assert response.status_code == 200
    body = response.json()
    assert body["data"] == []  # ausência legítima, não erro
    assert body["meta"]["avisos"] == []  # nada servido, nada a avisar
    assert body["meta"]["universo"] == "pof_brasil"


def test_edicao_fora_do_formato_e_400(client, repository):
    response = client.get(URL, params={"edicao": "abc"})

    assert response.status_code == 400
    body = response.json()
    assert body["code"] == "PARAMETRO_INVALIDO"
    assert body["errors"][0]["loc"] == ["query", "edicao"]
    # Validação acontece antes da consulta de dados (o startup já validou o
    # schema; a tabela de referência nunca é lida com parâmetro inválido).
    assert "get_razao_educacao" not in repository.methods_called()


def test_ano_nao_existe_como_parametro(client, repository, tabela_completa):
    repository.razao_educacao = tabela_completa

    response = client.get(URL, params={"ano": 2024})

    assert response.status_code == 400
    body = response.json()
    assert body["code"] == "PARAMETRO_INVALIDO"
    assert body["errors"][0]["loc"] == ["query", "ano"]


def test_razao_ausente_continua_null_nunca_zero(client, repository):
    repository.razao_educacao = [
        razao_row(classe_ordem=1, razao_educacao_renda=None),
        razao_row(classe_ordem=2, razao_educacao_renda=0.0),
    ]

    data = client.get(URL).json()["data"]

    assert data[0]["razao_educacao_renda"] is None
    # 0.0 do serving é um valor publicado e não é tocado pelo mapper.
    assert data[1]["razao_educacao_renda"] == 0.0
    # Os demais campos da linha ausente não viram zero.
    assert data[0]["qt_familias_expandida"] == 18234911


def test_proveniencia_sai_plana_sem_coalesce(client, repository):
    repository.razao_educacao = [razao_row(sha256_renda_membro=None)]

    item = client.get(URL).json()["data"][0]

    # Coluna ausente fica `null` no lugar de virar "" ou objeto agregado.
    assert item["sha256_renda_membro"] is None
    assert item["fonte_renda_url"].startswith("https://ftp.ibge.gov.br")
    assert item["sha256_despesa_zip"] is not None


def test_data_referencia_precos_e_string_iso_e_nao_date(client, repository):
    repository.razao_educacao = _linhas(
        "2017-2018", data_precos="2018-01-15", calibracao=False
    )

    valor = client.get(URL).json()["data"][0]["data_referencia_precos"]

    assert isinstance(valor, str)  # STRING no serving, sem conversão para date
    assert valor == "2018-01-15"


def test_schema_expoe_as_31_colunas_com_grao_obrigatorio():
    campos = RazaoEducacaoItem.model_fields

    assert set(campos) == set(EXPECTED_COLUMNS["dim_razao_educacao"])
    assert len(campos) == 31
    # Só o grão é obrigatório; o resto é anulável (`| None`, sem default
    # numérico) — o mapper sempre passa a coluna, com `null` quando ausente.
    assert campos["edicao"].is_required()
    assert campos["classe_ordem"].is_required()
    for nome in set(campos) - {"edicao", "classe_ordem"}:
        assert type(None) in get_args(campos[nome].annotation), nome


def test_consulta_uma_vez_e_repassa_a_edicao(client, repository, tabela_completa):
    repository.razao_educacao = tabela_completa

    client.get(URL, params={"edicao": "2017-2018"})

    chamadas = repository.chamadas_de_dados()
    assert chamadas == [("get_razao_educacao", {"edicao": "2017-2018"})]
