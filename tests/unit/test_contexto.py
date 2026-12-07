"""`GET /v1/municipios/{co_municipio}/contexto` (card `t_d070bbf0`)."""

from __future__ import annotations

from panorama_api.repositories.expected_schema import EXPECTED_COLUMNS
from panorama_api.schemas.contexto import ContextoMunicipio
from tests.unit.conftest import contexto_row

URL = "/v1/municipios/3106200/contexto"


def test_contexto_devolve_uma_linha_com_as_29_colunas(client, repository):
    repository.contexto = [contexto_row()]

    response = client.get(URL)

    assert response.status_code == 200
    body = response.json()
    # Uma linha (grão município × ano de referência) e envelope sem `page`.
    assert isinstance(body["data"], dict)
    assert set(body["data"]) == set(EXPECTED_COLUMNS["mart_contexto_municipio"])
    assert len(body["data"]) == 29
    assert "page" not in body

    assert body["data"]["co_municipio"] == "3106200"
    assert body["data"]["pop_total"] == 2315560
    assert body["data"]["pop_5_14"] == 370000
    assert body["data"]["renda_responsavel_media"] == 3500.0

    meta = body["meta"]
    assert meta["universo"] == "municipios_mg"
    assert meta["ano_referencia"] == 2022
    assert meta["etapa"] is None  # resposta não é recorte de etapa
    assert meta["cobertura"] is None  # uma linha: não há agregado a cobrir
    assert meta["fonte"] == {
        "orgao": "IBGE",
        "base": "Censo Demográfico 2022",
        "tabela": "mart_contexto_municipio",
    }
    assert set(meta["definicoes"]) == {
        "pop_5_14",
        "pop_15_19",
        "renda_responsavel_media",
        "renda_responsavel_mediana",
        "pop_estimada",
    }


def test_ano_como_query_string_e_400_fora_da_allowlist(client, repository):
    repository.contexto = [contexto_row()]

    response = client.get(URL, params={"ano": 2022})

    assert response.status_code == 400
    body = response.json()
    assert body["code"] == "PARAMETRO_INVALIDO"
    assert body["errors"][0]["loc"] == ["query", "ano"]


def test_co_municipio_invalido_no_path_e_422(client):
    # O repositório padroniza formato inválido em 422 (validação do parâmetro) e
    # reserva o 400 a query string fora da allowlist — docs/api-v1.md, regras 1 e 6.
    response = client.get("/v1/municipios/123/contexto")

    assert response.status_code == 422
    body = response.json()
    assert body["code"] == "PARAMETRO_INVALIDO"
    assert body["errors"][0]["loc"] == ["path", "co_municipio"]


def test_municipio_sem_linha_na_mart_e_404(client, repository):
    # Fixture vazia por default: `mart_contexto_municipio` sem linha para o código.
    response = client.get(URL)

    assert response.status_code == 404
    body = response.json()
    assert body["code"] == "NAO_ENCONTRADO"
    assert "mart_contexto_municipio" in body["detail"]


def test_null_do_mart_continua_null_nunca_zero(client, repository):
    repository.contexto = [
        contexto_row(
            pop_5_9=None,
            pop_5_14=None,
            pop_10_14=None,
            renda_responsavel_media=None,
            renda_responsavel_mediana=None,
        )
    ]

    data = client.get(URL).json()["data"]

    assert data["pop_5_9"] is None
    assert data["pop_10_14"] is None
    assert data["pop_5_14"] is None
    assert data["renda_responsavel_media"] is None
    assert data["renda_responsavel_mediana"] is None
    # Campo com dado não é afetado pelo NULL dos vizinhos.
    assert data["pop_total"] == 2315560


def test_schema_nao_publica_campos_derivados():
    campos = set(ContextoMunicipio.model_fields)

    for derivado in ("renda_per_capita", "pop_0_5", "pop_6_10", "pop_11_14"):
        assert derivado not in campos
