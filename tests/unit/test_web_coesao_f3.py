"""Coesão visual F3 (card `t_e8cc9be5`) — padrões das telas internas.

Cobre, sobre o HTML renderizado de verdade (``TestClient`` + repositório fake,
sem rede/BigQuery), os critérios de aceite do card:

* em cada rota interna renderizada existe ``.tela-topo`` com ``p.trilha`` e
  ``p.tela-sub`` no topo (busca, ficha, concorrência, comparação com uma e com
  duas escolas, índices, mercado, rede, metodologia e a página de erro);
* todo wrapper ``.tabela-rolagem`` tem ``role="region"``, ``aria-label`` e
  ``tabindex="0"`` (rolagem horizontal alcançável pelo teclado);
* nenhum sinônimo legado volta ao HTML: ``.tabela-rolavel``, ``.subtitulo``
  e ``.dica``;
* cabeçalho ordenável é um só sistema: todo ``th[data-tipo]`` renderizado
  traz ``class="ordenavel"`` (o sistema do protótipo, `panorama.css`), com o
  ``<button>`` e o ``<span>`` da seta.

Fica de fora (F4, card `t_455cbb25`): a guarda de classes usadas × CSS e as
demais regras de identidade visual.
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
ESCOLA_B = "31000002"
MUNICIPIO = "3106200"
RAIZ_REDE = "03773834"

#: Rotas internas (tudo sob `/app`, sem a landing) e o status esperado.
ROTAS = (
    ("/app/", 200, "busca"),
    (f"/app/escolas/{ESCOLA}", 200, "ficha"),
    (f"/app/escolas/{ESCOLA}/concorrencia", 200, "concorrencia"),
    (f"/app/comparar?escolas={ESCOLA}", 200, "comparar-uma"),
    (f"/app/comparar?escolas={ESCOLA},{ESCOLA_B}", 200, "comparar-duas"),
    ("/app/mercados/", 200, "indice-municipios"),
    (f"/app/mercados/{MUNICIPIO}", 200, "mercado"),
    (f"/app/mercados/{MUNICIPIO}/escolas", 200, "mercado-escolas"),
    ("/app/redes/", 200, "indice-redes"),
    (f"/app/redes/mantenedora/{RAIZ_REDE}?recorte=estado", 200, "rede"),
    ("/app/metodologia", 200, "metodologia"),
    ("/app/rota-que-nao-existe", 404, "erro-404"),
)

WEB = (
    Path(__file__).resolve().parents[2]
    / "src"
    / "panorama_api"
    / "web"
)
TEMPLATES = WEB / "templates"
STATIC = WEB / "static"

#: Templates das telas internas que precisam carregar `div.tela-topo`.
TELAS_INTERNAS = (
    "busca.html",
    "escola.html",
    "comparar.html",
    "mercado.html",
    "mercados_indice.html",
    "rede.html",
    "redes_indice.html",
    "metodologia.html",
    "erro.html",
)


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
def repo() -> FakeRepository:
    return FakeRepository(
        municipios=[municipio_row()],
        schools=[
            school_row(co_entidade=ESCOLA),
            school_row(co_entidade=ESCOLA_B, no_entidade="ESCOLA CONCORRENTE"),
        ],
        history=[
            history_row(co_entidade=co_entidade, nu_ano_censo=ano)
            for co_entidade in (ESCOLA, ESCOLA_B)
            for ano in ANOS
        ],
        indicators=[indicator_row(co_entidade=ESCOLA, nu_ano_censo=2025)],
        competidores=[competidor_row(co_entidade=ESCOLA, nu_ano_censo=2025)],
        markets=[market_row(nu_ano_censo=ano, etapa="bas") for ano in ANOS],
        share=[share_row(nu_ano_censo=ano) for ano in ANOS],
        rede_serie=[rede_serie_estadual_row()],
        rede_unidades=[rede_unidade_row()],
    )


@pytest.fixture
def cliente(repo: FakeRepository) -> TestClient:
    app = create_app(settings=_settings(), repository=repo)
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


# -- 1. topo de página: .tela-topo + .trilha + .tela-sub ----------------------


@pytest.mark.parametrize(("caminho", "status", "nome"), ROTAS)
def test_rota_interna_tem_tela_topo_com_trilha_e_tela_sub(
    cliente: TestClient, caminho: str, status: int, nome: str
):
    html = _abrir(cliente, caminho, status)

    topo = re.search(r'<div class="tela-topo">(.*?)</div>', html, re.S)
    assert topo is not None, f"{nome}: sem div.tela-topo"
    bloco = topo.group(1)

    assert '<p class="trilha">' in bloco, f"{nome}: .tela-topo sem p.trilha"
    assert "<h1" in bloco, f"{nome}: .tela-topo sem h1"
    assert '<p class="tela-sub">' in bloco, f"{nome}: .tela-topo sem p.tela-sub"


@pytest.mark.parametrize("template", TELAS_INTERNAS)
def test_template_da_tela_interna_declara_tela_topo(template: str):
    """Critério literal: as 9 telas internas usam `div.tela-topo`."""
    texto = (TEMPLATES / template).read_text(encoding="utf-8")

    assert 'class="tela-topo"' in texto, template


def test_apenas_a_landing_fica_fora_das_telas_internas():
    com_tela_topo = sorted(
        caminho.name
        for caminho in TEMPLATES.glob("*.html")
        if 'class="tela-topo"' in caminho.read_text(encoding="utf-8")
    )

    assert com_tela_topo == sorted(TELAS_INTERNAS)


# -- 2. tabelas: rolamento acessível ------------------------------------------


@pytest.mark.parametrize(("caminho", "status", "nome"), ROTAS)
def test_toda_tabela_rolagem_tem_role_aria_e_tabindex(
    cliente: TestClient, caminho: str, status: int, nome: str
):
    html = _abrir(cliente, caminho, status)

    wrappers = re.findall(r'<div[^>]*class="tabela-rolagem"[^>]*>', html)
    for tag in wrappers:
        assert 'role="region"' in tag, f"{nome}: wrapper sem role=region: {tag}"
        assert re.search(r'aria-label="[^"]+"', tag), (
            f"{nome}: wrapper sem aria-label: {tag}"
        )
        assert 'tabindex="0"' in tag, f"{nome}: wrapper sem tabindex=0: {tag}"


def test_wrappers_de_rolagem_do_html_cru_tambem_tem_atributos():
    """A trava vale no template cru, não só no que a fixture renderiza."""
    faltando = []
    for caminho in sorted(TEMPLATES.rglob("*.html")):
        html = caminho.read_text(encoding="utf-8")
        for tag in re.findall(r'<div[^>]*class="tabela-rolagem"[^>]*>', html):
            if (
                'role="region"' not in tag
                or not re.search(r'aria-label="', tag)
                or 'tabindex="0"' not in tag
            ):
                faltando.append(f"{caminho.name}: {tag}")

    assert not faltando, "wrapper .tabela-rolagem incompleto: " + "; ".join(faltando)


# -- 3. nenhum sinônimo legado ------------------------------------------------


@pytest.mark.parametrize(("caminho", "status", "nome"), ROTAS)
def test_rota_interna_nao_usa_sinonimos_legados(
    cliente: TestClient, caminho: str, status: int, nome: str
):
    html = _abrir(cliente, caminho, status)

    for classe in ("tabela-rolavel", "subtitulo", "dica"):
        assert not re.search(rf'class="[^"]*\b{classe}\b[^"]*"', html), (
            f"{nome}: classe legada .{classe} no HTML"
        )


def test_templates_e_css_sem_sinonimos_legados():
    """Os greps do critério de aceite, em forma de teste."""
    for raiz, padrao in ((TEMPLATES, "*.html"), (STATIC, "*.css")):
        for arquivo in sorted(raiz.rglob(padrao)):
            if "prototipo" in arquivo.parts:
                # O CSS vendorizado é byte a byte do design; não é nosso.
                continue
            texto = arquivo.read_text(encoding="utf-8")
            for termo in ("tabela-rolavel", 'class="subtitulo"', 'class="dica"'):
                assert termo not in texto, f"{arquivo.name}: {termo}"


# -- 4. cabeçalho ordenável: um só sistema -----------------------------------


@pytest.mark.parametrize(("caminho", "status", "nome"), ROTAS)
def test_todo_th_ordenavel_usa_o_sistema_do_prototipo(
    cliente: TestClient, caminho: str, status: int, nome: str
):
    html = _abrir(cliente, caminho, status)

    for tag in re.findall(r"<th\b[^>]*>", html):
        if 'data-tipo="' not in tag:
            continue
        classes = re.search(r'class="([^"]*)"', tag)
        assert classes and "ordenavel" in classes.group(1).split(), (
            f"{nome}: th[data-tipo] fora do sistema th.ordenavel: {tag}"
        )
