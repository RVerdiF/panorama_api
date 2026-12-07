"""Base do contrato `serving-marts/mvp-5` (card `t_cf196819`).

Cobre o que o card fixa: schema esperado das duas tabelas novas (contagem e
tipos sensíveis), `build_meta` com órgão/base parametrizados e a garantia de
que a versão **declarada** acompanha o contrato publicado (`t_51b49fa2`).
"""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from panorama_api.config import Settings
from panorama_api.contract import (
    CONTRACT_VERSION_DEFAULT,
    FONTE_BASE,
    FONTE_BASE_CENSO_DEMOGRAFICO_2022,
    FONTE_BASE_POF,
    FONTE_ORGAO,
    FONTE_ORGAO_IBGE,
    UNIVERSO_MUNICIPIOS_MG,
    UNIVERSO_POF_BRASIL,
)
from panorama_api.core.startup import SchemaValidationError
from panorama_api.main import create_app
from panorama_api.repositories.expected_schema import EXPECTED_COLUMNS
from panorama_api.schemas.common import build_meta
from tests.unit.conftest import FakeRepository, full_schema

REPO_ROOT = Path(__file__).resolve().parents[2]
SERVICE_YAML = REPO_ROOT / "infra" / "cloud-run" / "service.yaml"


def test_versao_declarada_acompanha_o_contrato_publicado():
    """Com o primeiro consumidor do mvp-5 na main, código e deploy anunciam a versão."""
    assert CONTRACT_VERSION_DEFAULT == "mvp-5"
    assert "value: mvp-5" in SERVICE_YAML.read_text(encoding="utf-8")


def test_default_de_settings_acompanha_a_versao_declarada(monkeypatch):
    """Sem `API_CONTRACT_VERSION` no ambiente, `Settings` usa a constante.

    Critério de aceite 1 do card `t_51b49fa2`: o default de
    `Settings.contract_version` não pode divergir de `CONTRACT_VERSION_DEFAULT`.
    Um literal solto em `config.py` passaria despercebido e o `/health`
    anunciaria uma versão que o código não declara.
    """
    monkeypatch.delenv("API_CONTRACT_VERSION", raising=False)
    settings = Settings(_env_file=None)

    assert settings.contract_version == CONTRACT_VERSION_DEFAULT == "mvp-5"


def test_constantes_de_fonte_e_universo_do_mvp5():
    assert FONTE_ORGAO_IBGE == "IBGE"
    assert FONTE_BASE_CENSO_DEMOGRAFICO_2022 == "Censo Demográfico 2022"
    assert FONTE_BASE_POF == "POF"
    assert UNIVERSO_MUNICIPIOS_MG == "municipios_mg"
    assert UNIVERSO_POF_BRASIL == "pof_brasil"


def test_mart_contexto_municipio_tem_as_29_colunas():
    colunas = EXPECTED_COLUMNS["mart_contexto_municipio"]

    assert len(colunas) == 29


def test_dim_razao_educacao_tem_as_31_colunas():
    colunas = EXPECTED_COLUMNS["dim_razao_educacao"]

    assert len(colunas) == 31


def test_tipos_sensiveis_do_schema_esperado():
    """Tipos conferidos no `INFORMATION_SCHEMA` do serving, não inferidos."""
    contexto = EXPECTED_COLUMNS["mart_contexto_municipio"]
    razao = EXPECTED_COLUMNS["dim_razao_educacao"]

    assert contexto["pop_5_14"] == "INTEGER"
    assert contexto["renda_responsavel_media"] == "FLOAT"
    assert razao["data_referencia_precos"] == "STRING"  # não é DATE
    assert razao["fl_edicao_calibracao"] == "BOOLEAN"
    assert razao["razao_educacao_renda"] == "FLOAT"
    assert razao["qt_ucs_amostra"] == "INTEGER"


def test_build_meta_mantem_inep_por_default():
    meta = build_meta(
        contract_version=CONTRACT_VERSION_DEFAULT,
        ano_referencia=2024,
        etapa="bas",
        universo="escolas_mg",
        tabela="mart_escola",
    )

    assert meta.fonte.orgao == FONTE_ORGAO == "INEP"
    assert meta.fonte.base == FONTE_BASE == "Censo Escolar"


def test_build_meta_aceita_orgao_e_base_do_ibge():
    meta = build_meta(
        contract_version=CONTRACT_VERSION_DEFAULT,
        ano_referencia=2022,
        etapa=None,
        universo=UNIVERSO_MUNICIPIOS_MG,
        tabela="mart_contexto_municipio",
        orgao=FONTE_ORGAO_IBGE,
        base=FONTE_BASE_CENSO_DEMOGRAFICO_2022,
    )

    assert meta.fonte.orgao == "IBGE"
    assert meta.fonte.base == "Censo Demográfico 2022"


def test_startup_exige_as_tabelas_do_mvp5(settings):
    """Fail-closed (B1): tabela nova ausente no publish derruba o startup."""
    for tabela in ("mart_contexto_municipio", "dim_razao_educacao"):
        schema = full_schema()
        del schema[tabela]
        app = create_app(settings=settings, repository=FakeRepository(schema=schema))

        with pytest.raises(SchemaValidationError) as excinfo:
            with TestClient(app):
                pass

        assert tabela in str(excinfo.value)
