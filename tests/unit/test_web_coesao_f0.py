"""Coesão visual F0 (card `t_321d3d87`) — provas herméticas pelo TestClient.

Renderiza `/` e `/app/comparar` de verdade (``TestClient`` + repositório fake,
sem rede/BigQuery) e trava o que o card pede:

* o link "Redes" da landing aponta ao índice de redes (`/app/redes/`), não mais
  à metodologia;
* o submit do formulário de busca da comparação usa `.botao` do protótipo
  (`.formulario button` saiu do `app.css`);
* o `<head>` faz preload também de Source Serif 600 (H1 da landing);
* o `app.css` servido não tem mais a cascata que só casava com a landing
  (`.secao + .secao`) nem o botão de formulário próprio.
"""

from __future__ import annotations

import re

import pytest
from fastapi.testclient import TestClient

from panorama_api.config import Settings
from panorama_api.main import create_app
from tests.unit.conftest import FakeRepository, history_row, school_row

INICIO = "/"
COMPARAR = "/app/comparar"
ESCOLA = "31000001"


def _settings() -> Settings:
    return Settings(
        bq_project="panorama-escola-staging",
        bq_dataset="panorama_serving",
        bq_location="us-central1",
        max_bytes_billed=256 * 1024 * 1024,
        validate_schema_on_startup=False,
        contract_version="mvp-3",
        data_version="dev",
        app_anos_disponiveis="2021,2022,2023,2024,2025",
    )


@pytest.fixture
def cliente():
    repo = FakeRepository(
        schools=[school_row(co_entidade=ESCOLA, no_entidade="ESCOLA MODELO")],
        history=[
            history_row(
                co_entidade=ESCOLA,
                no_entidade="ESCOLA MODELO",
                nu_ano_censo=2024,
                tp_dependencia="4",
                qt_mat_bas=100,
            )
        ],
    )
    with TestClient(create_app(settings=_settings(), repository=repo)) as test_client:
        yield test_client


def _html(resposta, status: int = 200) -> str:
    assert resposta.status_code == status, resposta.text[:600]
    assert resposta.headers["content-type"].startswith("text/html")
    return resposta.text


def _get(cliente: TestClient, caminho: str, **kwargs) -> str:
    kwargs.setdefault("headers", {})
    kwargs["headers"] = {"Accept-Encoding": "identity", **kwargs["headers"]}
    return _html(cliente.get(caminho, **kwargs))


def test_landing_link_redes_aponta_para_o_indice_de_redes(cliente: TestClient):
    html = _get(cliente, INICIO)

    assert '<a href="/app/redes/">Redes</a>' in html
    assert '<a href="/app/metodologia">Redes</a>' not in html
    assert ">Sumário</a>" not in html
    assert ">Mercado</a>" not in html


def test_comparar_submit_usa_botao_do_prototipo(cliente: TestClient):
    html = _get(cliente, COMPARAR, params={"escolas": ESCOLA})

    assert (
        '<button class="botao botao--primario botao--compacto" type="submit">Buscar escola</button>'
        in html
    )
    assert '<button type="submit">Buscar escola</button>' not in html


def test_preload_do_source_serif_600_presente(cliente: TestClient):
    html = _get(cliente, INICIO)

    preloads = re.findall(r'<link[^>]*rel="preload"[^>]*>', html)
    serif = [
        tag
        for tag in preloads
        if re.search(r'href="/app/static/[0-9a-f]{12}-source-serif-600\.woff2"', tag)
    ]
    assert len(serif) == 1, preloads
    assert 'as="font"' in serif[0]
    assert 'type="font/woff2"' in serif[0]
    assert "crossorigin" in serif[0]
    assert html.index(serif[0]) < html.index('rel="stylesheet"')


def test_app_css_nao_redeclara_a_cascata_de_prototipo():
    from panorama_api.web.routes import STATIC_DIR

    css = (STATIC_DIR / "app.css").read_text(encoding="utf-8")

    assert "secao + .secao" not in css
    assert "formulario button" not in css
    assert ".campo label" not in css
    assert "border: 1px solid var(--muted)" not in css
