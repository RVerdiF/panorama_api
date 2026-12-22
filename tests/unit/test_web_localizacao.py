"""Painel "Localização" da ficha (card V9-E4 `t_6ca43b7f`).

Cobre o HTML renderizado de verdade (``TestClient`` + ``FakeRepository``, sem
rede/BigQuery) contra os critérios binários do card:

* ordem: ``#localizacao`` depois de ``#mudancas`` e antes do ranking, com 8
  ``<h2>`` na ordem do protótipo;
* markup literal do protótipo 15/12 (``panorama-escola-escola.html:199-211``):
  ``#localizacao``, ``#titulo-localizacao``, ``div.localizacao``,
  ``#localizacao-dados``, ``#localizacao-acao``, ``div.nota-metodo``, as 8
  linhas do ``<dl>`` e ``dd.cad-dd`` no endereço;
* OpenStreetMap só quando ``is_geolocalizada`` é verdadeiro e latitude e
  longitude estão presentes; sem coordenada, "sem dado de coordenada — não há
  mapa a abrir"; zero ``iframe``/``tile.``/``maps.googleapis``/``<script`` externo;
* ``needs_review`` truthy → ``div.aviso`` com o valor cru; falso → sem aviso;
* ``NULL``/``""``/ausente → ``sem dado`` (nunca ``0``, nunca ``None``);
  precisão do geocode traduzida nos 4 rótulos, desconhecida sai cru;
* consultas: ``localizacao_escola`` chama ``school_location`` (2 leituras:
  ``school_exists`` + ``get_school_location``); privada ativa = 6 leituras;
  pública/inativa = 4; ``get_school`` proibido;
* ``CSP_WEB`` byte-idêntica e nenhum domínio externo fora do link OSM;
* subnav com ``Localização`` → ``#localizacao`` entre Mudanças e o mercado;
* HTML ≤ 51.200 B, sem ``style=``, sem ``None``/``nan`` e sem bloco inventado
  (``geom``/``geocoded_at`` do contrato não aparecem no protótipo).
"""

from __future__ import annotations

import html as html_std
import re

import pytest
from fastapi import FastAPI
from starlette.requests import Request

from panorama_api.web import dados
from panorama_api.web.middleware import CSP_WEB
from tests.unit.conftest import (
    competidor_row,
    enem_row,
    evolution_row,
    history_row,
    indicator_row,
    location_row,
    school_row,
)

ESCOLA = "/app/escolas/31000001"

H2_NA_ORDEM = [
    "Série de matrículas",
    "Oferta por etapa",
    "Posição no município",
    "Rendimento",
    "Eficiência por etapa",
    "Mudanças ao longo do tempo",
    "Localização",
    "Detalhe cadastral",
    "Resultado no ENEM",
    "Ranking municipal por matrícula",
]

ROTULOS_DL = [
    "Endereço de origem (endereco_origem)",
    "Ano do endereço (ano_endereco_origem)",
    "Latitude",
    "Longitude",
    "Precisão do geocode",
    "Confiança (confidence_score)",
    "Geocodificador",
    "Geolocalizada (is_geolocalizada)",
]

SEM_DADO_SPAN = '<span class="sem-dado">sem dado</span>'

#: Política congelada (a seção não muda CSP: link externo é interação, não recurso).
CSP_WEB_CONGELADA = (
    "default-src 'none'; "
    "script-src 'self'; "
    "style-src 'self'; "
    "img-src 'self'; "
    "font-src 'self'; "
    "connect-src 'self'; "
    "form-action 'self'; "
    "base-uri 'none'; "
    "frame-ancestors 'none'; "
    "object-src 'none'"
)


def _html(response, status: int = 200) -> str:
    assert response.status_code == status, response.text[:600]
    assert response.headers["content-type"].startswith("text/html")
    return response.text


def _leituras(repository) -> list[str]:
    return [
        nome
        for nome in repository.methods_called()
        if nome not in ("get_table_columns", "get_meta_publicacao")
    ]


def _secao(html: str) -> str:
    inicio = html.index('<section class="painel" id="localizacao"')
    return html[inicio : html.index("</section>", inicio)]


def _linhas_dl(secao: str) -> list[tuple[str, str, str]]:
    """`(dt, classe do dd, dd)` das linhas do `<dl>` do painel."""
    return re.findall(
        r"<div><dt>(.*?)</dt><dd(?: class=\"([^\"]*)\")?>(.*?)</dd></div>",
        secao,
        flags=re.S,
    )


def _valores_dl(secao: str) -> dict[str, str]:
    return {dt: dd for dt, _classe, dd in _linhas_dl(secao)}


def _ficha(
    client,
    repository,
    *,
    location: dict | None = None,
    dependencia: str = "4",
    situacao: str = "1",
    anos_evolution: tuple[dict, ...] = ({"nu_ano_censo": 2025},),
) -> str:
    repository.schools = [school_row()]
    repository.history = [
        history_row(
            nu_ano_censo=2025,
            tp_dependencia=dependencia,
            tp_situacao_funcionamento=situacao,
        )
    ]
    repository.indicators = [indicator_row()]
    repository.competidores = [competidor_row()]
    if dependencia == "4" and situacao == "1":
        repository.enem = [enem_row(nu_ano_censo=ano) for ano in (2024, 2025)]
    repository.evolution = [evolution_row(**ano) for ano in anos_evolution]
    repository.locations = [] if location is None else [location]
    return _html(client.get(ESCOLA))


def _location(**overrides) -> dict:
    base = dict(geocode_precision="street", confidence_score=0.92, needs_review=0)
    base.update(overrides)
    return location_row(**base)


# -- ordem e markup literal ---------------------------------------------------


def test_localizacao_vem_depois_de_mudancas_e_antes_do_ranking(client, repository):
    html = _ficha(client, repository, location=_location())

    posicoes = {
        chave: html.index(f'id="{chave}"')
        for chave in ("mudancas", "localizacao", "titulo-ranking")
    }
    assert posicoes["mudancas"] < posicoes["localizacao"] < posicoes["titulo-ranking"]

    h2 = [
        html_std.unescape(re.sub(r"<[^>]+>", "", texto)).strip()
        for texto in re.findall(r"<h2[^>]*>(.*?)</h2>", html, flags=re.S)
    ]
    assert h2 == H2_NA_ORDEM


def test_markup_literal_do_prototipo(client, repository):
    secao = _secao(_ficha(client, repository, location=_location()))

    assert 'id="localizacao" aria-labelledby="titulo-localizacao"' in secao
    assert '<h2 id="titulo-localizacao">Localização</h2>' in secao
    assert (
        '<p class="painel__nota">Endereço e coordenada de origem (rota /location) '
        "com precisão e qualidade do geocode.</p>"
    ) in secao
    assert '<div class="localizacao">' in secao
    assert '<div class="grupos-oferta" id="localizacao-dados">' in secao
    assert (
        '<aside class="localizacao__acao" id="localizacao-acao" '
        'aria-label="Ação de mapa">'
    ) in secao
    assert (
        '<p class="grupo-oferta__titulo">Endereço e coordenada '
        "<small>GET /v1/schools/{id}/location</small></p>"
    ) in secao

    linhas = _linhas_dl(secao)
    assert [dt for dt, _classe, _dd in linhas] == ROTULOS_DL
    classes = {dt: classe for dt, classe, _dd in linhas}
    assert classes["Endereço de origem (endereco_origem)"] == "cad-dd"

    assert '<div class="nota-metodo">' in secao
    assert "<strong>Decisão de produto:</strong>" in secao
    assert "o mapa embutido fica de fora" in secao
    assert "não carrega tiles, script nem domínio externo de mapa" in secao
    assert "A consulta é só a <code>/location</code> (custo medido de 15,8 MB" in secao
    assert "<code>is_geolocalizada</code> é verdadeiro" in secao
    assert (
        f'Ausência de coordenada ou de endereço aparece como {SEM_DADO_SPAN}, '
        "nunca como zero."
    ) in secao


# -- OpenStreetMap condicional -------------------------------------------------


def test_geolocalizada_abre_osm_em_outra_aba(client, repository):
    secao = _secao(_ficha(client, repository, location=_location()))

    url_esperada = (
        "https://www.openstreetmap.org/?mlat=-19.9167&amp;mlon=-43.9345"
        "#map=16/-19.9167/-43.9345"
    )
    assert (
        f'<a class="botao botao--secundario" href="{url_esperada}" '
        'target="_blank" rel="noopener noreferrer">Abrir no OpenStreetMap ↗</a>'
    ) in secao
    assert '<p class="localizacao__rotulo">Coordenada de origem</p>' in secao
    assert '<p class="localizacao__coord mono">-19.9167, -43.9345</p>' in secao
    assert (
        '<p class="localizacao__nota">O mapa não é embutido: nenhum tile ou '
        "domínio externo de mapa é carregado nesta tela.</p>"
    ) in secao
    assert "de coordenada — não há mapa a abrir" not in secao


def test_sem_coordenada_nao_tem_osm_e_explica_sem_dado(client, repository):
    secao = _secao(
        _ficha(
            client,
            repository,
            location=_location(latitude=None, longitude=None),
        )
    )

    assert "openstreetmap.org" not in secao
    assert "Abrir no OpenStreetMap" not in secao
    assert '<p class="localizacao__rotulo">Mapa</p>' in secao
    assert (
        '<p class="localizacao__nota"><span class="sem-dado">sem dado</span> '
        "de coordenada — não há mapa a abrir.</p>"
    ) in secao
    valores = _valores_dl(secao)
    assert valores["Latitude"] == SEM_DADO_SPAN
    assert valores["Longitude"] == SEM_DADO_SPAN
    assert valores["Geolocalizada (is_geolocalizada)"] == SEM_DADO_SPAN


def test_escola_sem_linha_geo_mostra_secao_sem_dado(client, repository):
    """`/location` 404 (escola sem linha em MG) → seção com ``#localizacao`` e sem dado."""
    secao = _secao(_ficha(client, repository, location=None))

    assert '<h2 id="titulo-localizacao">Localização</h2>' in secao
    assert "openstreetmap.org" not in secao
    for dt in ROTULOS_DL:
        assert _valores_dl(secao)[dt] == SEM_DADO_SPAN, dt


def test_zero_iframe_tile_script_externo_ou_dominio_de_mapa(client, repository):
    html = _ficha(client, repository, location=_location())
    secao = _secao(html)

    assert "<iframe" not in html.lower()
    assert "<img" not in secao
    assert "tile." not in html.lower()
    assert "maps.googleapis" not in html.lower()
    assert not re.search(r"<script[^>]+src=\"https?://", html)
    assert not re.search(r"<link[^>]+href=\"https?://", html)

    # Único domínio externo em href é o OSM (e somente quando geolocalizada).
    externos = re.findall(r'(?:src|href)="(https?://[^"]*)"', html)
    assert externos == [
        "https://www.openstreetmap.org/?mlat=-19.9167&amp;mlon=-43.9345"
        "#map=16/-19.9167/-43.9345"
    ]
    assert not re.search(r'(?:src|srcset)="https?://', html)


def test_sem_geolocalizada_o_html_nao_tem_dominio_externo(client, repository):
    html = _ficha(
        client,
        repository,
        location=_location(latitude=None, longitude=None),
    )
    assert "openstreetmap.org" not in html
    assert re.findall(r'(?:src|href)="(https?://[^"]*)"', html) == []
    assert "tile." not in html.lower()
    assert "maps.googleapis" not in html.lower()
    assert "<iframe" not in html.lower()


# -- needs_review --------------------------------------------------------------


def test_needs_review_truthy_mostra_aviso_com_valor_cru(client, repository):
    secao = _secao(
        _ficha(
            client,
            repository,
            location=_location(needs_review=1, latitude=None, longitude=None),
        )
    )

    assert '<div class="aviso">' in secao
    assert (
        '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" '
        'stroke-width="1.8" aria-hidden="true"><path d="M12 3 2.5 20h19L12 3z"/>'
        '<path d="M12 9v5"/><circle cx="12" cy="16.5" r="1" fill="currentColor" '
        'stroke="none"/></svg>'
    ) in secao
    assert (
        "<p>Coordenada marcada para revisão (needs_review = 1): ausente, fora "
        "dos limites ou confiança abaixo de 0,7.</p></div>"
    ) in secao
    assert "sem dado</span> de coordenada — não há mapa a abrir." in secao


@pytest.mark.parametrize("needs_review", [0, None])
def test_needs_review_falso_ou_nulo_nao_mostra_aviso(client, repository, needs_review):
    secao = _secao(
        _ficha(client, repository, location=_location(needs_review=needs_review))
    )

    assert '<div class="aviso">' not in secao
    assert "marcada para revisão" not in secao


# -- NULL / "" / ausente -------------------------------------------------------


def test_campos_nulos_viram_sem_dado_nunca_zero_nem_none(client, repository):
    secao = _secao(
        _ficha(
            client,
            repository,
            location=location_row(
                endereco_origem=None,
                ano_endereco_origem=None,
                latitude=None,
                longitude=None,
                geocoder=None,
                geocode_precision=None,
                confidence_score=None,
                geocoded_at=None,
                needs_review=None,
            ),
        )
    )

    valores = _valores_dl(secao)
    for dt in ROTULOS_DL:
        assert valores[dt] == SEM_DADO_SPAN, dt

    assert "None" not in secao
    assert "nan" not in secao.lower()
    assert "<dd>0</dd>" not in secao
    assert "openstreetmap.org" not in secao


def test_string_vazia_tambem_vira_sem_dado(client, repository):
    secao = _secao(
        _ficha(
            client,
            repository,
            location=_location(
                endereco_origem="",
                geocoder="",
                geocode_precision="",
            ),
        )
    )

    valores = _valores_dl(secao)
    assert valores["Endereço de origem (endereco_origem)"] == SEM_DADO_SPAN
    assert valores["Geocodificador"] == SEM_DADO_SPAN
    assert valores["Precisão do geocode"] == SEM_DADO_SPAN


@pytest.mark.parametrize(
    ("codigo", "rotulo"),
    [
        ("house", "endereço (casa)"),
        ("street", "logradouro"),
        ("locality", "localidade"),
        ("city", "município"),
        ("quarteirao", "quarteirao"),
    ],
)
def test_precisao_do_geocode_traduzida_e_desconhecida_sai_cru(
    client, repository, codigo, rotulo
):
    secao = _secao(
        _ficha(client, repository, location=_location(geocode_precision=codigo))
    )

    assert _valores_dl(secao)["Precisão do geocode"] == rotulo


def test_confianca_com_duas_casas_e_virgula_decimal(client, repository):
    secao = _secao(
        _ficha(client, repository, location=_location(confidence_score=0.5))
    )

    assert _valores_dl(secao)["Confiança (confidence_score)"] == "0,50"


def test_geom_e_geocoded_at_nao_inventam_bloco(client, repository):
    secao = _secao(_ficha(client, repository, location=_location()))

    assert "geom" not in secao
    assert "geocoded_at" not in secao


def test_endereco_e_geocoder_escapados(client, repository):
    secao = _secao(
        _ficha(
            client,
            repository,
            location=_location(endereco_origem="RUA <A> & B", geocoder="a\"b"),
        )
    )

    valores = _valores_dl(secao)
    assert valores["Endereço de origem (endereco_origem)"] == "RUA &lt;A&gt; &amp; B"
    assert valores["Geocodificador"] == "a&#34;b"


# -- consultas -----------------------------------------------------------------


def test_privada_ativa_faz_seis_leituras_com_location_uma_vez(client, repository):
    _ficha(client, repository, location=_location())

    leituras = _leituras(repository)
    assert leituras == [
        "get_school_history",
        "get_school_indicators",
        "get_school_competidores",
        "get_school_etapa_razao",
        "get_school_evolution",
        "school_exists",
        "get_school_location",
        "get_school_detail",
        "get_school_enem",
    ]
    assert leituras.count("school_exists") == 1
    assert leituras.count("get_school_location") == 1
    assert "get_school" not in leituras


@pytest.mark.parametrize(
    ("dependencia", "situacao"),
    [("3", "1"), ("4", "2")],
)
def test_publica_e_inativa_fazem_quatro_leituras(
    client, repository, dependencia, situacao
):
    _ficha(
        client,
        repository,
        location=_location(),
        dependencia=dependencia,
        situacao=situacao,
    )

    leituras = _leituras(repository)
    assert leituras == [
        "get_school_history",
        "get_school_evolution",
        "school_exists",
        "get_school_location",
        "get_school_detail",
    ]
    assert "get_school" not in leituras


def _request(app: FastAPI) -> Request:
    return Request(
        {
            "type": "http",
            "app": app,
            "method": "GET",
            "scheme": "http",
            "path": "/app/",
            "root_path": "",
            "query_string": b"",
            "headers": [],
            "server": ("testserver", 80),
            "client": ("testclient", 50000),
        }
    )


def test_localizacao_escola_espelha_o_v1_com_duas_leituras(client, repository):
    """A fachada e `GET /v1/schools/{id}/location` devolvem o mesmo envelope."""
    repository.schools = [school_row()]
    repository.locations = [_location()]

    do_v1 = client.get("/v1/schools/31000001/location")
    assert do_v1.status_code == 200
    repository.calls.clear()

    da_fachada = dados.localizacao_escola(
        _request(client.app), co_entidade="31000001"
    ).model_dump(mode="json")

    assert da_fachada == do_v1.json()
    assert _leituras(repository) == ["school_exists", "get_school_location"]


# -- CSP -----------------------------------------------------------------------


def test_csp_web_byte_identica_e_sem_dominio_externo(client, repository):
    resposta = client.get(ESCOLA)

    assert CSP_WEB == CSP_WEB_CONGELADA
    assert resposta.headers["content-security-policy"] == CSP_WEB_CONGELADA


# -- subnav --------------------------------------------------------------------


def test_subnav_tem_localizacao_entre_mudancas_e_mercado(client, repository):
    html = _ficha(client, repository, location=_location())
    subnav = re.search(r'<nav class="subnav".*?</nav>', html, flags=re.S)
    assert subnav is not None
    texto = subnav.group(0)

    assert '<a href="#localizacao">Localização</a>' in texto
    assert 'href="#localizacao" aria-current' not in texto
    ordem = [
        texto.index(f'href="{ancora}"')
        for ancora in ("#resumo", "#eficiencia", "#mudancas", "#localizacao")
    ]
    assert ordem == sorted(ordem), ordem
    assert texto.index('href="#localizacao"') < texto.index('href="/app/mercados/')
    assert 'id="localizacao"' in html


# -- peso e proibições ---------------------------------------------------------


def test_html_da_ficha_com_localizacao_cabe_em_51_200_bytes(client, repository):
    repository.schools = [school_row()]
    repository.history = [
        history_row(
            nu_ano_censo=ano,
            tp_dependencia="4",
            tp_situacao_funcionamento="1",
        )
        for ano in range(2020, 2026)
    ]
    repository.indicators = [indicator_row()]
    repository.competidores = [competidor_row()]
    repository.evolution = [
        evolution_row(
            nu_ano_censo=ano,
            flg_nome_mudou=ano % 2 == 0,
            flg_municipio_mudou=False,
            flg_mantenedora_mudou=None if ano == 2020 else ano == 2023,
            flg_categoria_mudou=False,
            flg_situacao_mudou=False,
            flg_oferta_mudou=None if ano == 2025 else False,
        )
        for ano in range(2020, 2026)
    ]
    repository.locations = [_location()]

    resposta = client.get(ESCOLA, headers={"Accept-Encoding": "identity"})

    assert resposta.status_code == 200
    assert len(resposta.content) <= 51_200, f"{len(resposta.content)} B"


def test_localizacao_sem_style_sem_none_nem_nan(client, repository):
    html = _ficha(client, repository, location=_location())
    secao = _secao(html)

    assert "style=" not in html
    assert "None" not in html
    assert "nan" not in secao.lower()
