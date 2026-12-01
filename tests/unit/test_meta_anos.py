"""Anos do seletor e da validação de `ano`: snapshot publicado > ambiente.

Card `t_a47b53c7` (M4/A4, decisão D5): a lista que alimenta os seletores de ano
do front e a validação de `ano` vem de `meta_publicacao.anos_disponiveis`; só
quando não há snapshot (ou a view não publica a lista) é que se cai para
`APP_ANOS_DISPONIVEIS` — e aí a resposta carrega `ANOS_DE_FALLBACK_ENV` em
`meta.avisos`.
"""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from panorama_api.config import Settings
from panorama_api.core.errors import ProblemError
from panorama_api.main import create_app
from panorama_api.services import indice as service_indice
from panorama_api.services import recorte as service_recorte
from panorama_api.services.meta import AVISO_FALLBACK_ENV, AnosResolvidos
from tests.unit.conftest import FakeRepository, meta_publicacao_row, recorte_row

#: Ambiente defasado de propósito: não tem 2020. O snapshot publicado tem.
ANOS_ENV = "2021,2022,2023,2024,2025"
ANOS_PUBLICADOS = (2020, 2021, 2022, 2023, 2024, 2025)


def _settings() -> Settings:
    return Settings(
        bq_project="panorama-escola-staging",
        bq_dataset="panorama_serving",
        app_anos_disponiveis=ANOS_ENV,
    )


def _recorte(repo: FakeRepository, settings: Settings, **kwargs: Any):
    base: dict[str, Any] = {
        "q": None,
        "co_municipio": None,
        "etapa": None,
        "situacao": None,
        "ordem": "matricula",
        "direcao": "desc",
        "limit": 20,
        "offset": 0,
    }
    base.update(kwargs)
    return service_recorte.escolas_recorte(repo, settings, **base)


def _snapshot() -> AnosResolvidos:
    return AnosResolvidos(anos=ANOS_PUBLICADOS, origem="snapshot")


# -- serviço: recorte da busca --------------------------------------------------


def test_recorte_aceita_ano_que_so_existe_no_snapshot():
    repo = FakeRepository(recorte=[recorte_row()])

    resposta = _recorte(repo, _settings(), ano=2020, anos=_snapshot())

    assert resposta.ano == 2020
    assert resposta.meta.avisos == []
    assert repo.calls[0][1]["ano"] == 2020


def test_recorte_sem_snapshot_usa_o_env_e_avisa():
    repo = FakeRepository(recorte=[recorte_row()])

    resposta = _recorte(repo, _settings(), ano=2021)

    assert resposta.meta.avisos == [AVISO_FALLBACK_ENV]
    # 2020 não está no ambiente: continua fora do contrato.
    with pytest.raises(ProblemError) as excinfo:
        _recorte(repo, _settings(), ano=2020)
    assert excinfo.value.code == "ANO_FORA_DO_CONTRATO"


# -- serviço: índice de municípios ---------------------------------------------


def test_indice_aceita_ano_que_so_existe_no_snapshot():
    repo = FakeRepository(indice=[])

    resposta = service_indice.indice_municipios(
        repo, _settings(), ano=2020, anos=_snapshot()
    )

    assert resposta.ano == 2020
    assert repo.calls[0] == ("get_indice_municipios", {"ano": 2020})


# -- front: o seletor de ano lista o publicado ---------------------------------


def test_seletor_de_ano_do_front_mostra_o_ano_publicado():
    repo = FakeRepository(
        meta_publicacao=meta_publicacao_row(anos_disponiveis=list(ANOS_PUBLICADOS)),
        recorte=[recorte_row()],
    )

    with TestClient(create_app(settings=_settings(), repository=repo)) as cliente:
        resposta = cliente.get("/app/?ano=2020")

    assert resposta.status_code == 200
    assert '<option value="2020"' in resposta.text
    # O ano pedido chegou à consulta do recorte.
    consultas = [kwargs for nome, kwargs in repo.calls if nome == "list_escolas_recorte"]
    assert consultas and consultas[0]["ano"] == 2020


def test_seletor_de_ano_sem_snapshot_mantem_o_ano_fora_do_contrato():
    repo = FakeRepository(recorte=[recorte_row()])

    with TestClient(create_app(settings=_settings(), repository=repo)) as cliente:
        resposta = cliente.get("/app/?ano=2020")

    assert resposta.status_code == 404
    assert "ANO_FORA_DO_CONTRATO" in resposta.text
    assert not [nome for nome, _ in repo.calls if nome == "list_escolas_recorte"]
