"""Entrada do sistema `/` e front `/app` — cards `t_0c84b91f` e `t_386b791c`.

Cobre, sobre o HTML renderizado de verdade (``TestClient`` + repositório fake,
nenhuma rede/BigQuery):

* A1 — `GET /` responde ``200`` com a **página de entrada** em HTML (o redirect
  ``307`` → `/app/` saiu no card `t_386b791c`), `HEAD /` também responde ``200``,
  a página sai com gzip, ``ETag``/`private, no-cache` com ``304``, gera a linha
  `page_view` (prova em `test_web_observabilidade.py`), consulta o
  repositório no máximo 4 vezes por render (recorte fixo, card `t_e06e1ad5`
  + série da prancha, card `t_cd53cdc1`)
  e um erro inesperado nela vira página HTML — e `/v1/*`/`/health`
  continuam intactos;
* A2/A3 — `/app/` sem consulta orienta (o que é, recorte MG, anos de
  `APP_ANOS_DISPONIVEIS`, fonte INEP) e **não** mostra "sem dado" do bloco
  "Recorte da busca", que só aparece depois de uma consulta;
* A5 — o logo do topo é link para a entrada `/`;
* B7 — `aria-current="page"` na tela ativa e trilha com último item sem link em
  escola e mercado;
* D3 — `<title>` do mercado traz o nome do município.
"""

from __future__ import annotations

import re

import pytest
from fastapi import Request
from fastapi.testclient import TestClient

from panorama_api.config import Settings
from panorama_api.core.http_cache import HttpCacheMiddleware
from panorama_api.main import create_app
from panorama_api.web import PREFIXO_WEB
from panorama_api.web import routes as web_routes
from tests.unit.conftest import (
    FakeRepository,
    competidor_row,
    concentracao_row,
    history_row,
    indicator_row,
    market_row,
    municipio_row,
    school_row,
    share_row,
)

ANOS = (2021, 2022, 2023, 2024, 2025)
INICIO = "/"
BUSCA = f"{PREFIXO_WEB}/"
METODOLOGIA = f"{PREFIXO_WEB}/metodologia"
MUNICIPIO = "3106200"
MERCADO = f"{PREFIXO_WEB}/mercados/{MUNICIPIO}"
ESCOLA = f"{PREFIXO_WEB}/escolas/31000001"
TITULO_INICIO = (
    "Panorama Escola — inteligência de mercado educacional em Minas Gerais"
)


def _settings(*, anos: str = ",".join(str(ano) for ano in ANOS)) -> Settings:
    return Settings(
        bq_project="panorama-escola-staging",
        bq_dataset="panorama_serving",
        bq_location="us-central1",
        max_bytes_billed=256 * 1024 * 1024,
        validate_schema_on_startup=False,
        contract_version="mvp-3",
        data_version="dev",
        app_anos_disponiveis=anos,
    )


@pytest.fixture
def entrada_repo() -> FakeRepository:
    """Repositório fake com uma escola, uma série e um mercado completo."""
    return FakeRepository(
        municipios=[municipio_row()],
        schools=[school_row()],
        history=[history_row(nu_ano_censo=ano) for ano in ANOS],
        indicators=[indicator_row(nu_ano_censo=2025)],
        competidores=[competidor_row(nu_ano_censo=2025)],
        markets=[market_row(nu_ano_censo=ano, etapa="bas") for ano in ANOS],
        share=[share_row(nu_ano_censo=ano) for ano in ANOS],
    )


@pytest.fixture
def cliente(entrada_repo: FakeRepository) -> TestClient:
    app = create_app(settings=_settings(), repository=entrada_repo)
    with TestClient(app) as test_client:
        yield test_client


def _limpar_cache_de_paginas(cliente: TestClient) -> None:
    """Esvazia o LRU das páginas `/app` (a chave não inclui o repositório)."""
    pilha = cliente.app.middleware_stack
    while pilha is not None:
        if isinstance(pilha, HttpCacheMiddleware) and pilha.prefix == PREFIXO_WEB and pilha.pagina:
            pilha.cache.clear()
            return
        pilha = getattr(pilha, "app", None)
    raise AssertionError("cache de páginas /app não encontrado no stack")


def _get(cliente: TestClient, caminho: str, **kwargs):
    _limpar_cache_de_paginas(cliente)
    return cliente.request("GET", caminho, **kwargs)


# -- A1: a raiz é a página de entrada (landing) ------------------------------


def test_raiz_responde_a_landing_em_html(cliente: TestClient):
    resposta = _get(cliente, INICIO)

    assert resposta.status_code == 200
    assert resposta.headers["content-type"].startswith("text/html")
    # Não é mais redirect: o corpo é a página, não um `Location`.
    assert "location" not in resposta.headers
    html = resposta.text
    # O `h1` do design tem três `span.hero__linha` (máscara do título).
    h1 = re.search(r"<h1\b[^>]*>(.*?)</h1>", html, re.S)
    assert h1 is not None, "h1 ausente em `/`"
    assert re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", h1.group(1))).strip() == (
        "O mercado escolar de Minas, lido por dentro."
    )
    # A busca continua em `/app/`, e é para lá que a landing leva — pelos
    # CTAs do design (card `t_e42049c1`), não mais pelo formulário do hero.
    assert 'href="/app/" data-od-id="hero-cta"' in html
    assert 'href="/app/" data-od-id="capitulo-busca"' in html


def test_raiz_responde_head_com_a_pagina(cliente: TestClient):
    """`curl -I /` (HEAD) recebe 200, não 405.

    O `FastAPI` só deriva `HEAD` de um `GET` que declare `methods` explicitamente;
    a rota da landing declara `GET` e `HEAD` justamente para isso.
    """
    resposta = cliente.request("HEAD", INICIO)

    assert resposta.status_code == 200
    assert resposta.headers["content-type"].startswith("text/html")


def test_raiz_nao_entra_no_openapi(cliente: TestClient):
    """A raiz é entrada do sistema, não parte do contrato `/v1`."""
    schema = cliente.get("/openapi.json").json()

    assert INICIO not in schema["paths"]
    assert not [caminho for caminho in schema["paths"] if caminho.startswith(PREFIXO_WEB)]


def test_raiz_tem_o_titulo_da_landing(cliente: TestClient):
    html = _get(cliente, INICIO).text

    titulo = re.search(r"<title>(.*?)</title>", html, re.DOTALL)
    assert titulo is not None
    assert titulo.group(1) == TITULO_INICIO


def test_raiz_usa_o_shell_do_design_com_um_unico_h1_e_landmarks(cliente: TestClient):
    """A landing usa a navbar `.lnav` e o rodapé `.rodape` do protótipo.

    Card `t_e42049c1` (Regra Zero): o shell do app (`header.topo`,
    `div.envoltorio` agrupando topo + main, macro `rodape_final`) fica nas
    outras telas — em `/` o `base.html` cede o bloco `pagina` ao design.
    """
    html = _get(cliente, INICIO).text

    assert html.count("<h1") == 1
    assert '<header class="lnav" id="nav"' in html
    assert '<body class="land">' in html
    assert '<main class="envoltorio" id="conteudo"' in html
    assert '<footer class="rodape">' in html
    assert '<header class="topo">' not in html
    assert '<div class="envoltorio">' not in html
    assert "rodape-final" not in html


def test_raiz_sai_comprimida_com_gzip(cliente: TestClient):
    """`/` entra no gzip do front; o `/v1` continua sem compressão."""
    resposta = _get(cliente, INICIO, headers={"Accept-Encoding": "gzip"})

    assert resposta.status_code == 200
    # `TestClient` descomprime o corpo; o header prova que houve compressão.
    assert resposta.headers.get("content-encoding") == "gzip"


def test_raiz_tem_etag_e_cache_privado_com_304(cliente: TestClient):
    primeira = _get(cliente, INICIO)

    assert primeira.status_code == 200
    assert primeira.headers["cache-control"] == "private, no-cache"
    etag = primeira.headers["etag"]

    # Revalidação responde 304 antes do handler (sem re-renderizar a página).
    segunda = cliente.get(INICIO, headers={"If-None-Match": etag})

    assert segunda.status_code == 304
    assert segunda.headers["etag"] == etag


def test_erro_inesperado_na_raiz_vira_pagina_html(
    entrada_repo: FakeRepository, monkeypatch: pytest.MonkeyPatch
):
    """Erro em `/` é página HTML do front, nunca `application/problem+json`."""
    app = create_app(settings=_settings(), repository=entrada_repo)
    ambiente = web_routes.templates()
    render_original = ambiente.TemplateResponse

    def _render_quebrado(request: Request, nome: str, *args, **kwargs):  # type: ignore[no-untyped-def]
        # A landing estoura ao renderizar; `erro.html` continua funcionando — é
        # isso que prova a conversão do erro inesperado em página HTML.
        if nome == "inicio.html":
            raise RuntimeError("boom na landing")
        return render_original(request, nome, *args, **kwargs)

    monkeypatch.setattr(ambiente, "TemplateResponse", _render_quebrado)

    with TestClient(app, raise_server_exceptions=False) as test_client:
        resposta = test_client.request(
            "GET", INICIO, headers={"Accept-Encoding": "identity"}
        )

    assert resposta.status_code == 500
    assert resposta.headers["content-type"].startswith("text/html")
    assert "application/problem+json" not in resposta.headers["content-type"]
    assert "erro interno" in resposta.text.lower()
    assert "boom na landing" not in resposta.text


def test_raiz_consulta_no_maximo_4_vezes_o_recorte_fixo(entrada_repo: FakeRepository):
    """A landing consulta o repositório — no máximo 4 vezes por render.

    Card `t_e06e1ad5` + série da prancha (card `t_cd53cdc1`): GET e HEAD
    compartilham o cache em processo (por `DATA_VERSION`), então os dois
    juntos não passam de 4 consultas (3 do recorte fixo — BH, maior ano,
    etapa padrão — e o histórico da escola em destaque). O fixture traz o
    histórico do destaque para o render ser completo e cacheável (parcial
    com destaque e sem série não cacheia e recalcula no render seguinte).
    """
    repo = FakeRepository(
        municipios=[municipio_row()],
        markets=[market_row(nu_ano_censo=2025, etapa="bas")],
        concentracao=[concentracao_row(nu_ano_censo=2025, etapa="bas")],
        share=[share_row(nu_ano_censo=2025)],
        history=[history_row(nu_ano_censo=ano) for ano in ANOS],
    )
    app = create_app(settings=_settings(), repository=repo)
    with TestClient(app) as test_client:
        test_client.request("GET", INICIO)
        test_client.request("HEAD", INICIO)

    chamadas = repo.chamadas_de_dados()
    assert 1 <= len(chamadas) <= 4, repo.calls
    assert {nome for nome, _ in chamadas} <= {
        "get_market_share",
        "get_market",
        "get_concentracao",
        "get_school_history",
    }, repo.calls
    # O snapshot de publicação (`meta_publicacao`) é lido no máximo uma vez por
    # app/TTL — não é custo do render (card t_a47b53c7).
    assert [nome for nome, _ in repo.calls].count("get_meta_publicacao") <= 1


def test_health_continua_json_intacto(cliente: TestClient):
    resposta = cliente.get("/health")

    assert resposta.status_code == 200
    assert resposta.headers["content-type"].startswith("application/json")


# -- A2/A3: bloco de orientação e "Recorte da busca" -------------------------


def test_busca_sem_consulta_orienta_sobre_o_produto(cliente: TestClient):
    html = _get(cliente, BUSCA).text

    # Card V2: o bloco "O que é o Panorama Escola" saiu da busca; a orientação
    # de produto mora na landing e no rodapé final, que ainda declara o recorte
    # (Minas Gerais) e a fonte (INEP). O `h1` é o literal do protótipo (V6-P4).
    assert "<h1>Busca de escolas na rede privada</h1>" in html
    assert "Minas Gerais" in html
    assert "INEP" in html
    # Os alvos do formulário continuam no lugar, para os fluxos que os usam:
    # a combobox do protótipo (`input#co_municipio`) e a ilha de municípios.
    assert 'id="form-busca"' in html
    assert 'id="co_municipio"' in html
    assert 'id="dados-municipios"' in html


def test_busca_sem_consulta_lista_o_recorte_com_uma_consulta(
    cliente: TestClient, entrada_repo: FakeRepository
):
    """Card V6-P4: a abertura lista o recorte (1 consulta), sem pré-busca."""
    html = _get(cliente, BUSCA).text

    chamadas = [n for n, _ in entrada_repo.chamadas_de_dados()]
    assert chamadas == ["list_escolas_recorte"]
    assert "Nenhuma escola listada ainda" not in html
    assert "Recorte da busca" not in html


def test_busca_com_consulta_volta_a_mostrar_o_recorte(cliente: TestClient):
    html = _get(cliente, BUSCA, params={"co_municipio": MUNICIPIO}).text

    # Card V2: o recorte da consulta virou a lista `rodape-meta` abaixo da
    # tabela; desde o V6-P4 ela é o `dl#meta-busca` do protótipo.
    assert '<dl class="rodape-meta" id="meta-busca">' in html
    assert "Ano de referência" in html
    assert "Recorte da busca" not in html


def test_mercado_usa_os_anos_do_setting_nao_um_literal(entrada_repo: FakeRepository):
    """Dois settings diferentes → cada seletor anuncia o próprio recorte.

    Card V2: a busca deixou de listar os anos publicados (a orientação saiu);
    o seletor de ano do mercado é quem lê `APP_ANOS_DISPONIVEIS`.
    """
    app = create_app(settings=_settings(anos="2024,2025"), repository=entrada_repo)
    with TestClient(app) as cliente:
        html = _get(cliente, MERCADO).text

    assert "2024" in html and "2025" in html
    assert "2021" not in html


# -- A5: logo e B7: aria-current --------------------------------------------


def test_logo_do_topo_e_link_para_a_entrada(cliente: TestClient):
    """O logo volta para a landing `/`, não direto para a busca (A5)."""
    for caminho in (INICIO, BUSCA, METODOLOGIA):
        html = _get(cliente, caminho).text

        # Card V1 + protótipo V3-S0: a marca é sinal `PE` (decorativo) + nome
        # + subtítulo; o link continua apontando para a entrada.
        assert '<a class="marca" href="/">' in html
        assert '<span class="marca__sinal" aria-hidden="true">PE</span>' in html
        assert '<span class="marca__nome">Panorama Escola</span>' in html
        assert '<span class="marca__sub">Inteligência de mercado · MG</span>' in html


def test_aria_current_marca_a_tela_ativa(cliente: TestClient):
    """Um item — e só um — recebe `aria-current` em cada página (spec §2.1)."""
    busca = _get(cliente, BUSCA).text
    metodologia = _get(cliente, METODOLOGIA).text

    # A busca é a tela de nível 1 "Escolas": `page` no link da área.
    assert '<a href="/app/" aria-current="page">Escolas</a>' in busca
    assert busca.count('aria-current="page"') == 1
    # Metodologia é link simples: o item ativo é o `<a>` da navbar.
    assert f'<a href="{METODOLOGIA}" aria-current="page">Metodologia</a>' in metodologia
    assert metodologia.count('aria-current="page"') == 1
    # Os itens não ativos não marcam nada (nem `page`, nem `true`).
    assert '<a href="/app/mercados/" aria-current' not in busca
    assert '<a href="/app/mercados/" aria-current' not in metodologia
    assert '<a href="/app/" aria-current' not in metodologia
    assert 'aria-current="true"' not in busca
    assert 'aria-current="true"' not in metodologia
    # Redes virou link com o índice (`V7-D R3`) e só marca `aria-current`
    # onde é a tela: a busca e a metodologia não são a tela de Redes.
    assert '<a href="/app/redes/">Redes</a>' in busca
    assert '<a href="/app/redes/">Redes</a>' in metodologia
    assert re.search(r'<[^>]*aria-current[^>]*>Redes<', busca) is None
    assert re.search(r'<[^>]*aria-current[^>]*>Redes<', metodologia) is None


# -- B7: trilha com último item sem link --------------------------------------


def _trilha(html: str) -> str:
    achado = re.search(r'<p class="trilha">.*?</p>', html, re.S)
    assert achado is not None, "trilha da página ausente"
    return achado.group(0)


def test_escola_tem_trilha_com_links_e_ultimo_item_sem_link(cliente: TestClient):
    html = _get(cliente, ESCOLA).text

    # Protótipo V3-S0: `p.trilha`, sem `nav`/`ol` e sem `aria-label`.
    assert 'aria-label="breadcrumb"' not in html
    assert '<nav class="breadcrumb"' not in html
    assert '<ol class="breadcrumb"' not in html
    trilha = _trilha(html)
    assert f'href="{MERCADO}"' in trilha
    assert f'href="{BUSCA}"' in trilha
    # O último item é a tela atual: `span`, nunca link.
    assert re.search(r"<span>[^<]+</span>\s*</p>", trilha) is not None
    assert re.search(r"</a>\s*</p>", trilha) is None


def test_mercado_tem_trilha_para_a_busca_com_ultimo_item_sem_link(cliente: TestClient):
    html = _get(cliente, MERCADO).text

    assert 'aria-label="breadcrumb"' not in html
    trilha = _trilha(html)
    assert f'href="{BUSCA}"' in trilha
    assert re.search(r"<span>[^<]+</span>\s*</p>", trilha) is not None
    assert re.search(r"</a>\s*</p>", trilha) is None


# -- D3: título do mercado ---------------------------------------------------


def test_titulo_do_mercado_traz_o_municipio(cliente: TestClient):
    html = _get(cliente, MERCADO).text

    titulo = re.search(r"<title>(.*?)</title>", html, re.DOTALL)
    assert titulo is not None
    # O nome vem da resposta (`Market.no_municipio`), com a caixa que a base
    # usar — o fixture devolve `BELO HORIZONTE`, o BigQuery real devolve
    # `Belo Horizonte`. O contrato é o nome estar no título, não a caixa.
    assert "belo horizonte" in titulo.group(1).lower()


def test_titulo_do_mercado_sem_nome_cai_no_codigo(cliente: TestClient, entrada_repo):
    # `no_municipio` vem da `dim_geografia`; sem nome publicado, o código IBGE
    # é a única identificação disponível para a aba.
    entrada_repo.municipios = [municipio_row(no_municipio=None)]

    html = _get(cliente, MERCADO).text

    titulo = re.search(r"<title>(.*?)</title>", html, re.DOTALL)
    assert titulo is not None
    assert MUNICIPIO in titulo.group(1)
