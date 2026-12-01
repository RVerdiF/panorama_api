"""Cache TTL single-flight do snapshot de `meta_publicacao` (card `t_a47b53c7`).

Cobre as decisões D3/D5: leitura amortizada por TTL contado da **última
tentativa** (inclusive falha), refresh *single-flight*, snapshot velho servido
com a idade, e a lista de anos com fallback para o ambiente + aviso.
"""

from __future__ import annotations

import threading
import time

import pytest

from panorama_api.config import Settings
from panorama_api.services.meta import (
    AVISO_FALLBACK_ENV,
    MetaRuntime,
    from_row,
)
from tests.unit.conftest import FakeRepository, meta_publicacao_row


class Relogio:
    """Relógio monotônico controlado pelo teste."""

    def __init__(self, agora: float = 1_000.0) -> None:
        self.agora = agora

    def __call__(self) -> float:
        return self.agora

    def avanca(self, segundos: float) -> None:
        self.agora += segundos


def _settings(**overrides: object) -> Settings:
    base: dict[str, object] = {
        "bq_project": "panorama-escola-staging",
        "bq_dataset": "panorama_serving",
        "api_meta_refresh_seconds": 300,
        "app_anos_disponiveis": "2021,2022,2023,2024,2025",
    }
    base.update(overrides)
    return Settings(**base)


def _runtime(
    repository: FakeRepository, settings: Settings, relogio: Relogio
) -> MetaRuntime:
    return MetaRuntime(repository, settings, clock=relogio)


def test_hit_nao_reconsulta_dentro_do_ttl():
    repo = FakeRepository(meta_publicacao=meta_publicacao_row())
    relogio = Relogio()
    runtime = _runtime(repo, _settings(), relogio)

    primeiro = runtime.snapshot()
    relogio.avanca(299)
    segundo = runtime.snapshot()

    assert primeiro is not None and segundo is not None
    assert primeiro.meta.active_run_id == segundo.meta.active_run_id
    assert repo.methods_called() == ["get_meta_publicacao"]


def test_expira_apos_o_ttl_e_rele():
    repo = FakeRepository(meta_publicacao=meta_publicacao_row())
    relogio = Relogio()
    runtime = _runtime(repo, _settings(api_meta_refresh_seconds=300), relogio)

    runtime.snapshot()
    relogio.avanca(301)
    repo.meta_publicacao = meta_publicacao_row(generation=10, active_run_id="run-10")
    novo = runtime.snapshot()

    assert novo is not None
    assert novo.meta.generation == 10
    assert repo.methods_called().count("get_meta_publicacao") == 2
    assert runtime.idade_segundos(novo) == 0


def test_refresh_e_single_flight():
    """N threads com o snapshot vencido geram **uma** consulta."""
    repo = FakeRepository(meta_publicacao=meta_publicacao_row())
    relogio = Relogio()
    runtime = _runtime(repo, _settings(), relogio)
    # Aquece e vence o TTL: todas as threads caem no refresh ao mesmo tempo.
    runtime.snapshot()
    relogio.avanca(301)

    original = repo.get_meta_publicacao

    def lento():
        time.sleep(0.05)  # alarga a janela sem mudar a semântica
        return original()

    repo.get_meta_publicacao = lento  # type: ignore[method-assign]

    barreira = threading.Barrier(4)
    resultados: list[object] = []

    def trabalhadora() -> None:
        barreira.wait()
        resultados.append(runtime.snapshot())

    threads = [threading.Thread(target=trabalhadora) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert all(resultado is not None for resultado in resultados)
    # 1 leitura do aquecimento + 1 do refresh: nenhuma das outras 3 threads leu.
    assert repo.methods_called().count("get_meta_publicacao") == 2


def test_falha_com_snapshot_preserva_o_anterior_e_nao_martela():
    repo = FakeRepository(meta_publicacao=meta_publicacao_row())
    relogio = Relogio()
    runtime = _runtime(repo, _settings(), relogio)

    aquecido = runtime.snapshot()
    assert aquecido is not None

    repo.errors["get_meta_publicacao"] = RuntimeError("BQ fora")
    relogio.avanca(301)
    depois = runtime.snapshot()

    assert depois is not None
    assert depois.meta.generation == aquecido.meta.generation
    assert runtime.idade_segundos(depois) == 301
    tentativas = repo.methods_called().count("get_meta_publicacao")

    # Falhou agora há pouco: dentro de um TTL não tenta de novo (nem levanta).
    relogio.avanca(10)
    assert runtime.snapshot() is not None
    assert repo.methods_called().count("get_meta_publicacao") == tentativas

    # Passado o TTL da tentativa, tenta outra vez.
    relogio.avanca(300)
    runtime.snapshot()
    assert repo.methods_called().count("get_meta_publicacao") == tentativas + 1


def test_falha_sem_snapshot_devolve_none():
    repo = FakeRepository()
    repo.errors["get_meta_publicacao"] = RuntimeError("BQ fora")
    runtime = _runtime(repo, _settings(), Relogio())

    assert runtime.snapshot() is None


def test_view_vazia_devolve_none():
    repo = FakeRepository(meta_publicacao=None)
    runtime = _runtime(repo, _settings(), Relogio())

    assert runtime.snapshot() is None


def test_peek_nao_consulta_o_repositorio():
    repo = FakeRepository(meta_publicacao=meta_publicacao_row())
    runtime = _runtime(repo, _settings(), Relogio())

    assert runtime.peek() is None
    assert repo.calls == []


def test_anos_prefere_o_snapshot_publicado():
    repo = FakeRepository(
        meta_publicacao=meta_publicacao_row(anos_disponiveis=[2020, 2021, 2022, 2023, 2024, 2025])
    )
    settings = _settings(app_anos_disponiveis="2021,2022,2023,2024,2025")
    runtime = _runtime(repo, settings, Relogio())

    anos = runtime.anos()

    assert anos.anos == (2020, 2021, 2022, 2023, 2024, 2025)
    assert anos.origem == "snapshot"
    assert anos.avisos == []


def test_anos_cai_para_o_env_com_aviso_sem_snapshot():
    repo = FakeRepository()
    repo.errors["get_meta_publicacao"] = RuntimeError("BQ fora")
    settings = _settings(app_anos_disponiveis="2021,2022")
    runtime = _runtime(repo, settings, Relogio())

    anos = runtime.anos()

    assert anos.anos == (2021, 2022)
    assert anos.origem == "env"
    assert anos.avisos == [AVISO_FALLBACK_ENV]


def test_from_row_normaliza_tipos_da_view():
    from datetime import UTC, datetime

    publicado = datetime(2026, 11, 24, 13, 50, 47, tzinfo=UTC)
    meta = from_row(
        {
            "active_run_id": "run-9",
            "generation": 9,
            "published_at": publicado,
            "anos_disponiveis": [2020.0, 2025],
            "ano_mais_recente": 2025,
        }
    )

    assert meta.generation == 9
    assert meta.published_at == publicado
    assert meta.anos_disponiveis == (2020, 2025)
    assert meta.ano_mais_recente == 2025


@pytest.mark.parametrize("valor", [None, [], ()])
def test_from_row_sem_anos(valor):
    meta = from_row({"active_run_id": "r", "generation": 1, "anos_disponiveis": valor})

    assert meta.anos_disponiveis == ()
