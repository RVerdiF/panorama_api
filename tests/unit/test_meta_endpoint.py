"""`GET /v1/meta` — o que está publicado (card `t_a47b53c7`, decisão D4).

Envelope `{data, meta}`, **sem** `page`; `data` traz exatamente as 5 colunas de
`meta_publicacao` + `snapshot_idade_segundos`. Sem snapshot algum é `503
FONTE_INDISPONIVEL` (problem+json); com snapshot velho é `200` e a idade vai no
corpo. A resposta é `no-store` (o cache HTTP de 1 dia do `/v1` mentiria).
"""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from panorama_api.config import Settings
from panorama_api.main import create_app
from panorama_api.services.meta import MetaRuntime
from tests.unit.conftest import FakeRepository, meta_publicacao_row

COLUNAS_META = {
    "active_run_id",
    "generation",
    "published_at",
    "anos_disponiveis",
    "ano_mais_recente",
}


class Relogio:
    def __init__(self, agora: float = 1_000.0) -> None:
        self.agora = agora

    def __call__(self) -> float:
        return self.agora

    def avanca(self, segundos: float) -> None:
        self.agora += segundos


def _settings(**overrides: Any) -> Settings:
    base: dict[str, Any] = {
        "bq_project": "panorama-escola-staging",
        "bq_dataset": "panorama_serving",
        "bq_location": "us-central1",
    }
    base.update(overrides)
    return Settings(**base)


def _cliente(repository: FakeRepository, **overrides: Any) -> TestClient:
    return TestClient(create_app(settings=_settings(**overrides), repository=repository))


def test_meta_200_com_as_cinco_colunas_e_a_idade_do_snapshot():
    repo = FakeRepository(meta_publicacao=meta_publicacao_row())

    with _cliente(repo) as cliente:
        resposta = cliente.get("/v1/meta")

    assert resposta.status_code == 200
    body = resposta.json()

    assert set(body) == {"data", "meta"}
    assert "page" not in body
    assert set(body["data"]) == COLUNAS_META | {"snapshot_idade_segundos"}
    assert body["data"]["active_run_id"] == "20261124T135047757810Z-f25f186dd6f5"
    assert body["data"]["generation"] == 9
    assert body["data"]["anos_disponiveis"] == [2020, 2021, 2022, 2023, 2024, 2025]
    assert body["data"]["ano_mais_recente"] == 2025
    assert body["data"]["published_at"].startswith("2026-11-24T13:50:47")
    assert body["data"]["snapshot_idade_segundos"] == 0


def test_meta_declara_contrato_mvp_5_e_origem_publicacao():
    repo = FakeRepository(meta_publicacao=meta_publicacao_row())

    with _cliente(repo) as cliente:
        meta = cliente.get("/v1/meta").json()["meta"]

    assert meta["contract"] == "serving-marts"
    assert meta["contract_version"] == "mvp-5"
    assert meta["universo"] == "publicacao"
    assert meta["ano_referencia"] == 2025
    assert meta["etapa"] is None
    assert meta["fonte"]["tabela"] == "meta_publicacao"
    assert meta["avisos"] == []


def test_meta_sem_snapshot_e_503_problem_json():
    repo = FakeRepository(meta_publicacao=None)

    with _cliente(repo) as cliente:
        resposta = cliente.get("/v1/meta")

    assert resposta.status_code == 503
    assert resposta.headers["content-type"].startswith("application/problem+json")
    body = resposta.json()
    assert body["code"] == "FONTE_INDISPONIVEL"
    assert body["instance"] == "/v1/meta"


def test_meta_com_bigquery_fora_e_sem_snapshot_e_503():
    repo = FakeRepository()
    repo.errors["get_meta_publicacao"] = RuntimeError("BQ fora")

    with _cliente(repo) as cliente:
        resposta = cliente.get("/v1/meta")

    assert resposta.status_code == 503
    assert resposta.json()["code"] == "FONTE_INDISPONIVEL"


def test_meta_com_bigquery_fora_e_snapshot_velho_responde_200_com_idade():
    """Snapshot velho continua servindo; a idade é o sinal de degradação."""
    repo = FakeRepository(meta_publicacao=meta_publicacao_row())
    settings = _settings()
    app = create_app(settings=settings, repository=repo)
    relogio = Relogio()
    app.state.meta = MetaRuntime(repo, settings, clock=relogio)

    with TestClient(app) as cliente:
        assert cliente.get("/v1/meta").status_code == 200
        repo.errors["get_meta_publicacao"] = RuntimeError("BQ fora")
        relogio.avanca(1_200)
        resposta = cliente.get("/v1/meta")

    assert resposta.status_code == 200
    body = resposta.json()
    assert body["data"]["generation"] == 9
    assert body["data"]["snapshot_idade_segundos"] >= 1_200


def test_meta_veta_o_cache_http():
    """`no-store`: o corpo depende do run publicado, não da `DATA_VERSION`."""
    repo = FakeRepository(meta_publicacao=meta_publicacao_row())

    with _cliente(repo) as cliente:
        primeira = cliente.get("/v1/meta")
        segunda = cliente.get("/v1/meta")

    assert primeira.headers["cache-control"] == "no-store"
    assert "etag" not in primeira.headers
    # Sem LRU: cada requisição executa o handler (que só lê o snapshot em
    # memória — nenhuma consulta nova ao BQ).
    assert segunda.status_code == 200
    assert repo.methods_called().count("get_meta_publicacao") == 1


@pytest.mark.parametrize("query", ["?foo=1", "?page=2"])
def test_meta_recusa_parametro_fora_da_allowlist(query):
    repo = FakeRepository(meta_publicacao=meta_publicacao_row())

    with _cliente(repo) as cliente:
        resposta = cliente.get(f"/v1/meta{query}")

    assert resposta.status_code == 400
    assert resposta.json()["code"] == "PARAMETRO_INVALIDO"
    # Só a validação de schema do startup tocou o repositório: parâmetro
    # desconhecido é 400 antes de qualquer consulta (nem o snapshot).
    assert repo.methods_called() == ["get_table_columns"]
    assert repo.meta_publicacao is not None  # fixture com snapshot disponível
