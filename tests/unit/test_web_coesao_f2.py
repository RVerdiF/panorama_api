"""Coesão visual F2 (card `t_58bd526f`) — sistema de botões e marca.

Cobre, sobre o HTML renderizado de verdade (``TestClient`` + repositório fake)
e sobre os stylesheets versionados, os critérios de aceite do card:

* todo ``<button>`` das rotas web tem classe ``botao`` (exceto o cabeçalho
  ordenável ``th … button``, a seta da combobox ``.combo__seta``, o botão de
  chip e o toggle do menu mobile, que é um ``<summary>``, não um ``<button>``);
* ``.botao`` padrão tem o tamanho da landing (50px / 0 24px / ``--text-base``),
  ``.botao--compacto`` o tamanho anterior (46px / 0 20px / ``--text-sm``),
  ``.botao--mini`` segue 34px e ``.botao--header`` é o CTA de 38px do header;
* o ``landing.css`` não tem override por contexto (``.hero__acoes .botao`` e
  ``.fecho__acoes .botao`` saíram) e o ``.lnav__cta`` não existe mais em
  template nem em CSS;
* a marca PE tem um tamanho só (34/14/16/9px), definido sem contexto no
  ``shell.css``.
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

ROTAS = (
    ("/", 200, "landing"),
    ("/app/", 200, "busca"),
    (f"/app/escolas/{ESCOLA}", 200, "ficha"),
    (f"/app/escolas/{ESCOLA}/concorrencia", 200, "concorrencia"),
    (f"/app/comparar?escolas={ESCOLA}", 200, "comparar"),
    ("/app/mercados/", 200, "indice-municipios"),
    (f"/app/mercados/{MUNICIPIO}", 200, "mercado"),
    (f"/app/mercados/{MUNICIPIO}/escolas", 200, "mercado-escolas"),
    ("/app/redes/", 200, "indice-redes"),
    (f"/app/redes/mantenedora/{RAIZ_REDE}?recorte=estado", 200, "rede"),
    ("/app/metodologia", 200, "metodologia"),
    ("/app/rota-que-nao-existe", 404, "404"),
)

STATIC = (
    Path(__file__).resolve().parents[2] / "src" / "panorama_api" / "web" / "static"
)
TEMPLATES = (
    Path(__file__).resolve().parents[2]
    / "src"
    / "panorama_api"
    / "web"
    / "templates"
)
SHELL_CSS = STATIC / "shell.css"
LANDING_CSS = STATIC / "landing.css"
APP_CSS = STATIC / "app.css"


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


def _classes(tag: str) -> set[str]:
    achado = re.search(r'class="([^"]*)"', tag)
    return set(achado.group(1).split()) if achado else set()


def _e_do_cabecalho_ordenavel(html: str, inicio: int) -> bool:
    """Está entre o último ``<th`` e o seu fechamento?"""
    antes = html[:inicio]
    return antes.rfind("<th") > antes.rfind("</th>")


def _de_regra(seletor: str, css: str) -> str:
    """Declarações da regra cujo seletor é exatamente `seletor` (última vence)."""
    achados = re.findall(rf"(?m)^{re.escape(seletor)}\s*\{{([^}}]*)\}}", css)
    assert achados, f"regra ausente: {seletor}"
    return achados[-1]


def _sem_comentarios(css: str) -> str:
    return re.sub(r"/\*.*?\*/", "", css, flags=re.S)


# -- 1. todo <button> renderizado é .botao ------------------------------------


@pytest.mark.parametrize(("caminho", "status", "nome"), ROTAS)
def test_todo_button_renderizado_tem_classe_botao(
    cliente: TestClient, caminho: str, status: int, nome: str
):
    html = _abrir(cliente, caminho, status)

    excecoes_combo = 0
    verificados = 0
    for achado in re.finditer(r"<button\b[^>]*>", html):
        tag = achado.group(0)
        classes = _classes(tag)

        # Exceções nomeadas no critério do card.
        if "combo__seta" in classes:
            excecoes_combo += 1
            continue
        if _e_do_cabecalho_ordenavel(html, achado.start()):
            continue
        if "chip" in classes:
            continue

        verificados += 1
        assert "botao" in classes, (nome, tag)

    if nome in ("busca", "comparar", "mercado", "mercado-escolas"):
        assert verificados >= 1, f"nenhum <button> de botão encontrado em {nome}"
    if nome == "busca":
        assert excecoes_combo == 1, nome


# -- 2. o sistema de botões vive em shell.css ---------------------------------


def test_botao_padrao_tem_o_tamanho_da_landing():
    shell = SHELL_CSS.read_text(encoding="utf-8")

    base = _de_regra(".botao", shell)
    assert "min-height: 50px" in base
    assert "padding: 0 24px" in base
    assert "font-size: var(--text-base)" in base


def test_variantes_compacto_mini_e_header():
    shell = SHELL_CSS.read_text(encoding="utf-8")

    compacto = _de_regra(".botao--compacto", shell)
    assert "min-height: 46px" in compacto
    assert "padding: 0 20px" in compacto
    assert "font-size: var(--text-sm)" in compacto

    mini = _de_regra(".botao--mini", shell)
    assert "min-height: 34px" in mini

    header = _de_regra(".botao--header", shell)
    assert "min-height: 38px" in header
    assert "font-size: var(--text-sm)" in header


def test_nenhum_estilo_de_botao_fora_de_botao_estrela():
    for arquivo in (SHELL_CSS, LANDING_CSS, APP_CSS):
        css = _sem_comentarios(arquivo.read_text(encoding="utf-8"))
        for preludio in re.findall(r"(?m)^([^{}@\n][^{}]*)\{", css):
            if ".botao" not in preludio:
                continue
            classes = re.findall(r"\.([A-Za-z][A-Za-z0-9_-]*)", preludio)
            fora = [c for c in classes if not c.startswith("botao")]
            assert not fora, f"{arquivo.name}: seletor com contexto para botão: {preludio.strip()}"


def test_landing_sem_override_de_acoes_por_contexto():
    landing = LANDING_CSS.read_text(encoding="utf-8")

    assert not re.search(r"__acoes\s+\.botao", landing), "__acoes .botao ainda em landing.css"


def test_lnav_cta_nao_existe_mais_em_template_nem_css():
    for raiz, padrao in ((TEMPLATES, "*.html"), (STATIC, "*.css")):
        for arquivo in raiz.rglob(padrao):
            if "prototipo" in arquivo.parts:
                continue
            assert "lnav__cta" not in arquivo.read_text(encoding="utf-8"), arquivo


# -- 3. marca PE com um tamanho só --------------------------------------------


def test_marca_tem_um_tamanho_so_sem_regra_por_contexto():
    shell = _sem_comentarios(SHELL_CSS.read_text(encoding="utf-8"))

    sinal = _de_regra(".marca__sinal", shell)
    assert "width: 34px" in sinal
    assert "height: 34px" in sinal
    assert "font-size: 14px" in sinal
    assert "font-size: 16px" in _de_regra(".marca__nome", shell)
    assert "font-size: 9px" in _de_regra(".marca__sub", shell)

    assert not re.search(r"\.lnav\s+\.marca__|\.rodape\s+\.marca__", shell)
