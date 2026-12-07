"""`GET /health` — liveness sem BigQuery (card `t_a47b53c7`, decisão D6).

O handler usa `MetaRuntime.peek()`: lê o snapshot que já está em memória e
**nunca** dispara consulta. Estes testes provam isso com um repositório que
levanta em qualquer chamada.
"""

from __future__ import annotations

from typing import Any, cast

from fastapi.testclient import TestClient

from panorama_api.config import Settings
from panorama_api.main import create_app
from panorama_api.repositories.serving import ServingRepository
from tests.unit.conftest import meta_publicacao_row


class RepoQueExplode:
    """Qualquer leitura do repositório falha: `/health` não pode tocar nisto."""

    def __getattr__(self, nome: str) -> Any:
        def metodo(*_args: Any, **_kwargs: Any) -> Any:
            raise AssertionError(f"BigQuery consultado no request: {nome}")

        return metodo


def _settings(**overrides: Any) -> Settings:
    base: dict[str, Any] = {
        "bq_project": "panorama-escola-staging",
        "bq_dataset": "panorama_serving",
        "bq_location": "us-central1",
        # O startup valida o schema; aqui o repositório explode de propósito.
        "validate_schema_on_startup": False,
    }
    base.update(overrides)
    return Settings(**base)


def test_health_responde_sem_consultar_dados(client, repository):
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "version": "0.1.0",
        "contract": "serving-marts/mvp-5",
        # Sem snapshot: a geração/o run publicados são desconhecidos, não zero.
        "generation": None,
        "active_run_id": None,
    }
    # só a validação de schema do startup tocou o repositório
    assert repository.methods_called() == ["get_table_columns"]


def test_health_nao_usa_envelope(client):
    body = client.get("/health").json()

    assert "data" not in body
    assert "meta" not in body


def test_health_com_repositorio_que_explode_continua_200():
    """Prova de zero consulta no request: nem o snapshot é lido por aqui."""
    app = create_app(settings=_settings(), repository=cast(ServingRepository, RepoQueExplode()))

    with TestClient(app) as cliente:
        resposta = cliente.get("/health")

    assert resposta.status_code == 200
    body = resposta.json()
    assert body["status"] == "ok"
    assert body["generation"] is None
    assert body["active_run_id"] is None


def test_health_publica_geracao_e_run_do_snapshot_em_cache(repository):
    """/v1/meta aquece o cache; /health repete o que está em memória."""
    repository.meta_publicacao = meta_publicacao_row()
    app = create_app(settings=_settings(validate_schema_on_startup=False), repository=repository)

    with TestClient(app) as cliente:
        assert cliente.get("/v1/meta").status_code == 200
        body = cliente.get("/health").json()

    assert body["contract"] == "serving-marts/mvp-5"
    assert body["generation"] == 9
    assert body["active_run_id"] == "20261124T135047757810Z-f25f186dd6f5"
    # O snapshot foi lido uma única vez (pelo /v1/meta).
    assert repository.methods_called().count("get_meta_publicacao") == 1
