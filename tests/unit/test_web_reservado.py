"""Painel "Espaço reservado — ENEM e POF" e auditoria literal final (V9-E6).

Cobre o HTML renderizado de verdade (``TestClient`` + ``FakeRepository``, sem
rede/BigQuery) contra os critérios binários do card:

* ordem: ``section#reservado-v7e`` depois de ``#cadastro`` e antes do ranking,
  total de 10 ``<h2>`` na ordem do protótipo;
* markup literal do protótipo 15/12 (``panorama-escola-escola.html:224-242``):
  ``section.painel.painel--reservado#reservado-v7e``, ``#titulo-reservado``,
  ``div.slots-reservados``, 2 ``article.slot-reservado`` com
  ``aria-labelledby`` em ``#slot-enem``/``#slot-pof``, selo
  ``Reservado · V7-E``, ``h3`` e os parágrafos literais, ``div.nota-metodo``;
* nenhum dado no slot: sem ``<table>``, ``<td>``, ``<ul>``, ``<li>``,
  ``span.estado``, ``span.flag``; os únicos números são as constantes do texto
  do protótipo (``V7-E``, ``N ≥ 10``, coberturas ``2024–2025``, ``2017–2018``);
* nenhuma consulta nova: privada ativa = 7 leituras, pública/inativa = 5,
  ``get_school`` nunca, 304 zero; o slot aparece nos três casos;
* auditoria literal final: 10 painéis com strings do protótipo (títulos,
  ``caption``s, legendas, ``notas-de-método`` e ``div.definicao``), subnav
  literal de 6 itens na ordem sem âncora morta, exceção nomeada do link
  "Comparar com outra escola" (V6-P3);
* a11y/proibições: ids únicos, ``aria-labelledby`` para ids existentes, sem
  ``style=``, sem ``<script>`` inline (só a ilha JSON da série), sem
  ``None``/``nan``, sem vocabulário proibido;
* peso: HTML ≤ 51.200 B.
"""

from __future__ import annotations

import html as html_std
import re

import pytest

from tests.unit.conftest import (
    competidor_row,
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
    "Espaço reservado — ENEM e POF",
    "Ranking municipal por matrícula",
]

#: Markup literal da seção reservada (`panorama-escola-escola.html:224-242`),
#: com espaços normalizados para comparar contra o HTML renderizado.
SECAO_RESERVADA_LITERAL = (
    '<section class="painel painel--reservado" id="reservado-v7e" '
    'aria-labelledby="titulo-reservado"> '
    '<div class="painel__cabecalho"> '
    '<h2 id="titulo-reservado">Espaço reservado — ENEM e POF</h2> '
    '<p class="painel__nota">A posição e o formato destes dois blocos dependem '
    "da decisão do V7-E; por isso ficam reservados aqui, sem números, para "
    "troca direta quando a decisão sair.</p> </div> "
    '<div class="slots-reservados"> '
    '<article class="slot-reservado" aria-labelledby="slot-enem"> '
    '<p class="slot-reservado__selo">Reservado · V7-E</p> '
    '<h3 id="slot-enem">ENEM por escola</h3> '
    "<p>Média dos participantes da escola por área e redação, com piso de N ≥ "
    "10 participantes e ausência explícita (sem dado) abaixo do piso. "
    "Cobertura 2024–2025; fora do contrato de serving hoje.</p> </article> "
    '<article class="slot-reservado" aria-labelledby="slot-pof"> '
    '<p class="slot-reservado__selo">Reservado · V7-E</p> '
    '<h3 id="slot-pof">Razão educação/renda — POF</h3> '
    "<p>Despesa média mensal familiar com Educação dividida pelo rendimento "
    "total e variação patrimonial, por classe de rendimento (edição 2024–2025 "
    "e série 2017–2018). É contexto municipal, não da escola — a leitura "
    "precisa dessa ressalva.</p> </article> "
    "</div> "
    '<div class="nota-metodo"><strong>Enquanto a decisão não sai:</strong> '
    "nenhum valor é exibido nestes espaços; o protótipo não inventa números "
    "para eles.</div> </section>"
)

#: Strings literais do protótipo por painel (não só título): `caption`s,
#: legendas, `p.painel__nota`, `div.nota-metodo` e `div.definicao`.
LITERAIS_POR_PAINEL = {
    "serie": (
        '<h2 id="titulo-serie">Série de matrículas</h2>',
        '<p class="legenda">',
        "<span><i></i>matrícula em educação básica</span>",
        "<span>eixo Y em matrículas</span>",
        "<caption>Série completa — equivalente textual do gráfico</caption>",
        "Educação básica, todos os anos publicados do Censo. Passe o cursor "
        "sobre a linha para ler cada ano; a tabela abaixo repete os mesmos "
        "números.",
    ),
    "oferta": (
        '<h2 id="titulo-oferta">Oferta por etapa</h2>',
        "Três grupos distintos: o total oficial, as etapas que somam e as "
        "modalidades que não somam.",
        "<strong>Como ler:</strong> <em>Desconhecido</em> significa que o "
        "Censo não informou a oferta — não é o mesmo que “não oferta”. "
        "Educação profissional é subconjunto do ensino médio e educação "
        "especial é modalidade transversal: nenhuma das duas soma ao total.",
    ),
    "concorrencia": (
        '<h2 id="titulo-posicao">Posição no município</h2>',
        "Sempre municipal e no mesmo ano censitário dos indicadores.",
        "<strong>Concorrência</strong> = escolas privadas ativas no mesmo "
        "município e ano. O ranking de share usa a matrícula de educação "
        "básica do ano de referência.",
    ),
    "rendimento": (
        '<h2 id="titulo-rendimento">Rendimento</h2>',
        "Percentual por ano — aprovação, reprovação e abandono. Em largura "
        "total e com as sete colunas do produto; as colunas são ordenáveis.",
        "<caption>Indicador de rendimento por ano</caption>",
        "<strong>Proxy de retenção líquida (não é taxa de evasão):</strong>",
        "“Abandono” é a taxa oficial do INEP (tx_aband) e não é sinônimo de "
        "evasão do sistema.",
    ),
    "eficiencia": (
        '<h2 id="titulo-eficiencia">Eficiência por etapa</h2>',
        "ATU (alunos/turma), HAD (horas-aula diárias) e DSU (% docentes com "
        "superior) são os valores oficiais do INEP; a razão alunos/docente é "
        "própria do projeto (por vínculo). Presença dos indicadores no Censo "
        "antes dos valores.",
        "<caption>Indicadores de eficiência no ano de referência</caption>",
        '<ul class="legenda-estados" aria-label="Legenda dos estados de '
        'ausência">',
        "valor publicado",
        "ausência na fonte (missing)",
        "escola não oferta a etapa (0 ÷ 0)",
        "denominador 0 com numerador maior que 0",
        "matrícula da etapa menor que 10",
        "<strong>Como ler:</strong> a razão alunos/docente da educação básica "
        "é exata; a de cada etapa é uma <em>aproximação</em> (o docente que "
        "leciona em várias etapas é contado em cada uma).",
        "Os quatro estados de ausência são exclusivos e seguem a ordem sem "
        "dado → não se aplica → inconsistente → abaixo do porte; nenhum deles "
        "vira zero.",
    ),
    "mudancas": (
        '<h2 id="titulo-mudancas">Mudanças ao longo do tempo</h2>',
        "Seis atributos cadastrais comparados com o ano anterior exato "
        "(flg_nome_mudou, flg_municipio_mudou, flg_mantenedora_mudou, "
        "flg_categoria_mudou, flg_situacao_mudou, flg_oferta_mudou).",
        "<caption>Mudança de atributo em relação ao ano anterior — "
        "tri-estado: mudou, não mudou, sem comparação</caption>",
        '<ul class="legenda-estados" aria-label="Legenda das flags de '
        'mudança">',
        "o atributo mudou neste ano",
        "comparado e igual ao ano anterior",
        "sem comparação possível (não é “não mudou”)",
        "<strong>Como ler:</strong> <em>sem base</em> (null) significa que "
        "não houve comparação — primeiro ano da série, retorno após lacuna ou "
        "oferta desconhecida em um dos dois anos;",
    ),
    "localizacao": (
        '<h2 id="titulo-localizacao">Localização</h2>',
        "Endereço e coordenada de origem (rota /location) com precisão e "
        "qualidade do geocode.",
        "<strong>Decisão de produto:</strong> o mapa embutido fica de fora — "
        "a seção não carrega tiles, script nem domínio externo de mapa, então "
        "não exige mudança de CSP e não depende de disponibilidade de "
        "terceiros.",
    ),
    "cadastro": (
        '<h2 id="titulo-cadastro">Detalhe cadastral</h2>',
        "As 31 colunas de <code>dim_escola</code> que a API detalha, "
        "agrupadas por leitura.",
        "<strong>Auditoria:</strong> nome e município já aparecem no "
        "cabeçalho e na trilha; os nove flags <code>of_*</code> repetem o "
        "bloco Oferta por etapa;",
    ),
    "reservado-v7e": (
        '<h2 id="titulo-reservado">Espaço reservado — ENEM e POF</h2>',
        "Reservado · V7-E",
        '<h3 id="slot-enem">ENEM por escola</h3>',
        '<h3 id="slot-pof">Razão educação/renda — POF</h3>',
        "<strong>Enquanto a decisão não sai:</strong> nenhum valor é exibido "
        "nestes espaços; o protótipo não inventa números para eles.",
    ),
    "ranking": (
        '<h2 id="titulo-ranking">Ranking municipal por matrícula</h2>',
        "Escolas privadas ativas de BELO HORIZONTE. A escola desta ficha está "
        "destacada.",
    ),
}

SUBNAV_LITERAL = (
    '<a href="#resumo" aria-current="page">Visão geral</a>',
    '<a href="#eficiencia">Eficiência</a>',
    '<a href="#mudancas">Mudanças</a>',
    '<a href="#localizacao">Localização</a>',
    '<a href="#cadastro">Cadastro</a>',
    '<a href="/app/mercados/3106200" class="subnav__saida">'
    "Mercado de BELO HORIZONTE →</a>",
)

TERMOS_PROIBIDOS = ("raio", "próximos", "proximos", "na região", "na regiao")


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


def _ficha(
    client,
    repository,
    *,
    dependencia: str = "4",
    situacao: str = "1",
    detalhe=None,
    **overrides,
) -> str:
    repository.schools = [detalhe if detalhe is not None else school_row(**overrides)]
    repository.history = [
        history_row(
            nu_ano_censo=2025,
            tp_dependencia=dependencia,
            tp_situacao_funcionamento=situacao,
        )
    ]
    repository.evolution = [evolution_row()]
    if dependencia == "4" and situacao == "1":
        repository.indicators = [indicator_row()]
        repository.competidores = [competidor_row()]
    repository.locations = [location_row()]
    return _html(client.get(ESCOLA))


def _secao_reservada(html: str) -> str:
    inicio = html.index('<section class="painel painel--reservado" id="reservado-v7e"')
    return html[inicio : html.index("</section>", inicio) + len("</section>")]


def _normalizar(markup: str) -> str:
    return " ".join(markup.split())


def _texto(fragmento: str) -> str:
    return html_std.unescape(re.sub(r"<[^>]+>", "", fragmento)).strip()


# -- ordem e markup literal ----------------------------------------------------


def test_reservado_vem_depois_de_cadastro_e_antes_do_ranking(client, repository):
    html = _ficha(client, repository)

    posicoes = {
        chave: html.index(f'id="{chave}"')
        for chave in ("cadastro", "reservado-v7e", "titulo-ranking")
    }
    assert (
        posicoes["cadastro"]
        < posicoes["reservado-v7e"]
        < posicoes["titulo-ranking"]
    )

    h2 = [
        _texto(texto)
        for texto in re.findall(r"<h2[^>]*>(.*?)</h2>", html, flags=re.S)
    ]
    assert h2 == H2_NA_ORDEM
    assert len(h2) == 10


def test_markup_literal_do_slot_reservado(client, repository):
    html = _ficha(client, repository)
    secao = _secao_reservada(html)

    assert _normalizar(secao) == SECAO_RESERVADA_LITERAL
    assert 'id="reservado-v7e" aria-labelledby="titulo-reservado"' in secao
    assert secao.count('<article class="slot-reservado"') == 2
    assert secao.count('<p class="slot-reservado__selo">Reservado · V7-E</p>') == 2
    assert 'aria-labelledby="slot-enem"' in secao
    assert 'aria-labelledby="slot-pof"' in secao
    assert '<div class="nota-metodo">' in secao


def test_slot_nao_tem_dado_nem_numero_de_indicador(client, repository):
    secao = _secao_reservada(_ficha(client, repository))

    for proibido in ("<table", "<td", "<ul", "<li", 'class="estado"', 'class="flag"'):
        assert proibido not in secao, proibido
    # Os únicos números da seção são as constantes do texto literal:
    # V7-E, N ≥ 10, coberturas 2024–2025 e 2017–2018.
    assert set(re.findall(r"\d+", _texto(secao))) == {
        "7",
        "10",
        "2024",
        "2025",
        "2017",
        "2018",
    }


# -- consultas -----------------------------------------------------------------


def test_privada_ativa_mantem_sete_leituras_e_slot_sem_consulta(client, repository):
    html = _ficha(client, repository)

    assert _leituras(repository) == [
        "get_school_history",
        "get_school_indicators",
        "get_school_competidores",
        "get_school_etapa_razao",
        "get_school_evolution",
        "school_exists",
        "get_school_location",
        "get_school_detail",
    ]
    assert "get_school" not in _leituras(repository)
    assert _secao_reservada(html)


@pytest.mark.parametrize(
    ("dependencia", "situacao"),
    [("3", "1"), ("4", "2")],
)
def test_publica_e_inativa_mantem_cinco_leituras_e_slot_sem_consulta(
    client, repository, dependencia, situacao
):
    html = _ficha(client, repository, dependencia=dependencia, situacao=situacao)

    assert _leituras(repository) == [
        "get_school_history",
        "get_school_evolution",
        "school_exists",
        "get_school_location",
        "get_school_detail",
    ]
    assert "get_school" not in _leituras(repository)
    assert _secao_reservada(html)


def test_304_nao_consulta_repositorio(client, repository):
    html = _ficha(client, repository)
    assert "reservado-v7e" in html
    etag = client.get(ESCOLA).headers["etag"]

    repository.calls.clear()
    segunda = client.get(ESCOLA, headers={"If-None-Match": etag})

    assert segunda.status_code == 304
    assert repository.calls == []


# -- auditoria literal final ---------------------------------------------------


def test_literais_dos_dez_paineis_vem_do_prototipo(client, repository):
    html = _normalizar(_ficha(client, repository))

    for painel, trechos in LITERAIS_POR_PAINEL.items():
        for trecho in trechos:
            assert _normalizar(trecho) in html, f"{painel}: {trecho!r}"


def test_subnav_final_literal_na_ordem_e_sem_ancora_morta(client, repository):
    html = _ficha(client, repository)
    subnav = re.search(r'<nav class="subnav".*?</nav>', html, flags=re.S)
    assert subnav is not None
    texto = subnav.group(0)

    assert texto.count("<a ") == 6
    posicoes = [texto.index(ancora) for ancora in SUBNAV_LITERAL]
    assert posicoes == sorted(posicoes), posicoes
    for ancora in SUBNAV_LITERAL:
        assert ancora in texto
    for href in re.findall(r'href="(#[^"]+)"', texto):
        assert f'id="{href[1:]}"' in html, f"âncora morta: {href}"


def test_excecao_nomeada_do_comparar_no_resumo(client, repository):
    html = _ficha(client, repository)
    resumo = re.search(r'<section id="resumo".*?</section>', html, flags=re.S)
    assert resumo is not None
    assert (
        '<a class="botao botao--secundario" '
        'href="/app/comparar?escolas=31000001">Comparar com outra escola</a>'
    ) in resumo.group(0)


# -- a11y, proibições e peso ---------------------------------------------------


def test_auditoria_ids_unicos_aria_e_proibicoes(client, repository):
    html = _ficha(client, repository)

    ids = re.findall(r'\bid="([^"]+)"', html)
    assert len(ids) == len(set(ids)), [i for i in ids if ids.count(i) > 1]
    for alvo in re.findall(r'aria-labelledby="([^"]+)"', html):
        assert alvo in ids, f"aria-labelledby sem destino: {alvo}"
    assert "style=" not in html
    # Só a ilha JSON da série e o JS externo de `static/app.js`; nenhum
    # `<script>` de JavaScript inline.
    assert re.findall(
        r'<script(?![^>]*(?:src=|type="application/json"))', html
    ) == []
    assert "None" not in html
    assert not re.search(r"\bnan\b", html, flags=re.I)
    assert "evasão" not in _texto(_secao_reservada(html)).lower()
    for termo in TERMOS_PROIBIDOS:
        assert termo not in html.lower(), termo


def test_html_da_ficha_com_reservado_cabe_em_51_200_bytes(client, repository):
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
    repository.locations = [location_row()]

    resposta = client.get(ESCOLA, headers={"Accept-Encoding": "identity"})

    assert resposta.status_code == 200
    assert len(resposta.content) <= 51_200, f"{len(resposta.content)} B"
