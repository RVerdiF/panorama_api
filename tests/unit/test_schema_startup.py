"""Validação de schema no startup (falha fechada — B1)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from panorama_api.config import Settings
from panorama_api.core.startup import SchemaValidationError, validate_schema
from panorama_api.main import create_app
from panorama_api.repositories.expected_schema import EXPECTED_COLUMNS
from tests.unit.conftest import FakeRepository, full_schema


def _schema_sem(table: str, column: str) -> dict[str, dict[str, str]]:
    schema = full_schema()
    del schema[table][column]
    return schema


def test_schema_completo_sobe(settings, repository):
    validate_schema(repository)  # não levanta


def test_coluna_ausente_derruba_o_startup(settings):
    schema = _schema_sem("dim_escola", "no_entidade")
    app = create_app(settings=settings, repository=FakeRepository(schema=schema))

    with pytest.raises(SchemaValidationError) as excinfo:
        with TestClient(app):
            pass

    assert "dim_escola.no_entidade: coluna ausente" in str(excinfo.value)


def test_coluna_de_busca_ausente_derruba_o_startup(settings):
    """Fail-closed do `no_escola_busca` (D6): sem a coluna, a busca quebraria."""
    assert EXPECTED_COLUMNS["dim_escola"]["no_escola_busca"] == "STRING"

    schema = _schema_sem("dim_escola", "no_escola_busca")
    app = create_app(settings=settings, repository=FakeRepository(schema=schema))

    with pytest.raises(SchemaValidationError) as excinfo:
        with TestClient(app):
            pass

    assert "dim_escola.no_escola_busca: coluna ausente" in str(excinfo.value)


def test_tipo_divergente_derruba_o_startup(settings):
    schema = full_schema()
    schema["mart_mercado"]["etapa"] = "INTEGER"
    app = create_app(settings=settings, repository=FakeRepository(schema=schema))

    with pytest.raises(SchemaValidationError) as excinfo:
        with TestClient(app):
            pass

    mensagem = str(excinfo.value)
    assert "mart_mercado.etapa" in mensagem
    assert "INTEGER" in mensagem
    assert "STRING" in mensagem


def test_tabela_ausente_derruba_o_startup(settings):
    schema = full_schema()
    del schema["mart_market_share"]
    app = create_app(settings=settings, repository=FakeRepository(schema=schema))

    with pytest.raises(SchemaValidationError) as excinfo:
        with TestClient(app):
            pass

    assert "mart_market_share" in str(excinfo.value)


# -- view de publicação (`meta_publicacao`, card t_a47b53c7) -------------------


def test_startup_cobre_a_view_de_publicacao(settings):
    """A view nova entra na validação: sem ela, o `/v1/meta` não pode subir."""
    schema = full_schema()
    assert "meta_publicacao" in schema
    del schema["meta_publicacao"]
    app = create_app(settings=settings, repository=FakeRepository(schema=schema))

    with pytest.raises(SchemaValidationError) as excinfo:
        with TestClient(app):
            pass

    assert "meta_publicacao" in str(excinfo.value)


def test_startup_aceita_anos_disponiveis_como_array_de_int64():
    """`INFORMATION_SCHEMA` reporta `ARRAY<INT64>`; o contrato espera isso."""
    from panorama_api.repositories.bigquery_repo import normalize_type
    from panorama_api.repositories.expected_schema import ARRAY_INT64

    assert normalize_type("ARRAY<INT64>") == ARRAY_INT64
    # O schema completo (com a view real) sobe sem erro.
    validate_schema(FakeRepository())


def test_startup_recusa_array_de_outro_tipo(settings):
    """A aceitação do array é específica: `ARRAY<STRING>` continua divergente."""
    schema = full_schema()
    schema["meta_publicacao"]["anos_disponiveis"] = "ARRAY<STRING>"
    app = create_app(settings=settings, repository=FakeRepository(schema=schema))

    with pytest.raises(SchemaValidationError) as excinfo:
        with TestClient(app):
            pass

    mensagem = str(excinfo.value)
    assert "meta_publicacao.anos_disponiveis" in mensagem
    assert "ARRAY<STRING>" in mensagem


def test_startup_recusa_published_at_como_string(settings):
    schema = full_schema()
    schema["meta_publicacao"]["published_at"] = "STRING"
    app = create_app(settings=settings, repository=FakeRepository(schema=schema))

    with pytest.raises(SchemaValidationError) as excinfo:
        with TestClient(app):
            pass

    assert "meta_publicacao.published_at" in str(excinfo.value)


def test_validacao_pode_ser_desligada_por_env():
    settings = Settings(validate_schema_on_startup=False)
    schema = _schema_sem("dim_escola", "no_entidade")
    app = create_app(settings=settings, repository=FakeRepository(schema=schema))

    with TestClient(app) as client:
        assert client.get("/health").status_code == 200


def test_informacao_schema_usa_tipo_normalizado():
    from panorama_api.repositories.bigquery_repo import normalize_type

    assert normalize_type("INT64") == "INTEGER"
    assert normalize_type("FLOAT64") == "FLOAT"
    assert normalize_type("BOOL") == "BOOLEAN"
    assert normalize_type("STRING") == "STRING"


def test_geolocalizacao_com_as_13_colunas_sobe(settings, repository):
    """D6: a dimensão geo é exigida com as 13 colunas e o tipo `GEOGRAPHY`."""
    colunas = full_schema()["dim_escola_geolocalizacao"]

    assert len(colunas) == 13
    assert colunas["geom"] == "GEOGRAPHY"
    validate_schema(repository)  # não levanta


def test_geom_com_tipo_errado_derruba_o_startup(settings):
    schema = full_schema()
    schema["dim_escola_geolocalizacao"]["geom"] = "STRING"
    app = create_app(settings=settings, repository=FakeRepository(schema=schema))

    with pytest.raises(SchemaValidationError) as excinfo:
        with TestClient(app):
            pass

    mensagem = str(excinfo.value)
    assert "dim_escola_geolocalizacao.geom" in mensagem
    assert "GEOGRAPHY" in mensagem


def test_geolocalizacao_ausente_derruba_o_startup(settings):
    schema = full_schema()
    del schema["dim_escola_geolocalizacao"]
    app = create_app(settings=settings, repository=FakeRepository(schema=schema))

    with pytest.raises(SchemaValidationError) as excinfo:
        with TestClient(app):
            pass

    assert "dim_escola_geolocalizacao" in str(excinfo.value)
