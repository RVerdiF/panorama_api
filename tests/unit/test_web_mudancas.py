"""Painel "Mudanças ao longo do tempo" da ficha (card V9-E3 `t_683c6c98`).

Cobre o HTML renderizado de verdade (``TestClient`` + ``FakeRepository``, sem
rede/BigQuery) contra os critérios binários do card:

* ordem: ``#mudancas`` depois de ``#eficiencia`` e antes do ranking, com 7
  ``<h2>`` na ordem do protótipo;
* markup literal do protótipo 15/12 (``panorama-escola-escola.html:167-197``);
* flags tri-estado prontas da API: ``true → mudou ●``, ``false → igual ○``,
  ``null → sem base —`` com ``title`` — inclusive as 6 no mesmo ano;
* ``null`` nunca vira ``false``/``igual`` e ``flg_oferta_mudou`` não é
  recalculado a partir do histórico (regra 2024→2025 vem da API);
* consultas: ``get_school_evolution`` 1× por render; privada ativa = 6
  leituras; pública/inativa = 4; ``get_school`` proibido;
* 404 de ``/evolution`` → seção "sem dado" explicada; 503 → página inteira
  503; 304 sem consulta;
* subnav com ``Mudanças`` → ``#mudancas``;
* HTML ≤ 51.200 B, avisos de ``meta.avisos`` traduzidos no rodapé e
  proibições (sem ``style=``, ``None``, ``nan`` nem ``evasão``).
"""

from __future__ import annotations

import html as html_std
import re

import pytest

from panorama_api.core.errors import UpstreamUnavailable
from panorama_api.web.conteudo import MOTIVO_SEM_EVOLUCAO
from tests.unit.conftest import (
    competidor_row,
    enem_row,
    evolution_row,
    history_row,
    indicator_row,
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

TITULO_SEM_BASE = (
    "sem baseline: primeiro ano da série, retorno após lacuna ou oferta "
    "desconhecida em um dos anos"
)

SPAN_MUDOU = (
    '<span class="flag" data-estado="mudou">'
    '<span class="flag__marca" aria-hidden="true">●</span>mudou</span>'
)
SPAN_IGUAL = (
    '<span class="flag" data-estado="igual">'
    '<span class="flag__marca" aria-hidden="true">○</span>igual</span>'
)
SPAN_SEM_BASE = (
    f'<span class="flag" data-estado="sem-base" title="{TITULO_SEM_BASE}">'
    '<span class="flag__marca" aria-hidden="true">—</span>sem base</span>'
)
FLAGS = (
    "flg_nome_mudou",
    "flg_mantenedora_mudou",
    "flg_situacao_mudou",
    "flg_categoria_mudou",
    "flg_municipio_mudou",
    "flg_oferta_mudou",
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
    inicio = html.index('<section class="painel" id="mudancas"')
    return html[inicio : html.index("</section>", inicio)]


def _linha(secao: str, ano: int) -> str:
    achado = re.search(
        rf'<tr>\s*<th scope="row">{ano}</th>(.*?)</tr>', secao, flags=re.S
    )
    assert achado is not None, f"linha ausente no painel de mudanças: {ano}"
    return achado.group(0)


def _flags_da_linha(linha: str) -> list[str]:
    return re.findall(r"<td>(.*?)</td>", linha, flags=re.S)


def _ficha(
    client,
    repository,
    *,
    anos: tuple[dict, ...] = (
        {"nu_ano_censo": 2024},
        {
            "nu_ano_censo": 2025,
            "flg_nome_mudou": True,
            "flg_municipio_mudou": False,
            "flg_mantenedora_mudou": True,
            "flg_categoria_mudou": False,
            "flg_situacao_mudou": None,
            "flg_oferta_mudou": None,
        },
    ),
    dependencia: str = "4",
    situacao: str = "1",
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
    repository.evolution = [evolution_row(**ano) for ano in anos]
    return _html(client.get(ESCOLA))


# -- ordem e markup literal ---------------------------------------------------


def test_mudancas_vem_depois_de_eficiencia_e_antes_do_ranking(client, repository):
    html = _ficha(client, repository)

    posicoes = {
        chave: html.index(f'id="{chave}"')
        for chave in ("eficiencia", "mudancas", "titulo-ranking")
    }
    assert posicoes["eficiencia"] < posicoes["mudancas"] < posicoes["titulo-ranking"]

    h2 = [
        html_std.unescape(re.sub(r"<[^>]+>", "", texto)).strip()
        for texto in re.findall(r"<h2[^>]*>(.*?)</h2>", html, flags=re.S)
    ]
    assert h2 == H2_NA_ORDEM


def test_markup_literal_do_prototipo(client, repository):
    html = _ficha(client, repository)
    secao = _secao(html)

    assert 'id="mudancas" aria-labelledby="titulo-mudancas"' in secao
    assert '<h2 id="titulo-mudancas">Mudanças ao longo do tempo</h2>' in secao
    assert (
        '<p class="painel__nota">Seis atributos cadastrais comparados com o ano '
        "anterior exato (flg_nome_mudou, flg_municipio_mudou, "
        "flg_mantenedora_mudou, flg_categoria_mudou, flg_situacao_mudou, "
        "flg_oferta_mudou).</p>"
    ) in secao
    assert (
        '<div class="tabela-rolagem" role="region" '
        'aria-label="Mudanças ao longo do tempo (tabela com rolagem)" tabindex="0">'
    ) in secao
    assert '<table class="tabela tabela--mudancas">' in secao
    assert (
        "<caption>Mudança de atributo em relação ao ano anterior — tri-estado: "
        "mudou, não mudou, sem comparação</caption>"
    ) in secao
    assert secao.count('<th scope="col"') == 7
    for cabecalho in (
        '<th scope="col">Ano</th>',
        '<th scope="col">Nome</th>',
        '<th scope="col">Município</th>',
        '<th scope="col">Mantenedora</th>',
        '<th scope="col">Categoria</th>',
        '<th scope="col">Situação</th>',
        '<th scope="col">Oferta</th>',
    ):
        assert cabecalho in secao, cabecalho
    assert '<tbody id="corpo-mudancas">' in secao

    legenda = re.search(
        r'<ul class="legenda-estados" aria-label="Legenda das flags de mudança">'
        r"(.*?)</ul>",
        secao,
        flags=re.S,
    )
    assert legenda is not None
    assert legenda.group(1).count("<li>") == 3
    for trecho in (
        '<span class="flag" data-estado="mudou">'
        '<span class="flag__marca" aria-hidden="true">●</span>mudou</span> '
        "o atributo mudou neste ano",
        '<span class="flag" data-estado="igual">'
        '<span class="flag__marca" aria-hidden="true">○</span>igual</span> '
        "comparado e igual ao ano anterior",
        '<span class="flag" data-estado="sem-base">'
        '<span class="flag__marca" aria-hidden="true">—</span>sem base</span> '
        "sem comparação possível (não é “não mudou”)",
    ):
        assert trecho in legenda.group(1), trecho

    assert '<div class="nota-metodo">' in secao
    assert "<strong>Como ler:</strong>" in secao
    assert "primeiro ano da série, retorno após lacuna ou oferta desconhecida" in secao
    assert "A flag de oferta ignora PROF e EJA na transição 2024→2025" in secao
    assert "Em 2025 a oferta desta escola é desconhecida" in secao


# -- tri-estado ----------------------------------------------------------------


def test_tri_estado_true_false_null_no_mesmo_ano(client, repository):
    html = _ficha(client, repository)
    secao = _secao(html)

    celulas_2025 = _flags_da_linha(_linha(secao, 2025))
    assert celulas_2025 == [
        SPAN_MUDOU,  # Nome (true)
        SPAN_IGUAL,  # Município (false)
        SPAN_MUDOU,  # Mantenedora (true)
        SPAN_IGUAL,  # Categoria (false)
        SPAN_SEM_BASE,  # Situação (null)
        SPAN_SEM_BASE,  # Oferta (null)
    ]


def test_primeiro_ano_todas_null_vira_sem_base_nunca_igual(client, repository):
    html = _ficha(client, repository, anos=({"nu_ano_censo": 2020},))
    secao = _secao(html)
    celulas = _flags_da_linha(_linha(secao, 2020))

    assert celulas == [SPAN_SEM_BASE] * 6
    assert all("data-estado=\"igual\"" not in celula for celula in celulas)
    assert all("data-estado=\"mudou\"" not in celula for celula in celulas)


def test_oferta_vem_pronta_da_api_sem_recalcular_no_front(client, repository):
    """A API manda ``null`` (oferta desconhecida em 2024→2025); o front não
    recalcula PROF/EJA nem transforma ``null`` em ``false``."""
    repository.schools = [school_row()]
    repository.history = [
        history_row(
            nu_ano_censo=2024,
            tp_dependencia="4",
            tp_situacao_funcionamento="1",
            of_med=1,
            of_prof=1,
        ),
        history_row(
            nu_ano_censo=2025,
            tp_dependencia="4",
            tp_situacao_funcionamento="1",
            of_med=1,
            of_prof=0,
            is_oferta_desconhecida=True,
        ),
    ]
    repository.indicators = [indicator_row()]
    repository.competidores = [competidor_row()]
    repository.evolution = [
        evolution_row(nu_ano_censo=2024, flg_oferta_mudou=None),
        evolution_row(nu_ano_censo=2025, flg_oferta_mudou=None),
    ]

    secao = _secao(_html(client.get(ESCOLA)))
    for ano in (2024, 2025):
        assert _flags_da_linha(_linha(secao, ano))[5] == SPAN_SEM_BASE


def test_igual_em_2025_vem_da_api_e_nao_do_calculo_de_oferta(client, repository):
    """Quando a API diz ``false``, o front mostra "igual" — não recalcula a
    oferta a partir do histórico (que aqui mudou de PROF entre os anos)."""
    repository.schools = [school_row()]
    repository.history = [
        history_row(
            nu_ano_censo=2024,
            tp_dependencia="4",
            tp_situacao_funcionamento="1",
            of_med=1,
            of_prof=1,
        ),
        history_row(
            nu_ano_censo=2025,
            tp_dependencia="4",
            tp_situacao_funcionamento="1",
            of_med=1,
            of_prof=0,
            is_oferta_desconhecida=True,
        ),
    ]
    repository.indicators = [indicator_row()]
    repository.competidores = [competidor_row()]
    repository.evolution = [
        evolution_row(nu_ano_censo=2024, flg_oferta_mudou=None),
        evolution_row(nu_ano_censo=2025, flg_oferta_mudou=False),
    ]

    secao = _secao(_html(client.get(ESCOLA)))
    assert _flags_da_linha(_linha(secao, 2025))[5] == SPAN_IGUAL


# -- consultas -----------------------------------------------------------------


def test_privada_ativa_faz_seis_leituras_com_evolution_e_location_uma_vez(
    client, repository
):
    _ficha(client, repository)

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
    assert leituras.count("get_school_evolution") == 1
    assert leituras.count("get_school_location") == 1
    assert "get_school" not in leituras


@pytest.mark.parametrize(
    ("dependencia", "situacao"),
    [("3", "1"), ("4", "2")],
)
def test_publica_e_inativa_fazem_duas_leituras(
    client, repository, dependencia, situacao
):
    _ficha(
        client, repository, dependencia=dependencia, situacao=situacao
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


# -- 404 / 503 / 304 -----------------------------------------------------------


def test_404_de_evolution_mostra_sem_dado_explicado(client, repository):
    repository.schools = [school_row()]
    repository.history = [
        history_row(
            nu_ano_censo=2025,
            tp_dependencia="4",
            tp_situacao_funcionamento="1",
        )
    ]
    repository.indicators = [indicator_row()]
    repository.competidores = [competidor_row()]
    repository.evolution = []

    html = _ficha_ou_erro = _html(client.get(ESCOLA))
    secao = _secao(html)

    assert (
        f'<div class="nota-metodo"><p><strong>sem dado</strong> — '
        f"{MOTIVO_SEM_EVOLUCAO}</p></div>"
    ) in secao
    for proibido in (
        "corpo-mudancas",
        "tabela--mudancas",
        "legenda-estados",
        "Mudanças ao longo do tempo (tabela com rolagem)",
    ):
        assert proibido not in secao, proibido
    assert _ficha_ou_erro.lower().startswith("<!doctype html")


def test_503_no_evolution_derruba_a_pagina_inteira(client, repository):
    repository.schools = [school_row()]
    repository.history = [
        history_row(
            nu_ano_censo=2025,
            tp_dependencia="4",
            tp_situacao_funcionamento="1",
        )
    ]
    repository.indicators = [indicator_row()]
    repository.competidores = [competidor_row()]
    repository.evolution = [evolution_row()]
    repository.errors["get_school_evolution"] = UpstreamUnavailable()

    resposta = client.get(ESCOLA)

    assert resposta.status_code == 503
    assert resposta.headers["cache-control"] == "no-store"
    assert resposta.headers["retry-after"] == "300"
    html = _html(resposta, status=503)
    assert "Mudanças ao longo do tempo" not in html


def test_304_nao_consulta_o_repositorio(client, repository):
    _ficha(client, repository)
    primeira = client.get(ESCOLA)
    # A primeira chamada acima foi só para popular o cache; limpa e re-renderiza
    # com o mesmo ETag para provar que o 304 não dispara nenhuma leitura.
    etag = primeira.headers["etag"]
    repository.calls.clear()

    segunda = client.get(ESCOLA, headers={"If-None-Match": etag})

    assert segunda.status_code == 304
    assert repository.calls == []


# -- subnav --------------------------------------------------------------------


def test_subnav_tem_mudancas_entre_eficiencia_e_mercado(client, repository):
    html = _ficha(client, repository)
    subnav = re.search(r'<nav class="subnav".*?</nav>', html, flags=re.S)
    assert subnav is not None
    texto = subnav.group(0)

    assert '<a href="#mudancas">Mudanças</a>' in texto
    assert 'href="#mudancas" aria-current' not in texto
    assert texto.index('href="#eficiencia"') < texto.index('href="#mudancas"')
    assert texto.index('href="#mudancas"') < texto.index('href="/app/mercados/')
    assert 'id="mudancas"' in html


# -- avisos, peso e proibições -------------------------------------------------


def test_avisos_da_evolution_traduzidos_no_rodape(client, repository):
    html = _ficha(
        client,
        repository,
        anos=(
            {"nu_ano_censo": 2024},
            {
                "nu_ano_censo": 2025,
                "n_etapas_metodologia_incomparavel": 2,
                "flg_oferta_mudou": None,
            },
        ),
    )

    assert "METODOLOGIA_INCOMPARAVEL_2025" in html
    assert "Etapas com metodologia não comparável em 2025" in html


def test_html_da_ficha_com_mudancas_cabe_em_55_kb(client, repository):
    # Orçamento da ficha com o bloco ENEM (card `t_0d13e89c`): teto ≤ 55 KB.
    anos = tuple(
        {
            "nu_ano_censo": ano,
            "flg_nome_mudou": ano % 2 == 0,
            "flg_municipio_mudou": False,
            "flg_mantenedora_mudou": None if ano == 2020 else ano == 2023,
            "flg_categoria_mudou": False,
            "flg_situacao_mudou": False,
            "flg_oferta_mudou": None if ano == 2025 else False,
        }
        for ano in range(2020, 2026)
    )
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
    repository.enem = [enem_row(nu_ano_censo=ano) for ano in (2024, 2025)]
    repository.evolution = [evolution_row(**ano) for ano in anos]

    resposta = client.get(ESCOLA, headers={"Accept-Encoding": "identity"})

    assert resposta.status_code == 200
    tamanho = len(resposta.content)
    print(f"Ficha da escola (mudanças + ENEM): {tamanho} B")
    assert tamanho <= 55 * 1024, f"{tamanho} B > {55 * 1024} B"


def test_mudancas_sem_style_sem_none_nan_nem_evasao(client, repository):
    html = _ficha(client, repository)
    secao = _secao(html)

    assert "style=" not in html
    assert "None" not in html
    assert "nan" not in secao.lower()
    assert "evasão" not in secao.lower()
