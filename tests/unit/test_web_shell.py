"""Shell único do front — coesão visual F1 (card `t_bdd9ad97`).

Cobre, sobre o HTML renderizado de verdade (``TestClient`` + repositório fake,
sem rede/BigQuery), os critérios de aceite do card:

* todas as rotas web — landing, `/app/*`, redirecionados e uma 404 — usam o
  mesmo header `.lnav` da landing e o mesmo rodapé `.rodape`, com a linha de
  versão `dados X · contrato Y`;
* o header traz as quatro categorias do app (Escolas · Municípios · Redes ·
  Metodologia) em todas as rotas; `aria-current="page"` só no índice da seção
  e `aria-current="true"` só na área dona de uma tela-filha; a landing não tem
  `aria-current`;
* o CTA "Explorar o Panorama" e a barra `.lnav__progresso` só existem na
  landing; o selo `.selo-data` (Censo Escolar · INEP) só nas telas internas;
* o menu mobile é um `<details class="lnav__menu">` recolhível com `<summary>`
  nativo — abre sem JS, em todas as páginas — e o `shell.css` tem os estados
  de desktop e de < 860px;
* nos templates não sobrou `.topo` / `.menu` / `rodape_final` (grep do card).
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from panorama_api.config import Settings
from panorama_api.core.http_cache import HttpCacheMiddleware
from panorama_api.main import create_app
from panorama_api.web import PREFIXO_WEB
from tests.unit.conftest import (
    FakeRepository,
    competidor_row,
    history_row,
    indicator_row,
    market_row,
    municipio_row,
    rede_serie_estadual_row,
    rede_unidade_row,
    school_row,
    share_row,
)

ANOS = (2021, 2022, 2023, 2024, 2025)
ESCOLA = "31000001"
MUNICIPIO = "3106200"
RAIZ_REDE = "03773834"

#: Rótulo e href de cada categoria do header, na ordem do DOM.
CATEGORIAS = (
    ("Escolas", "/app/"),
    ("Municípios", "/app/mercados/"),
    ("Redes", "/app/redes/"),
    ("Metodologia", "/app/metodologia"),
)

#: `(rota, status, nome lógico, página marcada no nav)`.
#: `pagina=None` → a rota não é índice de seção (landing, ficha, mercado,
#: comparar, rede, 404): nenhum `aria-current="page"` no header.
ROTAS = (
    ("/", 200, "landing", None),
    ("/app/", 200, "busca", "/app/"),
    (f"/app/escolas/{ESCOLA}", 200, "ficha", None),
    (f"/app/escolas/{ESCOLA}/concorrencia", 200, "concorrencia", None),
    (f"/app/comparar?escolas={ESCOLA}", 200, "comparar", None),
    ("/app/mercados/", 200, "indice-municipios", "/app/mercados/"),
    (f"/app/mercados/{MUNICIPIO}", 200, "mercado", None),
    (f"/app/mercados/{MUNICIPIO}/escolas", 200, "mercado-escolas", None),
    ("/app/redes/", 200, "indice-redes", "/app/redes/"),
    (
        f"/app/redes/mantenedora/{RAIZ_REDE}?recorte=estado",
        200,
        "rede",
        None,
    ),
    ("/app/metodologia", 200, "metodologia", "/app/metodologia"),
    ("/app/rota-que-nao-existe", 404, "404", None),
)

#: `aria-current="true"` esperado nas telas-filha (área dona), por nome lógico.
AREA_TRUE = {
    "ficha": "/app/",
    "concorrencia": "/app/",
    "comparar": "/app/",
    "mercado": "/app/mercados/",
    "mercado-escolas": "/app/mercados/",
    "rede": "/app/redes/",
}

TEMPLATES = (
    Path(__file__).resolve().parents[2]
    / "src"
    / "panorama_api"
    / "web"
    / "templates"
)
SHELL_CSS = (
    Path(__file__).resolve().parents[2]
    / "src"
    / "panorama_api"
    / "web"
    / "static"
    / "shell.css"
)

#: Teto do `<header>` renderizado do shell (o antigo era 1,5 KB; o shell novo
#: soma o `<details>/<summary>` do menu mobile — ver `test_web_navegacao`).
TETO_HEADER_BYTES = 1536


def _settings() -> Settings:
    return Settings(
        bq_project="panorama-escola-staging",
        bq_dataset="panorama_serving",
        bq_location="us-central1",
        max_bytes_billed=256 * 1024 * 1024,
        validate_schema_on_startup=False,
        contract_version="mvp-3",
        data_version="dev",
        app_anos_disponiveis=",".join(str(ano) for ano in ANOS),
    )


@pytest.fixture
def shell_repo() -> FakeRepository:
    """Repositório fake com uma escola, série, mercado e uma rede."""
    return FakeRepository(
        municipios=[municipio_row()],
        schools=[school_row(co_entidade=ESCOLA)],
        history=[history_row(co_entidade=ESCOLA, nu_ano_censo=ano) for ano in ANOS],
        indicators=[indicator_row(co_entidade=ESCOLA, nu_ano_censo=2025)],
        competidores=[competidor_row(co_entidade=ESCOLA, nu_ano_censo=2025)],
        markets=[market_row(nu_ano_censo=ano, etapa="bas") for ano in ANOS],
        share=[share_row(nu_ano_censo=ano) for ano in ANOS],
        rede_serie=[rede_serie_estadual_row()],
        rede_unidades=[rede_unidade_row()],
    )


@pytest.fixture
def cliente(shell_repo: FakeRepository) -> TestClient:
    app = create_app(settings=_settings(), repository=shell_repo)
    with TestClient(app) as test_client:
        yield test_client


def _limpar_cache_de_paginas(cliente: TestClient) -> None:
    pilha = cliente.app.middleware_stack
    while pilha is not None:
        if (
            isinstance(pilha, HttpCacheMiddleware)
            and pilha.prefix == PREFIXO_WEB
            and pilha.pagina
        ):
            pilha.cache.clear()
            return
        pilha = getattr(pilha, "app", None)
    raise AssertionError("cache de páginas /app não encontrado no stack")


def _abrir(cliente: TestClient, caminho: str, status: int) -> str:
    _limpar_cache_de_paginas(cliente)
    resposta = cliente.get(
        caminho, headers={"Accept-Encoding": "identity", "Accept": "text/html"}
    )
    assert resposta.status_code == status, (caminho, resposta.status_code)
    assert resposta.headers["content-type"].startswith("text/html"), caminho
    return resposta.text


def _header(html: str) -> str:
    achado = re.search(r'<header class="lnav"[^>]*>.*?</header>', html, re.S)
    assert achado is not None, "header .lnav ausente"
    return achado.group(0)


def _navbar(html: str) -> str:
    achado = re.search(
        r'<nav class="lnav__links" aria-label="Navegação principal">.*?</nav>',
        html,
        re.S,
    )
    assert achado is not None, "nav das categorias ausente"
    return achado.group(0)


# -- 1. header único e as quatro categorias em todas as rotas -----------------


@pytest.mark.parametrize(("caminho", "status", "nome", "_pagina"), ROTAS)
def test_toda_rota_tem_o_header_lnav_e_as_quatro_categorias(
    cliente: TestClient, caminho: str, status: int, nome: str, _pagina: str | None
):
    html = _abrir(cliente, caminho, status)

    # Critério do card: `grep -c 'lnav'` ≥ 1 no HTML renderizado de toda rota.
    assert html.count("lnav") >= 1, nome
    assert html.count('aria-label="Navegação principal"') == 1, nome
    header = _header(html)
    assert '<a class="marca" href="/"' in header, nome
    assert '<details class="lnav__menu">' in header, nome

    navbar = _navbar(html)
    posicoes = []
    for rotulo, href in CATEGORIAS:
        link = re.search(
            rf'<a href="{re.escape(href)}"(?: aria-current="(?:page|true)")?>{rotulo}</a>',
            navbar,
        )
        assert link is not None, (nome, rotulo)
        posicoes.append(navbar.index(link.group(0)))
    assert posicoes == sorted(posicoes), nome

    # O shell antigo (`.topo` / `.menu`) não existe em nenhuma rota.
    assert 'class="topo"' not in html, nome
    assert 'class="menu"' not in html, nome


# -- 2. aria-current: page só no índice da seção; landing sem aria-current ----


@pytest.mark.parametrize(("caminho", "status", "nome", "pagina"), ROTAS)
def test_aria_current_so_no_indice_da_secao(
    cliente: TestClient, caminho: str, status: int, nome: str, pagina: str | None
):
    html = _abrir(cliente, caminho, status)
    header = _header(html)
    navbar = _navbar(html)

    if nome == "landing":
        assert "aria-current" not in header, nome
        return

    if pagina is not None:
        assert navbar.count('aria-current="page"') == 1, nome
        rotulo = next(r for r, href in CATEGORIAS if href == pagina)
        assert (
            f'<a href="{pagina}" aria-current="page">{rotulo}</a>' in navbar
        ), nome
        assert 'aria-current="true"' not in navbar, nome
        return

    # Tela-filha ou 404: nunca `page`.
    assert 'aria-current="page"' not in navbar, nome
    area = AREA_TRUE.get(nome)
    if area is not None:
        assert navbar.count('aria-current="true"') == 1, nome
        assert f'aria-current="true"' in navbar
        rotulo = next(r for r, href in CATEGORIAS if href == area)
        assert (
            f'<a href="{area}" aria-current="true">{rotulo}</a>' in navbar
        ), nome
    else:
        assert "aria-current" not in navbar, nome


# -- 3. CTA, selo e progresso: um ou outro, cada um no seu lugar ---------------


@pytest.mark.parametrize(("caminho", "status", "nome", "_pagina"), ROTAS)
def test_cta_selo_e_progresso_sao_exclusivos_da_landing(
    cliente: TestClient, caminho: str, status: int, nome: str, _pagina: str | None
):
    html = _abrir(cliente, caminho, status)
    header = _header(html)

    if nome == "landing":
        assert 'class="botao botao--secundario botao--header"' in header
        assert "Explorar o Panorama" in header
        assert 'href="/app/"' in header
        assert 'class="lnav__progresso"' in header
        assert 'id="progresso"' in header
        assert 'class="selo-data"' not in html
        return

    assert 'class="botao botao--secundario botao--header"' not in html, nome
    assert 'class="lnav__progresso"' not in html, nome
    assert 'id="progresso"' not in html, nome
    assert "Explorar o Panorama" not in html, nome
    assert '<span class="selo-data">' in header, nome
    assert "Censo Escolar · INEP" in header, nome


# -- 4. rodapé `.rodape` em todas as rotas, com versão de dados/contrato -------


@pytest.mark.parametrize(("caminho", "status", "nome", "_pagina"), ROTAS)
def test_rodape_global_com_versoes_em_todas_as_rotas(
    cliente: TestClient, caminho: str, status: int, nome: str, _pagina: str | None
):
    html = _abrir(cliente, caminho, status)

    assert '<footer class="rodape">' in html, nome
    assert 'class="rodape__nota"' in html, nome
    assert 'aria-label="Links do rodapé"' in html, nome
    assert '<code>dados dev · contrato mvp-3</code>' in html, nome
    assert "rodape-final" not in html, nome
    # A marca aparece no header e no rodapé — duas vezes, como na landing.
    assert html.count('<a class="marca" href="/"') == 2, nome
    # Links do rodapé = as mesmas quatro categorias do header.
    rodape = re.search(r'<footer class="rodape">.*?</footer>', html, re.S)
    assert rodape is not None, nome
    for rotulo, href in CATEGORIAS:
        assert f'<a href="{href}">{rotulo}</a>' in rodape.group(0), (nome, rotulo)


# -- 5. menu mobile: recolhível, sem JS, em todas as páginas ------------------


@pytest.mark.parametrize(("caminho", "status", "nome", "_pagina"), ROTAS)
def test_menu_mobile_e_recolhivel_e_operavel_sem_js(
    cliente: TestClient, caminho: str, status: int, nome: str, _pagina: str | None
):
    html = _abrir(cliente, caminho, status)
    header = _header(html)

    # O recolhível é um `<details>` fechado por padrão (sem o atributo `open`),
    # com `<summary>` nativo e o `<nav>` das categorias dentro dele: o
    # navegador abre e fecha sem nenhum JS.
    assert '<details class="lnav__menu">' in header, nome
    assert "<summary>Menu</summary>" in header, nome
    assert not re.search(r'<details class="lnav__menu"[^>]*\bopen\b', header), nome
    bloco = re.search(
        r'<details class="lnav__menu">.*?</details>', header, re.S
    )
    assert bloco is not None, nome
    assert '<nav class="lnav__links" aria-label="Navegação principal">' in bloco.group(0)
    for rotulo, _href in CATEGORIAS:
        assert f">{rotulo}</a>" in bloco.group(0), (nome, rotulo)

    # Sem botão próprio, sem handler inline e sem script de menu.
    assert "<button" not in header, nome
    assert "onclick" not in header.lower(), nome
    assert "aria-expanded" not in header, nome
    assert "<script" not in header, nome


def test_shell_css_tem_os_estados_do_menu_e_do_header():
    """Estados de CSS que tornam o `<details>` menu do desktop e do mobile."""
    css = SHELL_CSS.read_text(encoding="utf-8")

    # Desktop (base): summary some e as opções ficam em linha, como na landing;
    # o `<details>` fechado não esconde o conteúdo (`::details-content`).
    assert ".lnav__menu { margin-left: auto; display: flex; align-items: center; }" in css
    assert ".lnav__menu > summary { display: none; }" in css
    assert ".lnav__menu::details-content { content-visibility: visible; }" in css
    # Mobile < 860px: o summary é o botão "Menu" e o painel abre com `[open]`.
    assert "@media (max-width: 860px)" in css
    assert "display: inline-flex; align-items: center; gap: 8px;" in css
    assert ".lnav__menu > .lnav__links {" in css
    assert ".lnav__menu[open] > .lnav__links { display: flex; }" in css


# -- 6. critério grep do card: templates sem o shell antigo --------------------


def test_templates_nao_usam_mais_o_shell_antigo_nem_a_macro_de_rodape():
    """`grep -rn 'class="topo"\\|class="menu"\\|rodape_final'` nos templates = vazio."""
    proibidos = re.compile(r'class="topo"|class="menu"|rodape_final')
    sobras: list[str] = []
    for caminho in sorted(TEMPLATES.rglob("*.html")):
        for numero, linha in enumerate(
            caminho.read_text(encoding="utf-8").splitlines(), start=1
        ):
            if proibidos.search(linha):
                sobras.append(f"{caminho.relative_to(TEMPLATES)}:{numero}")
    assert sobras == [], sobras
    assert not (TEMPLATES / "partials" / "rodape.html").read_text(encoding="utf-8").count(
        "rodape-final"
    )
