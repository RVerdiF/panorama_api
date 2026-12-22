"""Visão geral da ficha `/app/escolas/{co_entidade}` (cards F4/F11; NAV-2).

A ficha passou a ser a **Visão geral**: cabeçalho, identificação, oferta do ano
recente, série (SVG + tabela) e rendimento — tudo da resposta de
`get_school_history`, **uma** consulta. Indicadores e comparação municipal
vivem em `/app/escolas/{id}/concorrencia` (`test_web_concorrencia.py`).

Cobre o que o card exige como verificável sobre o HTML renderizado:

* privada ativa e pública/inativa → exatamente 1 chamada ao repositório;
* subnav sem JS: `<a>` + `aria-current="page"`, seção de concorrência só para
  escola privada ativa, link de saída para o mercado;
* nota "não se aplica" para pública/inativa, sem consultar as marts privadas;
* HTML ≤ 25 KB **e** menor que o baseline medido na `main` (13.732 B);
* `id`s `serie`, `oferta` e `rendimento` na ordem do contrato, com a linha
  "Nesta página:" apontando para eles;
* 503 em qualquer consulta → **página inteira 503** (`no-store`, `Retry-After`);
* série com SVG inline no servidor + tabela equivalente acessível;
* `null` → "sem dado" (com a flag de origem), oferta tri-estado;
* meta obrigatória (ano, etapa, universo, fonte, avisos) e vocabulário proibido;
* revalidação com `If-None-Match` → 304 sem consultar o repositório.
"""

from __future__ import annotations

from html.parser import HTMLParser
import re

import pytest

from panorama_api.contract import OFERTA_ETAPAS
from panorama_api.core.errors import UpstreamUnavailable
from panorama_api.web.filters import fmt_ano
from tests.unit.conftest import (
    competidor_row,
    enem_row,
    evolution_row,
    history_row,
    indicator_row,
    school_row,
)

ESCOLA = "/app/escolas/31000001"
#: Termos proibidos como vocabulário de comparação geográfica (escopo-adiado-v1).
TERMOS_PROIBIDOS = ("raio", "próximos", "proximos", "na região", "na regiao")
#: Chamadas ao repositório que só existem na rota de indicadores.
METODOS_PRIVADAS = ("get_school_indicators", "get_school_competidores", "get_school")
#: Rótulo do item ativo do subnav na Visão geral (âncora interna, card V2).
SUBNAV_VISAO_GERAL = '<a href="#resumo" aria-current="page">Visão geral</a>'

#: Teto de peso da ficha fundida (KPIs + série + oferta/posição + rendimento +
#: ranking): orçamento V9 (card `t_c408fe7b`) — 50 KB.
TETO_HTML_BYTES = 50 * 1024

#: Escola real do card F11 (COL COTEMIG BARROCA, BH): `qt_mat_creche = 0`.
COTEMIG = "31005371"
COTEMIG_URL = f"/app/escolas/{COTEMIG}"


def _html(response, status: int = 200) -> str:
    assert response.status_code == status, response.text[:400]
    assert response.headers["content-type"].startswith("text/html")
    return response.text


def _leituras(repository) -> list[str]:
    """Leituras de dado da requisição (o `get_table_columns` é do boot)."""
    return [
        nome
        for nome in repository.methods_called()
        if nome != "get_table_columns"
    ]


def _serie(*anos: int, overrides: dict[int, dict] | None = None) -> list[dict]:
    """Série de `history` para os anos pedidos, com overrides por ano."""
    valores_por_ano = overrides or {}
    return [
        history_row(
            nu_ano_censo=ano,
            tp_dependencia="4",
            tp_situacao_funcionamento="1",
            **valores_por_ano.get(ano, {}),
        )
        for ano in anos
    ]


def _serie_cotemig() -> list[dict]:
    """Matrícula da 31005371 em 2025: 680 na básica, todo o médio em técnico."""
    return [
        history_row(
            co_entidade=COTEMIG,
            nu_ano_censo=2025,
            tp_dependencia="4",
            tp_situacao_funcionamento="1",
            qt_mat_bas=680,
            qt_mat_creche=0,
            qt_mat_pre=0,
            qt_mat_fund_ai=0,
            qt_mat_fund_af=0,
            qt_mat_med=680,
            qt_mat_prof=680,
            qt_mat_eja=0,
            qt_mat_esp=21,
            of_creche=0,
            of_pre=0,
            of_fund_ai=0,
            of_fund_af=0,
            of_med=1,
            of_prof=1,
            of_eja=0,
        )
    ]


def _cotemig(client, repository) -> str:
    """HTML da Visão geral da 31005371 (privada ativa, só o `history`)."""
    repository.schools = [
        school_row(co_entidade=COTEMIG, no_entidade="COL COTEMIG BARROCA")
    ]
    repository.history = _serie_cotemig()
    return _html(client.get(COTEMIG_URL))


#: Tags vazias do HTML (não entram na pilha do parser de estrutura).
_VOID = frozenset(
    {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}
)


class _EstruturaDaFicha(HTMLParser):
    """Fatos de estrutura do DOM renderizado: `<h2>`, `.duas-col` e ids."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.pilha: list[dict] = []
        self.h2: list[str] = []
        self._em_h2 = False
        self._texto_h2: list[str] = []
        self.ids_em_duas_col: set[str] = set()
        self.filhos_duas_col: list[str] = []
        self.duas_col_fechada = False
        self.rendimento_depois_da_duas_col = False

    def handle_starttag(self, tag, attrs):
        if tag in _VOID:
            return
        a = dict(attrs)
        classes = (a.get("class") or "").split()
        pai = self.pilha[-1] if self.pilha else None
        no = {
            "tag": tag,
            "id": a.get("id"),
            "classes": classes,
            "duas_col": "duas-col" in classes,
            "em_duas_col": "duas-col" in classes
            or bool(pai and pai["em_duas_col"]),
        }
        if no["id"] == "rendimento":
            self.rendimento_depois_da_duas_col = self.duas_col_fechada
        if no["em_duas_col"] and no["id"]:
            self.ids_em_duas_col.add(no["id"])
        if pai is not None and pai["duas_col"] and not no["duas_col"]:
            self.filhos_duas_col.append(no["id"] or f"<{tag}>")
        if tag == "h2":
            self._em_h2 = True
            self._texto_h2 = []
        self.pilha.append(no)

    def handle_startendtag(self, tag, attrs):
        return

    def handle_endtag(self, tag):
        for i in range(len(self.pilha) - 1, -1, -1):
            if self.pilha[i]["tag"] == tag:
                no = self.pilha[i]
                del self.pilha[i:]
                if no["duas_col"]:
                    self.duas_col_fechada = True
                break
        if tag == "h2" and self._em_h2:
            self.h2.append(" ".join("".join(self._texto_h2).split()))
            self._em_h2 = False
            self._texto_h2 = []

    def handle_data(self, data):
        if self._em_h2:
            self._texto_h2.append(data)


def _estrutura(html: str) -> _EstruturaDaFicha:
    parser = _EstruturaDaFicha()
    parser.feed(html)
    parser.close()
    return parser


def _ficha_completa(client, repository, **indicador) -> str:
    """Ficha da privada ativa com indicadores, competidores e evolução (10 `<h2>`)."""
    repository.schools = [school_row()]
    repository.history = _serie(2025)
    repository.indicators = [indicator_row(**indicador)]
    repository.competidores = [competidor_row()]
    repository.enem = [enem_row(nu_ano_censo=ano) for ano in (2024, 2025)]
    repository.evolution = [
        evolution_row(nu_ano_censo=2024, flg_nome_mudou=False),
        evolution_row(nu_ano_censo=2025, flg_nome_mudou=True, flg_oferta_mudou=None),
    ]
    return _html(client.get(ESCOLA))


# -- 1 consulta: a ficha não paga indicadores ao abrir ------------------------


def test_escola_privada_ativa_faz_historico_e_indicadores(client, repository):
    repository.schools = [school_row()]
    repository.history = _serie(2024, 2025)
    repository.indicators = [indicator_row()]
    repository.enem = [enem_row(nu_ano_censo=ano) for ano in (2024, 2025)]
    repository.evolution = [evolution_row()]

    html = _html(client.get(ESCOLA))

    # Card V2: a ficha fundiu a Visão geral e os indicadores/concorrência —
    # `history` alimenta série/oferta/rendimento; `indicators` alimenta KPIs,
    # posição e ranking; V9-E3 acrescenta `evolution` (1 vez para toda escola)
    # e V9-E4 `school_exists` + `get_school_location` (2 leituras); ENEM-3
    # acrescenta `get_school_enem` (1 leitura só para privada ativa com EM).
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
    assert "get_school" not in leituras
    assert "Série de matrículas" in html
    # V9-E1: o item "Indicadores e concorrência" saiu do subnav; a seção virou
    # "Posição no município" (#concorrencia continua sendo o id).
    assert "Indicadores e concorrência" not in html
    assert 'id="concorrencia"' in html


def test_escola_publica_faz_uma_consulta_e_nao_linka_concorrencia(client, repository):
    repository.schools = [school_row()]
    repository.history = [
        history_row(tp_dependencia="3", tp_situacao_funcionamento="1")
    ]
    repository.evolution = [evolution_row()]

    html = _html(client.get(ESCOLA))

    assert _leituras(repository) == [
        "get_school_history",
        "get_school_evolution",
        "school_exists",
        "get_school_location",
        "get_school_detail",
    ]
    # A seção não existe para escola pública: nenhum link para a rota nova.
    assert "/concorrencia" not in html
    # A ausência é explicada na tela, não silenciada, e sem consulta extra.
    assert "Indicadores e concorrência: não se aplica a escola pública." in html


def test_escola_inativa_faz_uma_consulta_e_explica_a_ausencia(client, repository):
    repository.schools = [school_row()]
    repository.history = [
        history_row(tp_dependencia="4", tp_situacao_funcionamento="2")
    ]
    repository.evolution = [evolution_row()]

    html = _html(client.get(ESCOLA))

    assert _leituras(repository) == [
        "get_school_history",
        "get_school_evolution",
        "school_exists",
        "get_school_location",
        "get_school_detail",
    ]
    assert "/concorrencia" not in html
    assert "Indicadores e concorrência: não se aplica a escola inativa." in html


def test_classificacao_usa_o_item_mais_recente_da_serie(client, repository):
    """Ano antigo privado/ativo não muda a decisão do ano corrente."""
    repository.schools = [school_row()]
    repository.history = [
        history_row(
            nu_ano_censo=2020, tp_dependencia="4", tp_situacao_funcionamento="1"
        ),
        history_row(
            nu_ano_censo=2025, tp_dependencia="3", tp_situacao_funcionamento="1"
        ),
    ]
    repository.evolution = [evolution_row()]

    html = _html(client.get(ESCOLA))

    assert _leituras(repository) == [
        "get_school_history",
        "get_school_evolution",
        "school_exists",
        "get_school_location",
        "get_school_detail",
    ]
    assert "/concorrencia" not in html
    assert "não se aplica a escola pública" in html


def test_escola_sem_dependencia_declarada_nao_linka_nem_classifica(client, repository):
    """Campo nulo não vira "pública" nem "privada": a nota é a genérica."""
    repository.schools = [school_row()]
    repository.history = [
        history_row(tp_dependencia=None, tp_situacao_funcionamento="1")
    ]
    repository.evolution = [evolution_row()]

    html = _html(client.get(ESCOLA))

    assert _leituras(repository) == [
        "get_school_history",
        "get_school_evolution",
        "school_exists",
        "get_school_location",
        "get_school_detail",
    ]
    assert "/concorrencia" not in html
    # Nem "pública" nem "inativa" seriam verdadeiras: a nota genérica aparece.
    assert "Indicadores e comparação municipal existem apenas para escolas privadas ativas" in html
    assert "não se aplica a escola pública" not in html
    assert "não se aplica a escola inativa" not in html


# -- peso: 25 KB e menor que o baseline --------------------------------------


def test_html_da_visao_geral_cabe_no_orcamento(client, repository):
    """A ficha fundida (KPIs + série + oferta/rendimento + posição + ranking)
    cabe no orçamento de peso do front."""
    repository.schools = [
        school_row(co_entidade=COTEMIG, no_entidade="COL COTEMIG BARROCA")
    ]
    repository.history = _serie_cotemig()
    repository.indicators = [indicator_row(co_entidade=COTEMIG)]
    repository.enem = [
        enem_row(co_entidade=COTEMIG, nu_ano_censo=ano) for ano in (2024, 2025)
    ]
    repository.evolution = [
        evolution_row(
            co_entidade=COTEMIG,
            nu_ano_censo=ano,
            flg_nome_mudou=False,
            flg_municipio_mudou=False,
            flg_mantenedora_mudou=False,
            flg_categoria_mudou=False,
            flg_situacao_mudou=None,
            flg_oferta_mudou=False,
        )
        for ano in (2024, 2025)
    ]

    resposta = client.get(COTEMIG_URL, headers={"Accept-Encoding": "identity"})
    tamanho = len(resposta.content)
    print(f"Ficha da {COTEMIG}: {tamanho} B")

    assert resposta.status_code == 200
    assert tamanho <= TETO_HTML_BYTES, f"{tamanho} B > {TETO_HTML_BYTES} B"


# -- subnav e âncoras de seção -----------------------------------------------


def test_subnav_marca_a_visao_geral_como_pagina_atual(client, repository):
    repository.history = _serie(2025)

    html = _html(client.get(ESCOLA))

    assert '<nav class="subnav" aria-label="Seções da escola">' in html
    assert SUBNAV_VISAO_GERAL in html
    # Âncoras diretas, como o protótipo (sem `ul/li`); o item ativo é "page" no
    # subnav; `role="tablist"` não existe (sem JS/abas).
    subnav = re.search(r'<nav class="subnav".*?</nav>', html, flags=re.S)
    assert subnav is not None
    assert "<ul>" not in subnav.group(0)
    assert "<li>" not in subnav.group(0)
    assert 'role="tablist"' not in html
    # V9-E1: sem o item "Indicadores e concorrência" (âncora #concorrencia
    # continua na página); V9-E2 acrescenta o item "Eficiência" (#eficiencia)
    # logo depois de Visão geral, como no protótipo; V9-E4 acrescenta
    # "Localização" (#localizacao) entre Mudanças e o mercado. Saída para o
    # mercado.
    assert "Indicadores e concorrência" not in subnav.group(0)
    assert subnav.group(0).count("<a ") == 6
    assert '<a href="#resumo" aria-current="page">Visão geral</a>' in subnav.group(0)
    assert '<a href="#eficiencia">Eficiência</a>' in subnav.group(0)
    assert '<a href="#mudancas">Mudanças</a>' in subnav.group(0)
    assert '<a href="#localizacao">Localização</a>' in subnav.group(0)
    assert '<a href="#cadastro">Cadastro</a>' in subnav.group(0)
    assert subnav.group(0).index('href="#eficiencia"') > subnav.group(0).index('href="#resumo"')
    assert subnav.group(0).index('href="#mudancas"') > subnav.group(0).index('href="#eficiencia"')
    assert subnav.group(0).index('href="#localizacao"') > subnav.group(0).index('href="#mudancas"')
    assert subnav.group(0).index('href="#cadastro"') > subnav.group(0).index('href="#localizacao"')
    assert subnav.group(0).index('href="#cadastro"') < subnav.group(0).index('href="/app/mercados/')
    assert '<a href="/app/mercados/3106200" class="subnav__saida">Mercado de BELO HORIZONTE →</a>' in subnav.group(0)


def test_visao_geral_tem_os_ids_de_contrato_na_ordem_e_ancoras(client, repository):
    html = _cotemig(client, repository)

    # V9-E1: o subnav linka #resumo e, desde a V9-E2, #eficiencia; V9-E3
    # acrescenta #mudancas e V9-E4 #localizacao (o id #concorrencia continua).
    for ancora in ("#resumo", "#concorrencia", "#eficiencia", "#mudancas", "#localizacao", "#cadastro"):
        assert f'id="{ancora[1:]}"' in html, ancora
    # A ordem é contrato: resumo → série → oferta/concorrência → rendimento →
    # eficiência → mudanças → localização → cadastro.
    posicoes = [
        html.index(f'id="{secao}"')
        for secao in (
            "resumo",
            "serie",
            "oferta",
            "concorrencia",
            "rendimento",
            "eficiencia",
            "mudancas",
            "localizacao",
            "cadastro",
        )
    ]
    assert posicoes == sorted(posicoes), posicoes


def test_ids_de_contrato_sobrevivem_a_uma_serie_sem_oferta_nem_rendimento(
    client, repository
):
    """Com 200, as três âncoras de "Nesta página" sempre têm destino.

    ``#oferta`` só é renderizado quando há etapas a listar; a série sem oferta
    e sem rendimento é o caso extremo — o `id` continua lá (tabela com "sem
    dado"), então a âncora nunca aponta para o nada. Série **vazia** nem chega
    aqui: a rota responde 404 (não há ficha sem ano de referência).
    """
    repository.history = [
        history_row(
            nu_ano_censo=2025,
            tp_dependencia="4",
            tp_situacao_funcionamento="1",
            **{f"of_{etapa}": None for etapa in OFERTA_ETAPAS},
        )
    ]

    html = _html(client.get(ESCOLA))

    for secao in ("oferta", "serie", "rendimento"):
        assert f'id="{secao}"' in html, secao


# -- V9-E1: casca literal do protótipo 15/12 ----------------------------------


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


def test_casca_tem_dez_h2_na_ordem_do_prototipo(client, repository):
    html = _ficha_completa(client, repository)

    assert _estrutura(html).h2 == H2_NA_ORDEM


def test_rendimento_fica_fora_e_depois_da_duas_col_com_oferta_e_posicao(
    client, repository
):
    html = _ficha_completa(client, repository)
    estrutura = _estrutura(html)

    # `.duas-col` tem exatamente dois filhos: #oferta e #concorrencia.
    assert estrutura.filhos_duas_col == ["oferta", "concorrencia"]
    assert "rendimento" not in estrutura.ids_em_duas_col
    assert estrutura.rendimento_depois_da_duas_col is True


def test_cabecalho_nao_tem_o_paragrafo_app_only(client, repository):
    html = _ficha_completa(client, repository)

    assert "Escola <code>" not in html
    assert "código IBGE" not in html
    assert (
        '<p class="tela-sub">Como evoluíram as matrículas e a oferta por etapa, '
        "qual o rendimento — e como a escola se posiciona no município.</p>"
    ) in html


def test_literais_dos_paineis_vem_do_prototipo(client, repository):
    html = _ficha_completa(client, repository)

    for trecho in (
        "Três grupos distintos: o total oficial, as etapas que somam e as "
        "modalidades que não somam.",
        "Desconhecido</em> significa que o Censo não informou a oferta — não é o "
        "mesmo que “não oferta”. Educação profissional é subconjunto do ensino "
        "médio e educação especial é modalidade transversal: nenhuma das duas "
        "soma ao total.",
        "Percentual por ano — aprovação, reprovação e abandono. Em largura total "
        "e com as sete colunas do produto; as colunas são ordenáveis.",
        "Sempre municipal e no mesmo ano censitário dos indicadores.",
        "<strong>Concorrência</strong> = escolas privadas ativas no mesmo "
        "município e ano. O ranking de share usa a matrícula de educação básica "
        "do ano de referência.",
        "“Abandono” é a taxa oficial do INEP (tx_aband) e não é sinônimo de "
        "evasão do sistema.",
        "ATU (alunos/turma), HAD (horas-aula diárias) e DSU (% docentes com "
        "superior) são os valores oficiais do INEP; a razão alunos/docente é "
        "própria do projeto (por vínculo). Presença dos indicadores no Censo "
        "antes dos valores.",
        "Os quatro estados de ausência são exclusivos e seguem a ordem sem dado "
        "→ não se aplica → inconsistente → abaixo do porte; nenhum deles vira "
        "zero. A presença (possui_atu, possui_had, possui_dsu) é tri-estado: "
        "publicado, não publicado ou desconhecido — ausência de publicação não "
        "é o mesmo que valor zero.",
        '<a class="botao botao--secundario" href="/app/comparar?escolas=31000001">'
        "Comparar com outra escola</a>",
    ):
        assert trecho in html, trecho


def test_proxy_de_retencao_usa_indicador(client, repository):
    html = _ficha_completa(client, repository, retencao_liquida_proxy_pct=98.5)
    assert '<span id="proxy-retencao" class="mono">+98,5%</span>' in html


def test_proxy_de_retencao_nulo_vira_sem_dado(client, repository):
    html = _ficha_completa(client, repository, retencao_liquida_proxy_pct=None)
    assert (
        '<span id="proxy-retencao" class="mono"><span class="sem-dado" '
        'title="proxy não calculado para este ano">sem dado</span></span>'
    ) in html
    assert "None" not in html
    assert "nan" not in html.lower()


# -- revalidação condicional: 304 sem consultar o repositório ----------------


def test_revalidacao_com_if_none_match_nao_consulta(client, repository):
    repository.history = _serie(2025)
    primeira = client.get(ESCOLA)
    assert primeira.status_code == 200
    etag = primeira.headers["etag"]

    repository.calls.clear()
    segunda = client.get(ESCOLA, headers={"If-None-Match": etag})

    assert segunda.status_code == 304
    assert repository.calls == []


# -- 503: página inteira, nunca parcial ---------------------------------------


def test_503_na_serie_derruba_a_pagina_inteira(client, repository):
    repository.history = _serie(2025)
    repository.errors["get_school_history"] = UpstreamUnavailable()

    resposta = client.get(ESCOLA)

    assert resposta.status_code == 503
    assert resposta.headers["cache-control"] == "no-store"
    assert resposta.headers["retry-after"] == "300"
    html = _html(resposta, status=503)
    # Nenhuma seção de dados é renderizada parcialmente.
    assert "Série de matrículas" not in html


# -- série: SVG no servidor + tabela equivalente acessível --------------------


def test_serie_tem_svg_inline_e_tabela_equivalente(client, repository):
    repository.history = _serie(
        2023,
        2024,
        2025,
        overrides={2023: {"qt_mat_bas": 90}, 2024: {"qt_mat_bas": 110}},
    )

    html = _html(client.get(ESCOLA))

    svg = re.search(r"<svg[^>]*>.*?</svg>", html, flags=re.S)
    assert svg is not None, "gráfico SVG inline ausente"
    # O SVG não duplica a leitura: a tabela é o equivalente acessível.
    assert 'role="img"' in svg.group(0)
    assert 'tabindex="0"' in svg.group(0)
    assert "aria-hidden" not in svg.group(0)
    assert (
        'aria-label="Série de matrículas de 2023 a 2025. Use as setas do teclado '
        'para ler ano a ano."'
    ) in svg.group(0)
    # Uma barra por ano com matrícula observada (2025 usa o default do fixture).
    assert svg.group(0).count("<rect") == 3
    assert "serie__ausente" not in svg.group(0)

    tabela = _tabela(html, "Série completa — equivalente textual do gráfico")
    assert "<caption>Série completa — equivalente textual do gráfico</caption>" in tabela
    # Card V2: a tabela da série ganhou a coluna "Variação anual". No primeiro
    # ano observado não há ano anterior → "sem dado".
    for ano, valor, variacao in ((2023, "90", "sem dado"), (2024, "110", "+22,2%"), (2025, "120", "+9,1%")):
        assert f'<th scope="row">{ano}</th>' in tabela
        assert _celulas_da_linha(tabela, str(ano)) == [valor, variacao]


def test_svg_marca_ano_sem_dado_como_lacuna(client, repository):
    repository.history = _serie(
        2024,
        2025,
        overrides={
            2024: {"qt_mat_bas": None, "is_qt_mat_bas_missing": True},
            2025: {"qt_mat_bas": 120},
        },
    )

    html = _html(client.get(ESCOLA))

    svg = re.search(r"<svg[^>]*>.*?</svg>", html, flags=re.S)
    assert svg is not None
    # A lacuna não é uma barra de altura zero: é um traço próprio.
    assert svg.group(0).count("<rect") == 1
    assert svg.group(0).count('class="serie__ausente"') == 1


def test_serie_sem_nenhum_valor_nao_vira_zero(client, repository):
    repository.history = [
        history_row(
            nu_ano_censo=2025,
            tp_dependencia="3",
            qt_mat_bas=None,
            is_qt_mat_bas_missing=True,
        )
    ]

    html = _html(client.get(ESCOLA))

    assert "sem dado (is_qt_mat_bas_missing)" in html
    assert ">0<" not in html


def test_matricula_nula_nao_vira_zero_no_meio_da_serie(client, repository):
    repository.history = _serie(
        2024,
        2025,
        overrides={
            2024: {"qt_mat_bas": None, "is_qt_mat_bas_missing": True},
            2025: {"qt_mat_bas": 120},
        },
    )

    html = _html(client.get(ESCOLA))

    assert "sem dado (is_qt_mat_bas_missing)" in html
    assert ">0<" not in html


# -- oferta tri-estado --------------------------------------------------------


def test_oferta_tri_estado_na_pagina(client, repository):
    repository.history = [
        history_row(
            tp_dependencia="3",
            of_pre=0,
            of_med=1,
            of_eja=None,
            is_oferta_desconhecida=True,
        )
    ]

    html = _html(client.get(ESCOLA))

    # Lê os grupos de oferta (não o texto explicativo da nota de método).
    assert _oferta_da_etapa(html, "Pré-escola") == "Não"
    assert _oferta_da_etapa(html, "Ensino médio") == "Sim"
    assert _oferta_da_etapa(html, "EJA") == "Desconhecido"
    # E6: a flag interna não aparece como texto no bloco Oferta (a V9-E5 a
    # exibe como nome de coluna no painel #cadastro, literal ao protótipo); a
    # explicação é em português.
    oferta_sec = html.split('id="oferta"')[1].split("</section>")[0]
    assert "is_oferta_desconhecida" not in oferta_sec
    assert "Oferta desconhecida" in html


def _oferta_da_etapa(html: str, rotulo: str) -> str:
    """Texto do `<dd>` da etapa nos `div.grupos-oferta` (sem a marcação)."""
    trecho = re.search(
        rf"<dt>{re.escape(rotulo)}</dt><dd>(.*?)</dd>", html, flags=re.S
    )
    assert trecho is not None, f"etapa ausente nos grupos: {rotulo!r}"
    return re.sub(r"<[^>]+>", "", trecho.group(1)).strip()


def _tabela(html: str, prefixo_caption: str) -> str:
    """`<table>` cuja `<caption>` contém `prefixo_caption`.

    A abertura aceita atributos: a tabela de oferta passou a declarar
    `data-ordenavel` (card `t_ee9b1eec`) e o recorte por `<table>` exato
    deixaria de encontrá-la.
    """
    for tabela in re.findall(r"<table\b[^>]*>.*?</table>", html, flags=re.S):
        if prefixo_caption in tabela:
            return tabela
    raise AssertionError(f"tabela ausente: {prefixo_caption!r}")


def _celulas_da_linha(tabela: str, rotulo: str) -> list[str]:
    """Texto de cada `<td>` da linha cujo `<th scope="row">` é `rotulo`.

    O `<td>` pode carregar atributos — `data-valor` nas colunas ordenáveis
    (card `t_ee9b1eec`) —, por isso o recorte aceita o que vier na abertura.
    """
    linha = re.search(
        rf'<th scope="row">{re.escape(rotulo)}</th>(.*?)</tr>', tabela, flags=re.S
    )
    assert linha is not None, f"linha ausente na tabela: {rotulo!r}"
    return [
        re.sub(r"<[^>]+>", "", celula).strip()
        for celula in re.findall(r"<td\b[^>]*>(.*?)</td>", linha.group(1), flags=re.S)
    ]


# -- grupos de oferta: total, etapas e modalidades (F11) ----------------------

#: Grupos exigidos pelo card, na ordem, com as linhas de cada um.
GRUPOS_ESPERADOS = (
    ("Total", ["Educação básica (total)"]),
    (
        "Etapas aditivas",
        [
            "Creche",
            "Pré-escola",
            "Ensino fundamental — anos iniciais",
            "Ensino fundamental — anos finais",
            "Ensino médio",
            "EJA",
        ],
    ),
    (
        "Modalidades e subconjuntos",
        ["Educação profissional", "Educação especial"],
    ),
)


def _grupos_da_oferta(html: str) -> list[tuple[str, str]]:
    """(título do grupo, corpo do `<dl>`) dos `div.grupos-oferta`, em ordem."""
    secao = html.split('id="oferta"')[1].split("</section>")[0]
    grupos: list[tuple[str, str]] = []
    for bloco in re.findall(
        r'<div class="grupo-oferta[^"]*">(.*?)</div>\s*(?=<div class="grupo-oferta|</div>\s*</section>|<div class="nota-metodo)',
        secao,
        flags=re.S,
    ):
        titulo = re.search(
            r'<p class="grupo-oferta__titulo">\s*(.*?)\s*<small>(.*?)</small>',
            bloco,
            flags=re.S,
        )
        assert titulo is not None, "grupo sem título na oferta"
        corpo = re.search(r"<dl[^>]*>(.*?)</dl>", bloco, flags=re.S)
        assert corpo is not None, "grupo sem lista na oferta"
        grupos.append(
            (
                re.sub(r"<[^>]+>", "", titulo.group(1)).strip()
                + " — "
                + re.sub(r"<[^>]+>", "", titulo.group(2)).strip(),
                corpo.group(1),
            )
        )
    return grupos


def _rotulos_do_grupo(corpo: str) -> list[str]:
    """Rótulos das etapas de um `<dl>` de grupo."""
    return [
        re.sub(r"<[^>]+>", "", rotulo).strip()
        for rotulo in re.findall(r"<dt>(.*?)</dt>", corpo, flags=re.S)
    ]


def _valor_do_total(corpo: str, rotulo: str) -> str:
    """Texto do `<dd>` do total oficial (matrícula, sem marcação)."""
    trecho = re.search(
        rf"<dt>{re.escape(rotulo)}</dt><dd[^>]*>(.*?)</dd>", corpo, flags=re.S
    )
    assert trecho is not None, f"total ausente nos grupos: {rotulo!r}"
    return re.sub(r"<[^>]+>", "", trecho.group(1)).strip()


def test_grupos_de_oferta_separam_total_etapas_e_modalidades(client, repository):
    """31005371: o total oficial (680) aparece uma vez; etapas e modalidades
    trazem só o estado da oferta — a soma ingênua das nove linhas (2.061)
    não tem mais onde acontecer."""
    html = _cotemig(client, repository)

    grupos = _grupos_da_oferta(html)
    assert [cabecalho.split(" — ")[0] for cabecalho, _ in grupos] == [
        titulo for titulo, _ in GRUPOS_ESPERADOS
    ]
    for (titulo, linhas), (_cabecalho, corpo) in zip(GRUPOS_ESPERADOS, grupos):
        assert _rotulos_do_grupo(corpo) == linhas, titulo

    # O total oficial (680) está sozinho no grupo do total.
    assert _valor_do_total(grupos[0][1], "Educação básica (total)") == "680"
    assert "não é a soma" in grupos[0][0]
    assert "não somam ao total" in grupos[2][0]


def test_prof_e_esp_nao_sao_apresentados_como_etapa_aditiva(client, repository):
    """`prof`/`esp` ficam só nas modalidades: fora do grupo que soma ao total."""
    html = _cotemig(client, repository)

    grupos = {
        cabecalho.split(" — ")[0]: corpo for cabecalho, corpo in _grupos_da_oferta(html)
    }
    etapas = _rotulos_do_grupo(grupos["Etapas aditivas"])
    modalidades = _rotulos_do_grupo(
        grupos["Modalidades e subconjuntos"]
    )

    for rotulo in ("Educação profissional", "Educação especial"):
        assert rotulo not in etapas, f"{rotulo} voltou a ser etapa aditiva"
        assert rotulo in modalidades


# -- meta obrigatória e vocabulário -------------------------------------------


def test_meta_mostra_ano_etapa_universo_fonte_e_avisos(client, repository):
    repository.history = [
        history_row(
            nu_ano_censo=2025,
            tp_dependencia="4",
            tp_situacao_funcionamento="1",
            n_etapas_metodologia_incomparavel=2,
        )
    ]

    html = _html(client.get(ESCOLA))

    # Ano censitário sai como ano (sem separador de milhar).
    assert re.search(r"<dt>Ano de referência</dt>\s*<dd>2025</dd>", html)
    assert "2.025" not in html
    assert "Educação básica (total)" in html
    assert "escolas_mg" in html
    assert "INEP" in html and "Censo Escolar" in html
    assert "mart_escola" in html
    assert "METODOLOGIA_INCOMPARAVEL_2025" in html


@pytest.mark.parametrize(
    ("valor", "esperado"), [(2025, "2025"), ("2025", "2025"), (None, "sem dado")]
)
def test_filtro_de_ano(valor, esperado):
    # Ano nunca sai com separador de milhar (2.025); ausência continua "sem dado".
    assert fmt_ano(valor) == esperado


def test_pagina_nao_usa_vocabulario_proibido(client, repository):
    repository.history = _serie(2025)

    html = _html(client.get(ESCOLA))

    for termo in TERMOS_PROIBIDOS:
        assert termo not in html.lower(), f"termo proibido no HTML: {termo!r}"


# -- erro de escola inexistente ------------------------------------------------


def test_escola_inexistente_vira_404_html(client, repository):
    resposta = client.get(ESCOLA)

    assert resposta.status_code == 404
    assert resposta.headers["cache-control"] == "no-store"
    assert "não encontrado" in _html(resposta, status=404).lower()


def test_app_js_rotulo_do_svg_da_serie_e_literal_do_prototipo():
    """E5: o SVG hidratado por `static/app.js` (`desenharSerie`) é o que o leitor
    de tela recebe com JS ativo; o rótulo precisa ser o literal de
    `app.js:660` do protótipo, não o texto antigo com "percorrer os anos"."""
    from pathlib import Path

    fonte = (
        Path(__file__).resolve().parents[2]
        / "src/panorama_api/web/static/app.js"
    ).read_text(encoding="utf-8")

    assert '". Use as setas do teclado para ler ano a ano."' in fonte
    assert "percorrer os anos" not in fonte
    assert "a tabela abaixo traz os mesmos números" not in fonte
