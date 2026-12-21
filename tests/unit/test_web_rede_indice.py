"""Índice de redes `/app/redes/` (`V7-D R3` — `v7-d-redes.md` §9, PR-4(a)).

Testes herméticos (repositório fake, sem rede/BigQuery): o desenho aprovado no
PR-4(a) (título, h1, tela-sub, trilha "Redes", subnav "Seções das redes",
`section#indice-redes`, `table#tabela-redes[data-ordenavel]` de 6 colunas,
`caption` com o ano, `div.nota-metodo`, `dl#meta-redes`), a contagem e a ordem
do dado (273 `tr` em 2025 na lista estadual, 71 com `?municipio=3106200`,
`mat_rede DESC NULLS LAST, id_entidade ASC`), o custo (1 consulta em cada uma,
0 nas validações/404/304), `NULL ≠ 0`, `ETag`/LRU e o `?municipio=` de
entrada (link "ver todas as redes →", sem seletor novo).

A fixture espelha a medição de 17/12 (`v7-d-redes.md` §1): 273 redes com mais
de uma unidade em 2025; 71 com mais de uma unidade em BH (`3106200`) e 9
redes com uma única unidade em BH (ficam fora do filtro pelo `HAVING`); uma
rede sem matrícula publicada (`mat_rede` nulo, último lugar). As linhas do
fake têm o grão de `mart_market_share` (rede × município) e o fake agrega como
o SQL (`SUM`, `COUNT(DISTINCT)`, `HAVING > 1`).
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from panorama_api.config import Settings
from panorama_api.main import create_app
from tests.unit.conftest import FakeRepository

REDES = "/app/redes/"
RAIZ = "10000001"
MUNICIPIO_BH = "3106200"
CAMINHO_BH = f"/app/redes/mantenedora/{RAIZ}?recorte=estado"

#: Caminho que continua 404 de endereço: o modo grupo só existe na R4.
GRUPO_FAKE = "/app/redes/grupo/07500000"

#: Municípios de MG (código IBGE real) para as redes fora de BH.
MUNICIPIOS_OUTROS = (
    "3100104",
    "3100203",
    "3100302",
    "3100401",
    "3100500",
    "3100609",
)

#: Métodos que o índice NUNCA pode chamar (`v7-d-redes.md` §7: 1 consulta).
PROIBIDAS = frozenset(
    {
        "get_mantenedora",
        "get_mantenedora_share",
        "get_market",
        "get_market_share",
        "get_municipio",
        "get_rede_serie",
        "get_rede_unidades",
        "get_school_history",
        "get_school_indicators",
        "get_indice_municipios",
    }
)

#: Teto de peso do índice com a lista representativa (273 redes, 2025).
#:
#: Medido no `TestClient` com a fixture de 273 linhas: **100 233 B** brutos
#: (a estimativa do §6 era ~120 KB; a fixture filtrada de BH, 71 linhas, mede
#: 29 549 B). O teto fica em **112 KB (114 688 B)**, ~14% de folga sobre o
#: medido, sem paginação: as 273 linhas SSR entram na página.
TETO_HTML_BYTES = 112 * 1024

DIRETORIO_WEB = Path(__file__).resolve().parents[2] / "src" / "panorama_api" / "web"
TEMPLATE = DIRETORIO_WEB / "templates" / "redes_indice.html"


def _settings(**overrides) -> Settings:
    base = dict(
        bq_project="panorama-escola-staging",
        bq_dataset="panorama_serving",
        bq_location="us-central1",
        max_bytes_billed=256 * 1024 * 1024,
        validate_schema_on_startup=False,
        contract_version="mvp-5",
        data_version="dev",
        app_anos_disponiveis="2021,2022,2023,2024,2025",
    )
    base.update(overrides)
    return Settings(**base)


def _linha(
    id_entidade: str,
    co_municipio: str,
    n_unidades: int,
    mat_entidade: float | None,
    razao_social: str | None = None,
) -> dict:
    """Linha de `mart_market_share` + `razao_social` do `LEFT JOIN` (2025)."""
    return {
        "nu_ano_censo": 2025,
        "etapa": "bas",
        "entidade_tipo": "mantenedora",
        "id_entidade": id_entidade,
        "co_municipio": co_municipio,
        "n_unidades": n_unidades,
        "mat_entidade": mat_entidade,
        "razao_social": razao_social,
    }


def fixture_redes(n_redes: int = 273, n_bh: int = 71) -> list[dict]:
    """`n_redes` redes com mais de uma unidade; `n_bh` delas em BH.

    - redes `0..n_bh-1`: pelo menos 2 unidades em BH (entram no filtro de BH);
      a cada 5, uma unidade extra em outro município (n_mun=2 no estado);
    - redes `n_bh..`: mais de uma unidade fora de BH; as 9 primeiras têm 1
      unidade em BH (não entram no filtro de BH: `HAVING SUM(n_unidades) > 1`
      vale sobre a agregação do município);
    - a última rede tem as matrículas das unidades nulas → `mat_rede` NULL,
      último lugar (`NULLS LAST`).
    """
    linhas: list[dict] = []
    for i in range(n_redes):
        id_entidade = f"{10000001 + i:08d}"
        if i < n_bh:
            linhas.append(
                _linha(
                    id_entidade,
                    MUNICIPIO_BH,
                    2 + (i % 4),
                    float(23217 - i * 80),
                )
            )
            if i % 5 == 0:
                linhas.append(
                    _linha(
                        id_entidade,
                        MUNICIPIOS_OUTROS[i % len(MUNICIPIOS_OUTROS)],
                        1,
                        float(500 + i),
                    )
                )
        elif i == n_redes - 1:
            linhas.append(_linha(id_entidade, MUNICIPIOS_OUTROS[0], 2, None))
        else:
            linhas.append(
                _linha(
                    id_entidade,
                    MUNICIPIOS_OUTROS[i % len(MUNICIPIOS_OUTROS)],
                    2 + (i % 3),
                    float(13000 - i * 30),
                )
            )
            if i < n_bh + 9:
                linhas.append(_linha(id_entidade, MUNICIPIO_BH, 1, float(100 + i)))
    return linhas


@pytest.fixture
def cliente_redes():
    repo = FakeRepository(redes_indice=fixture_redes())
    app = create_app(settings=_settings(), repository=repo)
    with TestClient(app) as cliente:
        yield cliente, repo


def _html(cliente: TestClient, caminho: str = REDES, **kwargs) -> str:
    resposta = cliente.get(caminho, **kwargs)
    assert resposta.status_code == 200, resposta.text[:600]
    assert resposta.headers["content-type"].startswith("text/html")
    return resposta.text


def _tbody(html: str) -> str:
    corpo = re.search(r'<tbody id="corpo-redes">(.*?)</tbody>', html, re.S)
    assert corpo is not None, "sem tbody#corpo-redes no HTML"
    return corpo.group(1)


def _linhas_tbody(corpo: str) -> list[str]:
    linhas = re.findall(r"<tr>(.*?)</tr>", corpo, re.S)
    assert len(linhas) == corpo.count("<tr>")
    return linhas


def _matriculas(linhas: list[str]) -> list[str]:
    """`data-valor` (bruto) da coluna Matrícula — 3º `td.num.metrica` da linha."""
    return [
        re.findall(r'<td class="num metrica" data-valor="([^"]*)"', linha)[2]
        for linha in linhas
    ]


def _chamadas(repo: FakeRepository) -> list[str]:
    nomes = [nome for nome, _kw in repo.chamadas_de_dados()]
    for nome in nomes:
        assert nome not in PROIBIDAS, nome
    return nomes


def _sem_cache(resposta) -> None:
    assert "etag" not in resposta.headers
    assert resposta.headers.get("cache-control") == "no-store"


def _limpar_cache_de_paginas(cliente: TestClient) -> None:
    from panorama_api.core.http_cache import HttpCacheMiddleware
    from panorama_api.web import PREFIXO_WEB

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


# -- 200: 1 consulta, 273 tr e 6 th na lista estadual --------------------------


def test_200_estadual_uma_consulta_273_linhas_e_seis_th(cliente_redes):
    cliente, repo = cliente_redes
    html = _html(cliente)

    corpo = _tbody(html)
    linhas = _linhas_tbody(corpo)
    assert len(linhas) == 273
    assert html.count("<th ") == 6
    assert _chamadas(repo) == ["get_redes_indice"]
    assert repo.chamadas_de_dados() == [
        ("get_redes_indice", {"ano": 2025, "co_municipio": None})
    ]


def test_ordem_inicial_mat_rede_desc_com_nulls_last(cliente_redes):
    cliente, _repo = cliente_redes
    corpo = _tbody(_html(cliente))
    linhas = _linhas_tbody(corpo)

    matriculas = _matriculas(linhas)
    com_valor = [float(valor) for valor in matriculas if valor]
    assert com_valor == sorted(com_valor, reverse=True)
    # Maior matrícula primeiro (23.717: 23217 de BH + 500 de outra unidade).
    assert matriculas[0] == "23717.0"
    assert ">23.717<" in linhas[0]
    # `NULLS LAST`: a rede sem matrícula publicada fecha a lista.
    assert matriculas[-1] == ""
    assert len(matriculas) == 273
    assert sum(1 for valor in matriculas if valor) == 272
    assert 'title="sem matrícula publicada"' in linhas[-1]

    # Desempate/posição e link: só a coluna Ficha linka (V4-d).
    assert '<td class="num sec">1.</td>' in linhas[0]
    assert '<td data-valor="Rede CNPJ 10.000.001">Rede CNPJ 10.000.001</td>' in linhas[0]
    assert f'<a class="acao-tabela" href="{CAMINHO_BH}">Ver perfil →</a>' in linhas[0]
    assert '<td class="num sec">273.</td>' in linhas[-1]
    # A linha 1 só tem UM link (na coluna Ficha): o rótulo da rede é texto.
    assert linhas[0].count("<a ") == 1


def test_cabecalho_ordenavel_do_ssr_com_botoes_e_setas(cliente_redes):
    """`th.ordenavel` + `button` + `span` literal e `aria-sort` na matrícula."""
    cliente, _repo = cliente_redes
    html = _html(cliente)
    cabeca = html.split("<thead>")[1].split("</thead>")[0]

    esperados = [
        '<th class="num" scope="col">#</th>',
        '<th class="ordenavel" data-campo="rede" data-tipo="texto" scope="col">'
        '<button type="button">Rede <span aria-hidden="true">↑</span></button></th>',
        '<th class="ordenavel num" data-campo="unidades" data-tipo="numero" scope="col">'
        '<button type="button">Unidades <span aria-hidden="true">↑</span></button></th>',
        '<th class="ordenavel num" data-campo="municipios" data-tipo="numero" scope="col">'
        '<button type="button">Municípios <span aria-hidden="true">↑</span></button></th>',
        '<th class="ordenavel num" data-campo="matricula" data-tipo="numero" '
        'aria-sort="descending" scope="col">'
        '<button type="button">Matrícula <span aria-hidden="true">↓</span></button></th>',
        '<th scope="col">Ficha</th>',
    ]
    posicao = 0
    for th in esperados:
        assert th in cabeca, th
        proxima = cabeca.index(th, posicao)
        assert proxima >= posicao
        posicao = proxima
    assert cabeca.count('<button type="button">') == 4
    assert cabeca.count('<span aria-hidden="true">↑</span>') == 3
    assert cabeca.count('<span aria-hidden="true">↓</span>') == 1
    assert cabeca.count('aria-sort="descending"') == 1

    # Sem JS os botões são estáticos e o HTML já traz ordem e links prontos.
    corpo = _tbody(html)
    assert len(_linhas_tbody(corpo)) == 273


# -- `?municipio=`: 71 linhas em BH, mesmo custo (1 consulta) ------------------


def test_filtro_municipio_bh_71_linhas_mesmo_custo_uma_consulta(cliente_redes):
    cliente, repo = cliente_redes
    html = _html(cliente, params={"municipio": MUNICIPIO_BH})

    corpo = _tbody(html)
    linhas = _linhas_tbody(corpo)
    assert len(linhas) == 71
    assert _chamadas(repo) == ["get_redes_indice"]
    assert repo.chamadas_de_dados() == [
        ("get_redes_indice", {"ano": 2025, "co_municipio": MUNICIPIO_BH})
    ]
    # As 9 redes com uma única unidade em BH ficam fora (`HAVING > 1` sobre a
    # agregação do município), mesmo com o `id_entidade` delas no estado.
    ids = re.findall(r'/app/redes/mantenedora/(\d{8})\?recorte=estado', corpo)
    assert len(ids) == 71
    assert ids[0] == RAIZ
    assert "10000072" not in ids  # i=71: só 1 unidade em BH

    # h1/tela-sub/nota ganham "em {município}"; a nota ganha a volta ao índice.
    assert "<h1>Redes de Minas Gerais em Belo Horizonte</h1>" in html
    assert "<title>Redes de Minas Gerais em Belo Horizonte — Panorama Escola</title>" in html
    assert (
        "Mantenedoras com mais de uma unidade em Belo Horizonte no ano de "
        "referência: unidades, municípios e matrícula somada. O índice serve "
        "para decidir qual rede abrir."
    ) in html
    assert (
        "Redes com mais de uma unidade ativa em Belo Horizonte no ano de "
        "referência, ordenadas por matrícula somada."
    ) in html
    assert (
        '<a class="acao-tabela" href="/app/redes/">ver todas as redes →</a>'
        in html
    )
    # Nenhum texto do recorte estadual sobrou no topo/painel (o `em Minas
    # Gerais` do `<meta name="description">` do head não conta).
    assert "em Minas Gerais no ano de referência" not in html
    # Universo é o do recorte filtrado; sem seletor de município novo.
    assert "<dt>Universo</dt><dd>71 redes com mais de uma unidade</dd>" in html
    assert "<select" not in html
    # Ordem: mesma regra (matrícula desc), agora sobre a agregação de BH.
    matriculas = _matriculas(linhas)
    assert matriculas[0] == "23217.0"
    assert ">23.217<" in linhas[0]
    assert html.count("<a class=\"acao-tabela\" href=\"/app/redes/mantenedora/") == 71


@pytest.mark.parametrize("municipio", ["abc", "31062", "3506200", "310620a", "31062000", ""])
def test_municipio_invalido_e_422_sem_consulta(cliente_redes, municipio):
    cliente, repo = cliente_redes
    repo.calls.clear()
    resposta = cliente.get(REDES, params={"municipio": municipio})

    assert resposta.status_code == 422
    assert resposta.headers["content-type"].startswith("text/html")
    assert "PARAMETRO_INVALIDO" in resposta.text
    assert 'href="/app/redes/"' in resposta.text
    assert "Ver todas as redes" in resposta.text
    _sem_cache(resposta)
    assert repo.chamadas_de_dados() == []


# -- 404 de endereço no modo grupo e cache -------------------------------------


def test_grupo_continua_404_de_endereco_sem_consulta(cliente_redes):
    cliente, repo = cliente_redes
    repo.calls.clear()
    resposta = cliente.get(GRUPO_FAKE)

    assert resposta.status_code == 404
    assert resposta.headers["content-type"].startswith("text/html")
    assert "Página não encontrada" in resposta.text
    assert "recorte de Minas Gerais" not in resposta.text
    _sem_cache(resposta)
    assert repo.chamadas_de_dados() == []


def test_200_tem_etag_lru_e_if_none_match_304_com_zero_chamada(cliente_redes):
    cliente, repo = cliente_redes
    primeira = cliente.get(REDES)

    assert primeira.status_code == 200
    etag = primeira.headers.get("etag")
    assert etag
    assert len(repo.chamadas_de_dados()) == 1
    assert primeira.headers.get("cache-control") == "private, no-cache"

    # LRU das páginas: a mesma URL não volta ao repositório.
    repo.calls.clear()
    segunda = cliente.get(REDES)
    assert segunda.status_code == 200
    assert repo.chamadas_de_dados() == []

    # Revalidação condicional: 304 sem tocar no repositório.
    terceira = cliente.get(REDES, headers={"If-None-Match": etag})
    assert terceira.status_code == 304
    assert repo.chamadas_de_dados() == []

    # 404/422 continuam fora do cache (e sem ETag).
    _limpar_cache_de_paginas(cliente)
    invalido = cliente.get(REDES, params={"municipio": "abc"})
    assert invalido.status_code == 422
    _sem_cache(invalido)
    grupo = cliente.get(GRUPO_FAKE)
    assert grupo.status_code == 404
    _sem_cache(grupo)


# -- DOM do desenho proposto (PR-4(a)) -----------------------------------------


def test_dom_do_desenho_proposto(cliente_redes):
    cliente, _repo = cliente_redes
    html = _html(cliente)

    # Identidade da página estadual.
    assert "<title>Redes de Minas Gerais — Panorama Escola</title>" in html
    assert "<h1>Redes de Minas Gerais</h1>" in html
    # Trilha do índice é `Redes`, sem ancestral.
    assert '<p class="trilha"><span>Redes</span></p>' in html
    assert (
        '<p class="tela-sub">\n'
        "      Mantenedoras com mais de uma unidade em Minas Gerais no ano de "
        "referência: unidades, municípios e matrícula somada. O índice serve "
        "para decidir qual rede abrir.\n"
        "    </p>"
    ) in html
    # Subnav: índice (page), busca e a saída para mercados.
    assert '<nav class="subnav" aria-label="Seções das redes">' in html
    assert '<a href="#indice-redes" aria-current="page">Índice de redes</a>' in html
    assert '<a href="/app/">Buscar escolas</a>' in html
    assert (
        '<a href="/app/mercados/" class="subnav__saida">Mercados municipais →</a>'
        in html
    )
    # Painel e tabela.
    assert (
        '<section class="painel" id="indice-redes" aria-labelledby="titulo-redes">'
        in html
    )
    assert '<h2 id="titulo-redes">Redes por matrícula</h2>' in html
    assert (
        "Redes com mais de uma unidade ativa em Minas Gerais no ano de "
        "referência, ordenadas por matrícula somada."
    ) in html
    assert '<table class="tabela" id="tabela-redes" data-ordenavel>' in html
    assert (
        "<caption>Redes com mais de uma unidade em Minas Gerais — ano de "
        "referência 2025</caption>"
    ) in html
    assert "ver todas as redes" not in html
    # `nota-metodo` e `meta-redes`.
    assert (
        "<strong>Como ler:</strong> uma rede é um CNPJ raiz com mais de uma "
        "escola privada ativa no ano. O nome é a razão social da mantenedora na "
        "Receita Federal (dados abertos do CNPJ, competência do arquivo "
        "publicado); quando o nome não é recuperado, a rede aparece pelo rótulo "
        "do Censo (<code>Rede CNPJ …</code>) como fallback. Matrícula somada "
        "das unidades ativas da rede no ano."
    ) in html
    meta = re.search(r'<dl class="rodape-meta" id="meta-redes">(.*?)</dl>', html, re.S)
    assert meta is not None
    assert "<dt>Ano de referência</dt><dd>2025</dd>" in meta.group(1)
    assert (
        "<dt>Universo</dt><dd>273 redes com mais de uma unidade</dd>"
        in meta.group(1)
    )
    assert "<dt>Fonte</dt><dd>Censo Escolar (INEP)</dd>" in meta.group(1)
    # Rodapé único do shell e zero estilo inline (CSP `style-src 'self'`).
    assert '<footer class="rodape">' in html
    assert "style=" not in html
    # Nada de mock nem de coluna inventada.
    assert "recorte de demonstração" not in html
    assert "quatorze" not in html


#: Nome real da mantenedora SESI (Receita Federal, serving `mvp-7`).
NOME_SESI = (
    "SERVICO SOCIAL DA INDUSTRIA, DEPARTAMENTO REGIONAL DE MINAS GERAIS "
    "(SESI / DRMG)"
)


def test_indice_mostra_razao_social_e_cai_no_rotulo_do_censo_quando_null():
    """Rede com nome na RFB usa o nome; `razao_social` NULL usa `Rede CNPJ`."""
    repo = FakeRepository(
        redes_indice=[
            _linha(
                "10000001",
                MUNICIPIO_BH,
                2,
                1000.0,
                razao_social=NOME_SESI,
            ),
            _linha("10000002", MUNICIPIO_BH, 2, 900.0, razao_social=None),
        ]
    )
    app = create_app(settings=_settings(), repository=repo)
    with TestClient(app) as cliente:
        html = _html(cliente)

    linhas = _linhas_tbody(_tbody(html))
    assert len(linhas) == 2
    assert f'<td data-valor="{NOME_SESI}">{NOME_SESI}</td>' in linhas[0]
    assert "Rede CNPJ 10.000.001" not in linhas[0]
    assert '<td data-valor="Rede CNPJ 10.000.002">Rede CNPJ 10.000.002</td>' in linhas[1]
    assert "Rede CNPJ 10.000.002" in linhas[1]
    # O nome não altera ordem, contagem nem custo: 1 consulta.
    assert _chamadas(repo) == ["get_redes_indice"]
    assert '<td class="num sec">1.</td>' in linhas[0]
    assert '<td class="num sec">2.</td>' in linhas[1]


def test_links_sem_estilo_nenhum_link_cru(cliente_redes):
    from tests.unit.test_web_links_crus import links_crus

    cliente, _repo = cliente_redes
    assert links_crus(_html(cliente)) == []
    assert links_crus(_html(cliente, params={"municipio": MUNICIPIO_BH})) == []


# -- NULL ≠ 0 ------------------------------------------------------------------


def test_null_de_matricula_nunca_vira_zero(cliente_redes):
    cliente, _repo = cliente_redes
    corpo = _tbody(_html(cliente))

    # A rede sem matrícula publicada: `sem dado` com `title`, `data-valor`
    # vazio (o JS manda vazio ao fim nos dois sentidos) — nunca 0.
    assert (
        '<td class="num metrica" data-valor=""><span class="sem-dado" '
        'title="sem matrícula publicada">sem dado</span></td>'
    ) in corpo
    ultima = _linhas_tbody(corpo)[-1]
    assert ">0<" not in ultima
    assert '<span class="sem-dado" title="sem matrícula publicada">sem dado</span>' in ultima

    # `n_unid`/`n_mun`/`mat_rede` formatados (separador de milhar).
    assert '<td class="num metrica" data-valor="23717.0">23.717</td>' in corpo
    assert '<td class="num metrica" data-valor="3">3</td>' in corpo
    assert '<td class="num metrica" data-valor="2">2</td>' in corpo

    # O template tem o mesmo estado "sem dado" com `title` para n_unid/n_mun.
    fonte = TEMPLATE.read_text(encoding="utf-8")
    assert 'title="sem contagem de unidades publicada"' in fonte
    assert 'title="sem contagem de municípios publicada"' in fonte
    assert "motivo_matricula" in fonte


# -- lista vazia e teto de HTML ------------------------------------------------


def test_lista_vazia_responde_200_sem_linhas_e_universo_zero():
    repo = FakeRepository(redes_indice=[])
    with TestClient(create_app(settings=_settings(), repository=repo)) as cliente:
        resposta = cliente.get(REDES)

    assert resposta.status_code == 200
    assert _tbody(resposta.text).strip() == ""
    assert "<dt>Universo</dt><dd>0 redes com mais de uma unidade</dd>" in resposta.text
    assert _chamadas(repo) == ["get_redes_indice"]


def test_indice_representativo_cabe_no_teto_de_html(cliente_redes):
    """273 linhas em 2025: o HTML medido no `TestClient` cabe no teto fixado."""
    cliente, _repo = cliente_redes
    resposta = cliente.get(REDES)
    tamanho = len(resposta.content)

    assert resposta.status_code == 200
    assert tamanho <= TETO_HTML_BYTES, f"{tamanho} B > {TETO_HTML_BYTES} B"
