"""Painel "Resultado no ENEM" da ficha e auditoria literal final (ENEM-3).

Cobre o HTML renderizado de verdade (``TestClient`` + ``FakeRepository``, sem
rede/BigQuery) contra os critérios binários do card `t_0d13e89c`:

* ordem: ``section#enem`` depois de ``#cadastro`` e antes do ranking, total de
  10 ``<h2>`` na ordem do protótipo; ``reservado-v7e`` não existe mais;
* markup literal do protótipo (``panorama-escola-escola.html:224-273``):
  ``h2#titulo-enem``, ``p.painel__nota``, ``table#tabela-enem`` com
  ``caption``/``thead``/``tbody#corpo-enem`` (``th scope="row"`` por ano),
  ``ul.legenda-estados`` (3 itens), ``div.nota-metodo`` (copy exata);
* privada ativa com ensino médio consulta a rota do ENEM **uma vez** (9
  leituras); pública, inativa ou sem EM (inclusive ``of_med`` desconhecido)
  mostra "não se aplica" **sem consultar** a rota;
* estados: valor (1 casa na tela, valor integral no ``title``, ``data-valor``
  numérico), sem participante (``Participantes: 0`` e "sem participante no
  ENEM" — nunca zero), abaixo do piso (N + selo, médias "sem dado" com o
  ``title`` do piso), média de área ``NULL`` com N ≥ 10 ("sem dado" com o
  ``title`` do N de notas), ausência de linha para um ano (não fabrica ano);
* ``data: []`` → "sem dado"; falha da consulta → ``div.aviso`` e ficha 200;
* auditoria literal final: 10 painéis com strings do protótipo (títulos,
  ``caption``s, legendas, ``notas-de-método`` e ``div.definicao``), subnav
  literal de 6 itens na ordem sem âncora morta, exceção nomeada do link
  "Comparar com outra escola" (V6-P3);
* a11y/proibições: ids únicos, ``aria-labelledby`` para ids existentes, sem
  ``style=``, sem ``<script>`` inline (só a ilha JSON da série), sem
  ``None``/``nan``, sem vocabulário proibido;
* peso: HTML ≤ 55 KB (orçamento do card).
"""

from __future__ import annotations

import html as html_std
import re
from pathlib import Path

import pytest

from panorama_api.core.errors import UpstreamUnavailable
from panorama_api.schemas.common import Fonte, Meta
from panorama_api.schemas.enem import EnemResponse
from panorama_api.web.conteudo import AVISO_SECAO_ENEM, MOTIVO_SECAO_ENEM
from panorama_api.web.escola import contexto_enem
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

#: Orçamento de peso da ficha com o bloco ENEM (card `t_0d13e89c`).
TETO_HTML_BYTES = 55 * 1024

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
    "enem": (
        '<section class="painel" id="enem" aria-labelledby="titulo-enem">',
        '<h2 id="titulo-enem">Resultado no ENEM</h2>',
        "Média dos participantes da escola por área, em 2024 e 2025. Só "
        "existe para escolas privadas ativas com ensino médio.",
        "<caption>Média dos participantes do ENEM por área — 2024 e 2025 "
        "(microdados INEP)</caption>",
        '<th scope="col">Ano</th>',
        '<th scope="col" class="num">Participantes</th>',
        '<th scope="col" class="num">Ciências da Natureza</th>',
        '<th scope="col" class="num">Ciências Humanas</th>',
        '<th scope="col" class="num">Linguagens</th>',
        '<th scope="col" class="num">Matemática</th>',
        '<th scope="col" class="num">Redação</th>',
        '<ul class="legenda-estados" aria-label="Legenda dos estados do '
        'ENEM">',
        "menos de 10 notas na área, ou escola sem participante",
        "menos de 10 participantes (não há média publicada)",
        "escola do universo sem participante no ano (não é nota zero)",
        "<strong>Como ler:</strong> média dos <strong>participantes</strong> "
        "do ENEM da escola por área (Ciências da Natureza, Ciências Humanas, "
        "Linguagens, Matemática e Redação), calculada pelo INEP e publicada "
        "só quando há <strong>pelo menos 10 participantes</strong> e "
        "<strong>10 notas na área</strong>.",
        "Escola sem participante aparece como “sem participante”, não como "
        "nota zero.",
        "Fonte: ENEM — INEP, microdados 2024 e 2025.",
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


def _enem_dois_anos() -> list[dict]:
    """2024 (valores do protótipo) + 2025 (default do `enem_row`)."""
    return [
        enem_row(
            nu_ano_censo=2024,
            qt_participantes=319,
            qt_nota_cn=319,
            qt_nota_ch=319,
            qt_nota_lc=319,
            qt_nota_mt=319,
            qt_nota_redacao=319,
            media_cn=668.9,
            media_ch=688.5,
            media_lc=637.8,
            media_mt=797.3,
            media_redacao=890.3,
        ),
        enem_row(nu_ano_censo=2025),
    ]


def _preparar(
    repository,
    *,
    dependencia: str = "4",
    situacao: str = "1",
    of_med: bool | None = True,
    enem: list[dict] | None = None,
) -> None:
    repository.schools = [school_row()]
    repository.history = [
        history_row(
            nu_ano_censo=2025,
            tp_dependencia=dependencia,
            tp_situacao_funcionamento=situacao,
            of_med=of_med,
        )
    ]
    repository.evolution = [evolution_row()]
    if dependencia == "4" and situacao == "1":
        repository.indicators = [indicator_row()]
        repository.competidores = [competidor_row()]
        if of_med is True:
            repository.enem = _enem_dois_anos() if enem is None else enem
    repository.locations = [location_row()]


def _ficha(
    client,
    repository,
    *,
    dependencia: str = "4",
    situacao: str = "1",
    of_med: bool | None = True,
    enem: list[dict] | None = None,
    overrides: dict | None = None,
) -> str:
    _preparar(
        repository,
        dependencia=dependencia,
        situacao=situacao,
        of_med=of_med,
        enem=enem,
    )
    if overrides is not None:
        repository.enem = [enem_row(**overrides)]
    return _html(client.get(ESCOLA))


def _secao_enem(html: str) -> str:
    inicio = html.index('<section class="painel" id="enem"')
    return html[inicio : html.index("</section>", inicio) + len("</section>")]


def _tbody(html: str) -> str:
    inicio = html.index('<tbody id="corpo-enem">')
    return html[inicio : html.index("</tbody>", inicio) + len("</tbody>")]


def _linhas_tbody(html: str) -> list[str]:
    return re.findall(r"<tr>.*?</tr>", _tbody(html), flags=re.S)


def _celulas(linha: str) -> list[str]:
    return re.findall(r'<td\b[^>]*>.*?</td>', linha, flags=re.S)


def _texto(fragmento: str) -> str:
    return html_std.unescape(re.sub(r"<[^>]+>", "", fragmento)).strip()


def _normalizar(markup: str) -> str:
    return " ".join(markup.split())


# -- (a) privada ativa com EM: tabela literal, 2 linhas, 6 colunas numéricas --


def test_enem_vem_depois_de_cadastro_e_antes_do_ranking(client, repository):
    html = _ficha(client, repository)

    posicoes = {
        chave: html.index(f'id="{chave}"')
        for chave in ("cadastro", "enem", "titulo-ranking")
    }
    assert posicoes["cadastro"] < posicoes["enem"] < posicoes["titulo-ranking"]

    h2 = [
        _texto(texto)
        for texto in re.findall(r"<h2[^>]*>(.*?)</h2>", html, flags=re.S)
    ]
    assert h2 == H2_NA_ORDEM
    assert len(h2) == 10


def test_privada_ativa_com_em_renderiza_tabela_com_dois_anos_e_seis_colunas(
    client, repository
):
    html = _ficha(client, repository)
    secao = _secao_enem(html)

    assert '<section class="painel" id="enem" aria-labelledby="titulo-enem">' in secao
    assert (
        '<div class="tabela-rolagem" role="region" '
        'aria-label="Resultado no ENEM (tabela com rolagem)" tabindex="0">'
    ) in secao
    assert '<table class="tabela" id="tabela-enem">' in secao
    assert '<tbody id="corpo-enem">' in secao
    cabecalho = secao[secao.index("<thead>") : secao.index("</thead>")]
    assert cabecalho.count('<th scope="col" class="num">') == 6

    linhas = _linhas_tbody(html)
    assert len(linhas) == 2
    assert re.search(r'<th scope="row">2024</th>', linhas[0])
    assert re.search(r'<th scope="row">2025</th>', linhas[1])

    celulas_2024 = _celulas(linhas[0])
    assert len(celulas_2024) == 6
    assert [_texto(c) for c in celulas_2024] == [
        "319",
        "668,9",
        "688,5",
        "637,8",
        "797,3",
        "890,3",
    ]
    assert 'data-valor="319"' in celulas_2024[0]
    # 1 casa na tela, valor integral no `title`, `data-valor` numérico.
    assert (
        '<td class="num" data-valor="668.9" title="668.9">668,9</td>'
        in celulas_2024[1]
    )
    assert (
        '<td class="num" data-valor="890.3" title="890.3">890,3</td>'
        in celulas_2024[5]
    )

    celulas_2025 = _celulas(linhas[1])
    assert [_texto(c) for c in celulas_2025] == [
        "68",
        "654,9",
        "652,7",
        "650,1",
        "815,6",
        "875,9",
    ]
    # O `title` guarda o valor integral (precisão publicada pelo mart).
    assert 'title="654.9161764705879"' in celulas_2025[1]
    assert 'data-valor="654.9161764705879"' in celulas_2025[1]

    # Legenda de 3 itens e nota de método literais do protótipo.
    legenda = re.search(
        r'<ul class="legenda-estados" aria-label="Legenda dos estados do ENEM">'
        r"(.*?)</ul>",
        secao,
        flags=re.S,
    )
    assert legenda is not None
    assert legenda.group(1).count("<li>") == 3
    assert '<div class="nota-metodo">' in secao


def test_so_as_linhas_devolvidas_pela_api_nao_fabrica_ano(client, repository):
    html = _ficha(client, repository, enem=[enem_row(nu_ano_censo=2025)])
    linhas = _linhas_tbody(html)

    assert len(linhas) == 1
    assert re.search(r'<th scope="row">2025</th>', linhas[0])
    assert "2024" not in _tbody(html)


# -- (c) estados: valor, sem dado, abaixo do piso, sem participante -----------


def test_sem_participante_mostra_zero_observado_e_nunca_nota_zero(
    client, repository
):
    html = _ficha(
        client,
        repository,
        overrides={
            "nu_ano_censo": 2025,
            "qt_participantes": 0,
            "is_sem_participante_enem": True,
            "media_cn": None,
            "media_ch": None,
            "media_lc": None,
            "media_mt": None,
            "media_redacao": None,
        },
    )
    linha = _linhas_tbody(html)[0]
    celulas = _celulas(linha)

    # Participantes: 0 é medição real do ano (zero observado).
    assert 'data-valor="0"' in celulas[0]
    assert 'title="Participantes: 0"' in celulas[0]
    assert _texto(celulas[0]) == "0"
    # Médias: "sem participante no ENEM", nunca zero.
    for celula in celulas[1:]:
        assert _texto(celula) == "sem participante no ENEM"
        assert 'data-valor=""' in celula
        assert 'data-valor="0"' not in celula
        assert "0,0" not in _texto(celula)


def test_abaixo_do_piso_mostra_n_e_selo_com_medias_sem_dado(client, repository):
    html = _ficha(
        client,
        repository,
        overrides={
            "nu_ano_censo": 2025,
            "qt_participantes": 4,
            "is_abaixo_n_minimo": True,
            "media_cn": None,
            "media_ch": None,
            "media_lc": None,
            "media_mt": None,
            "media_redacao": None,
        },
    )
    linha = _linhas_tbody(html)[0]
    celulas = _celulas(linha)

    # A linha aparece (não é omitida): N + selo "abaixo do piso (N < 10)".
    assert _texto(celulas[0]).startswith("4")
    assert "abaixo do piso (N &lt; 10)" in celulas[0]
    assert 'data-estado="abaixo-porte"' in celulas[0]
    assert 'data-valor="4"' in celulas[0]
    for celula in celulas[1:]:
        assert _texto(celula) == "sem dado"
        assert 'data-valor=""' in celula
        assert 'title="piso de 10 participantes (N de notas)"' in celula


def test_media_de_area_nula_vira_sem_dado_com_n_de_notas(client, repository):
    html = _ficha(
        client,
        repository,
        overrides={
            "nu_ano_censo": 2025,
            "media_cn": None,
            "qt_nota_cn": 4,
        },
    )
    linha = _linhas_tbody(html)[0]
    celulas = _celulas(linha)

    assert _texto(celulas[0]) == "68"
    # N overall >= 10 e média da área NULL (N de notas da área < 10):
    # célula presente, "sem dado", `NULL` nunca vira 0.
    assert _texto(celulas[1]) == "sem dado"
    assert (
        'title="menos de 10 notas nesta área (N de notas: 4)"' in celulas[1]
    )
    assert 'data-valor=""' in celulas[1]
    assert ">0<" not in celulas[1]
    # As demais áreas continuam com valor publicado.
    assert _texto(celulas[2]) == "652,7"


# -- (b) fora do universo: "não se aplica" SEM consultar ----------------------


@pytest.mark.parametrize(
    ("dependencia", "situacao", "of_med"),
    [
        ("3", "1", True),  # pública
        ("4", "2", True),  # inativa
        ("4", "1", False),  # privada ativa SEM ensino médio
        ("4", "1", None),  # privada ativa com of_med desconhecido (D8)
    ],
)
def test_nao_se_aplica_sem_consultar_a_rota_do_enem(
    client, repository, dependencia, situacao, of_med
):
    html = _ficha(
        client,
        repository,
        dependencia=dependencia,
        situacao=situacao,
        of_med=of_med,
    )
    secao = _secao_enem(html)

    assert (
        '<div class="definicao">Não se aplica — o resultado do ENEM por '
        "escola só é publicado para escolas privadas ativas com ensino "
        "médio.</div>"
    ) in secao
    assert 'id="tabela-enem"' not in secao
    assert 'class="legenda-estados"' not in secao
    assert "Como ler:" not in secao
    leituras = _leituras(repository)
    assert "get_school_enem" not in leituras
    assert "get_school" not in leituras


def test_privada_ativa_com_em_faz_uma_leitura_do_enem(client, repository):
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
    assert leituras.count("get_school_enem") == 1


def test_privada_ativa_sem_em_nao_consulta_enem(client, repository):
    _ficha(client, repository, of_med=False)

    leituras = _leituras(repository)
    assert "get_school_enem" not in leituras
    assert set(leituras) == {
        "get_school_history",
        "get_school_indicators",
        "get_school_competidores",
        "get_school_etapa_razao",
        "get_school_evolution",
        "school_exists",
        "get_school_location",
        "get_school_detail",
    }


@pytest.mark.parametrize(
    ("dependencia", "situacao"), [("3", "1"), ("4", "2")]
)
def test_publica_e_inativa_mantem_cinco_leituras_sem_enem(
    client, repository, dependencia, situacao
):
    _ficha(client, repository, dependencia=dependencia, situacao=situacao)

    assert _leituras(repository) == [
        "get_school_history",
        "get_school_evolution",
        "school_exists",
        "get_school_location",
        "get_school_detail",
    ]


# -- (d) data: [] / 404 → "sem dado"; falha → div.aviso e ficha 200 -----------


def test_data_vazia_vira_sem_dado(client, repository):
    html = _ficha(client, repository, enem=[])
    secao = _secao_enem(html)

    assert (
        '<div class="nota-metodo"><p><strong>sem dado</strong> — '
        "resultado do ENEM indisponível para esta escola</p></div>"
    ) in secao
    assert 'id="tabela-enem"' not in secao
    assert 'class="aviso"' not in secao


def test_contexto_enem_data_vazia_nao_inventa_linha():
    meta = Meta(
        contract_version="mvp-7",
        ano_referencia=None,
        etapa="bas",
        universo="escolas_privadas_ativas_em_mg",
        fonte=Fonte(
            orgao="INEP", base="microdados do ENEM", tabela="mart_escola_resultado"
        ),
        avisos=[],
        definicoes={},
    )
    contexto = contexto_enem(aplica=True, enem=EnemResponse(data=[], meta=meta))

    assert contexto["motivo_enem"] is None
    assert contexto["aviso_enem"] is None
    assert contexto["enem"] == {"linhas": []}


def test_contexto_enem_nao_aplica_usa_a_copy_do_card():
    contexto = contexto_enem(aplica=False)

    assert contexto["motivo_enem"] == MOTIVO_SECAO_ENEM
    assert contexto["aviso_enem"] is None
    assert contexto["enem"] is None


def test_falha_da_consulta_vira_aviso_e_ficha_continua_200(client, repository):
    _preparar(repository)
    repository.errors["get_school_enem"] = UpstreamUnavailable("timeout")

    resposta = client.get(ESCOLA)
    html = _html(resposta, status=200)
    secao = _secao_enem(html)

    assert '<div class="aviso">' in secao
    assert AVISO_SECAO_ENEM in secao
    assert 'id="tabela-enem"' not in secao
    # O restante da ficha continua renderizado.
    assert 'id="titulo-ranking"' in html
    assert 'id="titulo-cadastro"' in html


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


def test_reservado_v7e_nao_existe_mais_no_template_nem_no_html(client, repository):
    template = (
        Path(__file__).resolve().parents[2]
        / "src"
        / "panorama_api"
        / "web"
        / "templates"
        / "escola.html"
    ).read_text(encoding="utf-8")
    assert "reservado-v7e" not in template
    assert 'id="enem"' in template

    html = _ficha(client, repository)
    assert "reservado-v7e" not in html
    assert "Espaço reservado — ENEM e POF" not in html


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
    assert "evasão" not in _texto(_secao_enem(html)).lower()
    for termo in TERMOS_PROIBIDOS:
        assert termo not in html.lower(), termo


def test_html_da_ficha_com_enem_cabe_em_55_kb(client, repository):
    repository.schools = [school_row()]
    repository.history = [
        history_row(
            nu_ano_censo=ano,
            tp_dependencia="4",
            tp_situacao_funcionamento="1",
            of_med=1,
        )
        for ano in range(2020, 2026)
    ]
    repository.indicators = [indicator_row()]
    repository.competidores = [competidor_row()]
    repository.enem = _enem_dois_anos()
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
    tamanho = len(resposta.content)
    print(f"Ficha da escola (com ENEM): {tamanho} B")
    assert tamanho <= TETO_HTML_BYTES, f"{tamanho} B > {TETO_HTML_BYTES} B"
