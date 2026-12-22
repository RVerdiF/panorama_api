"""Painel "Eficiência por etapa" da ficha (card V9-E2 `t_93b90712`).

Cobre o HTML renderizado de verdade (``TestClient`` + ``FakeRepository``, sem
rede/BigQuery) contra os critérios binários do card:

* ordem: ``#eficiencia`` depois de ``#rendimento`` e antes do ranking, com o
  ``<h2>`` "Eficiência por etapa" na mesma posição;
* markup literal do protótipo 15/12 (``panorama-escola-escola.html:134-165``);
* presença tri-estado ``possui_atu/had/dsu`` (true/false/null);
* ATU/HAD/DSU oficiais formatados (1 casa, ``h``, ``%``) e ``missing`` virando
  ``sem-dado`` com a flag no ``title`` — nunca 0;
* linha BAS com ATU/HAD/DSU ``nao-aplicavel`` e razão com as 4 flags exclusivas
  na precedência sem-dado → não-aplicavel → inconsistente → abaixo-porte;
* razão por etapa nas 5 células com o valor aproximado de
  `fato_escola_etapa_ano` (pass-through no mesmo item do `/indicators`), no
  formato 2 casas e com o `title` da aproximação; creche sem oferta vira
  `nao-aplicavel` pela flag, e as 4 flags D3 exclusivas seguem a mesma
  precedência do BAS;
* pública/inativa: seção só com "não se aplica", sem ``get_school_indicators``;
* privada ativa mantém as leituras de E1 + `get_school_etapa_razao` (uma
  consulta por render, no ano de referência) sem chamada nova de web;
* ``SIGILO_AGREGADO`` em ``meta.avisos`` vira aviso visível na seção.
"""

from __future__ import annotations

import re

import pytest

from panorama_api.schemas.common import Fonte, Meta
from panorama_api.schemas.indicators import Indicators, IndicatorsResponse
from panorama_api.web.conteudo import (
    MOTIVO_EFICIENCIA_VALOR_AUSENTE,
    MOTIVO_RAZAO_ETAPA_ABAIXO_PORTE,
    MOTIVO_RAZAO_ETAPA_INCONSISTENTE,
    MOTIVO_RAZAO_ETAPA_MISSING,
    MOTIVO_RAZAO_ETAPA_NAO_APLICAVEL,
    MOTIVO_RAZAO_ETAPA_VALOR,
    traduzir_aviso,
)
from tests.unit.conftest import (
    competidor_row,
    enem_row,
    etapa_razao_row,
    evolution_row,
    history_row,
    indicator_row,
    school_row,
)

ESCOLA = "/app/escolas/31000001"

MOTIVO_PUBLICA = "Indicadores e concorrência: não se aplica a escola pública."
MOTIVO_INATIVA = "Indicadores e concorrência: não se aplica a escola inativa."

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


def _ficha(client, repository, **indicador) -> str:
    repository.schools = [school_row()]
    repository.history = [
        history_row(
            nu_ano_censo=2025,
            tp_dependencia="4",
            tp_situacao_funcionamento="1",
        )
    ]
    repository.indicators = [indicator_row(**indicador)]
    repository.competidores = [competidor_row()]
    repository.enem = [enem_row(nu_ano_censo=ano) for ano in (2024, 2025)]
    repository.evolution = [evolution_row()]
    return _html(client.get(ESCOLA))


def _secao(html: str) -> str:
    """Recorte da ``section#eficiencia`` (do id até o fechamento da seção)."""
    assert 'id="eficiencia"' in html
    inicio = html.index('id="eficiencia"')
    return html[inicio : html.index("</section>", inicio)]


def _linha(html: str, rotulo: str) -> str:
    """`<tr>` da linha de etapa (inclui `<th scope="row">` e os 4 `<td>`)."""
    secao = _secao(html)
    achado = re.search(
        rf'<tr[^>]*>\s*<th scope="row">{re.escape(rotulo)}</th>.*?</tr>',
        secao,
        flags=re.S,
    )
    assert achado is not None, f"linha ausente: {rotulo!r}"
    return achado.group(0)


def _celulas(linha: str) -> list[str]:
    return re.findall(r'<td class="num">(.*?)</td>', linha, flags=re.S)


def _presenca(html: str) -> str:
    secao = _secao(html)
    inicio = secao.index('id="presenca-indicadores"')
    return secao[inicio : secao.index("</ul>", inicio)]


# -- ordem e markup literal ---------------------------------------------------


def test_eficiencia_vem_depois_de_rendimento_e_antes_do_ranking(client, repository):
    html = _ficha(client, repository)

    posicoes = {
        chave: html.index(f'id="{chave}"')
        for chave in ("rendimento", "eficiencia", "titulo-ranking")
    }
    assert posicoes["rendimento"] < posicoes["eficiencia"] < posicoes["titulo-ranking"]
    assert html.index('href="#eficiencia"') < posicoes["eficiencia"]


def test_markup_literal_do_prototipo(client, repository):
    html = _ficha(client, repository)
    secao = _secao(html)

    assert 'id="eficiencia" aria-labelledby="titulo-eficiencia"' in secao
    assert '<h2 id="titulo-eficiencia">Eficiência por etapa</h2>' in secao
    assert (
        'class="presenca" id="presenca-indicadores" '
        'aria-label="Presença dos indicadores oficiais (possui_atu, possui_had, possui_dsu)"'
    ) in secao
    assert (
        '<p class="presenca__titulo">Presença no Censo '
        "<small>possui_atu · possui_had · possui_dsu</small></p>"
    ) in secao
    assert (
        '<div class="tabela-rolagem" role="region" '
        'aria-label="Eficiência por etapa (tabela com rolagem)" tabindex="0">'
    ) in secao
    assert '<table class="tabela tabela--eficiencia">' in secao
    assert "<caption>Indicadores de eficiência no ano de referência</caption>" in secao
    assert secao.count('<th scope="col"') == 5
    for cabecalho in (
        '<th scope="col">Etapa</th>',
        '<th scope="col" class="num">ATU <small>alunos/turma</small></th>',
        '<th scope="col" class="num">HAD <small>horas-aula/dia</small></th>',
        '<th scope="col" class="num">DSU <small>% docentes com superior</small></th>',
        '<th scope="col" class="num">Razão alunos/docente</th>',
    ):
        assert cabecalho in secao, cabecalho
    assert '<tbody id="corpo-eficiencia">' in secao

    legenda = re.search(
        r'<ul class="legenda-estados" aria-label="Legenda dos estados de ausência">'
        r"(.*?)</ul>",
        secao,
        flags=re.S,
    )
    assert legenda is not None
    assert legenda.group(1).count("<li>") == 5
    for estado, marca, texto in (
        ("valor", None, "valor publicado"),
        ("sem-dado", "∅", "ausência na fonte (missing)"),
        ("nao-aplicavel", "—", "escola não oferta a etapa (0 ÷ 0)"),
        ("inconsistente", "!", "denominador 0 com numerador maior que 0"),
        ("abaixo-porte", "&lt;10", "matrícula da etapa menor que 10"),
    ):
        assert f'data-estado="{estado}"' in legenda.group(1), estado
        assert texto in legenda.group(1), texto
        if marca is not None:
            assert f">{marca}</span>" in legenda.group(1), marca

    assert '<div class="nota-metodo">' in secao
    assert "<strong>Como ler:</strong>" in secao
    assert "sem dado → não se aplica → inconsistente → abaixo do porte" in secao
    assert "possui_atu, possui_had, possui_dsu) é tri-estado" in secao


def test_etapas_e_linha_bas_na_ordem_do_prototipo(client, repository):
    html = _ficha(client, repository)
    secao = _secao(html)

    rotulos = re.findall(r'<th scope="row">(.*?)</th>', secao)
    assert rotulos[:6] == [
        "Educação básica",
        "Creche",
        "Pré-escola",
        "Ensino fundamental I",
        "Ensino fundamental II",
        "Ensino médio",
    ]
    # Só a linha BAS tem a classe do protótipo.
    assert secao.count('class="linha-bas"') == 1
    assert '<tr class="linha-bas">' in secao


# -- presença tri-estado -------------------------------------------------------


def test_presenca_tri_estado_publicado_nao_publicado_desconhecido(client, repository):
    html = _ficha(
        client,
        repository,
        possui_atu=True,
        possui_had=False,
        possui_dsu=None,
    )
    presenca = _presenca(html)

    assert 'class="presenca__nome">ATU<' in presenca
    assert 'class="presenca__nome">HAD<' in presenca
    assert 'class="presenca__nome">DSU<' in presenca

    for nome, estado, texto, titulo in (
        (
            "ATU",
            "sim",
            "publicado",
            "possui_* = true: o INEP publica o indicador para a escola",
        ),
        (
            "HAD",
            "nao",
            "não publicado",
            "possui_* = false: o indicador não é publicado para a escola",
        ),
        (
            "DSU",
            "desconhecido",
            "desconhecido",
            "possui_* = null: o Censo não informa se o indicador existe",
        ),
    ):
        esperado = (
            f'<span class="presenca__nome">{nome}</span>'
            f'<span class="oferta" data-estado="{estado}" title="{titulo}">'
            f'<span class="oferta__ponto" aria-hidden="true"></span>{texto}</span>'
        )
        assert esperado in presenca, nome


# -- ATU / HAD / DSU -----------------------------------------------------------


def test_atu_had_dsu_formatados_uma_casa(client, repository):
    html = _ficha(client, repository)

    creche = _celulas(_linha(html, "Creche"))
    assert creche[0] == '<span class="estado" data-estado="valor">14,2</span>'
    assert creche[1] == '<span class="estado" data-estado="valor">4,6 h</span>'
    assert creche[2] == '<span class="estado" data-estado="valor">55,0%</span>'

    med = _celulas(_linha(html, "Ensino médio"))
    assert med[0] == '<span class="estado" data-estado="valor">13,5</span>'
    assert med[1] == '<span class="estado" data-estado="valor">4,8 h</span>'
    assert med[2] == '<span class="estado" data-estado="valor">64,0%</span>'


def test_taxa_missing_vira_sem_dado_com_a_flag_no_title(client, repository):
    html = _ficha(
        client,
        repository,
        atu_media_alunos_turma_creche=None,
        is_atu_media_alunos_turma_creche_missing=True,
        had_media_horas_aula_pre=None,
        is_had_media_horas_aula_pre_missing=True,
        dsu_pct_docentes_superior_med=None,
        is_dsu_pct_docentes_superior_med_missing=True,
    )

    creche = _celulas(_linha(html, "Creche"))
    assert creche[0] == (
        '<span class="estado" data-estado="sem-dado" '
        'title="is_atu_media_alunos_turma_creche_missing">'
        '<span class="estado__marca" aria-hidden="true">∅</span>sem dado</span>'
    )
    pre = _celulas(_linha(html, "Pré-escola"))
    assert pre[1] == (
        '<span class="estado" data-estado="sem-dado" '
        'title="is_had_media_horas_aula_pre_missing">'
        '<span class="estado__marca" aria-hidden="true">∅</span>sem dado</span>'
    )
    med = _celulas(_linha(html, "Ensino médio"))
    assert med[2] == (
        '<span class="estado" data-estado="sem-dado" '
        'title="is_dsu_pct_docentes_superior_med_missing">'
        '<span class="estado__marca" aria-hidden="true">∅</span>sem dado</span>'
    )


def test_valor_ausente_sem_flag_vira_sem_dado_nunca_zero(client, repository):
    html = _ficha(
        client,
        repository,
        atu_media_alunos_turma_pre=None,
        is_atu_media_alunos_turma_pre_missing=False,
    )

    pre = _celulas(_linha(html, "Pré-escola"))
    assert pre[0] == (
        '<span class="estado" data-estado="sem-dado" title="valor ausente">'
        '<span class="estado__marca" aria-hidden="true">∅</span>sem dado</span>'
    )
    assert "0,0" not in pre[0]


def test_bas_atu_had_dsu_sao_nao_aplicaveis(client, repository):
    html = _ficha(client, repository)
    bas = _celulas(_linha(html, "Educação básica"))

    assert bas[0] == (
        '<span class="estado" data-estado="nao-aplicavel" '
        'title="ATU, HAD e DSU são publicados por etapa; não há publicação '
        'oficial para o total da educação básica.">'
        '<span class="estado__marca" aria-hidden="true">—</span>não se aplica</span>'
    )
    assert bas[1] == bas[0]
    assert bas[2] == (
        '<span class="estado" data-estado="nao-aplicavel" '
        'title="Não há DSU para o total; o indicador é por etapa.">'
        '<span class="estado__marca" aria-hidden="true">—</span>não se aplica</span>'
    )


# -- razão alunos/docente ------------------------------------------------------


def test_razao_bas_valor_duas_casas(client, repository):
    html = _ficha(client, repository, razao_alunos_docente=9.8)
    bas = _celulas(_linha(html, "Educação básica"))

    assert bas[3] == (
        '<span class="estado" data-estado="valor" '
        'title="Matrícula BAS ÷ docentes BAS — razão exata do contrato '
        '(por vínculo).">9,80</span>'
    )


@pytest.mark.parametrize(
    ("flags", "valor", "estado", "flag_no_title"),
    [
        (
            {
                "is_razao_alunos_docente_missing": True,
                "is_razao_alunos_docente_nao_aplicavel": True,
                "is_razao_alunos_docente_inconsistente": True,
                "is_razao_alunos_docente_abaixo_porte": True,
            },
            None,
            "sem-dado",
            "is_razao_alunos_docente_missing",
        ),
        (
            {
                "is_razao_alunos_docente_missing": False,
                "is_razao_alunos_docente_nao_aplicavel": True,
                "is_razao_alunos_docente_inconsistente": True,
                "is_razao_alunos_docente_abaixo_porte": True,
            },
            None,
            "nao-aplicavel",
            "is_razao_alunos_docente_nao_aplicavel",
        ),
        (
            {
                "is_razao_alunos_docente_missing": False,
                "is_razao_alunos_docente_nao_aplicavel": False,
                "is_razao_alunos_docente_inconsistente": True,
                "is_razao_alunos_docente_abaixo_porte": True,
            },
            None,
            "inconsistente",
            "is_razao_alunos_docente_inconsistente",
        ),
        (
            {
                "is_razao_alunos_docente_missing": False,
                "is_razao_alunos_docente_nao_aplicavel": False,
                "is_razao_alunos_docente_inconsistente": False,
                "is_razao_alunos_docente_abaixo_porte": True,
            },
            None,
            "abaixo-porte",
            "is_razao_alunos_docente_abaixo_porte",
        ),
        (
            {
                "is_razao_alunos_docente_missing": False,
                "is_razao_alunos_docente_nao_aplicavel": False,
                "is_razao_alunos_docente_inconsistente": False,
                "is_razao_alunos_docente_abaixo_porte": False,
            },
            None,
            "sem-dado",
            "valor ausente",
        ),
    ],
)
def test_razao_bas_flags_exclusivas_respeitam_a_precedencia(
    client, repository, flags, valor, estado, flag_no_title
):
    html = _ficha(client, repository, razao_alunos_docente=valor, **flags)
    razao = _celulas(_linha(html, "Educação básica"))[3]

    assert f'data-estado="{estado}"' in razao
    assert flag_no_title in razao
    # Só o estado `valor` mostra número; ausência nunca vira zero.
    if estado != "valor":
        assert 'data-estado="valor"' not in razao
    assert ">0" not in razao


def test_razao_por_etapa_mostra_os_valores_aproximados_com_duas_casas(
    client, repository
):
    html = _ficha(client, repository, razao_alunos_docente=9.8)

    # Creche sem oferta: `nao-aplicavel` pela flag, nunca "sem dado".
    creche = _celulas(_linha(html, "Creche"))[3]
    assert creche == (
        '<span class="estado" data-estado="nao-aplicavel" '
        f'title="{MOTIVO_RAZAO_ETAPA_NAO_APLICAVEL.format(etapa="creche")}">'
        '<span class="estado__marca" aria-hidden="true">—</span>não se aplica</span>'
    )
    for rotulo, valor in (
        ("Pré-escola", "6,91"),
        ("Ensino fundamental I", "15,28"),
        ("Ensino fundamental II", "20,25"),
        ("Ensino médio", "18,14"),
    ):
        razao = _celulas(_linha(html, rotulo))[3]
        assert razao == (
            '<span class="estado" data-estado="valor" '
            f'title="{MOTIVO_RAZAO_ETAPA_VALOR}">{valor}</span>'
        ), rotulo
    # O BAS continua com a razão exata, sem mudança.
    assert "9,80" in _celulas(_linha(html, "Educação básica"))[3]


@pytest.mark.parametrize(
    ("flags", "valor", "estado", "motivo"),
    [
        (
            {
                "is_razao_alunos_docente_missing": True,
                "is_razao_alunos_docente_nao_aplicavel": True,
                "is_razao_alunos_docente_inconsistente": True,
                "is_razao_alunos_docente_abaixo_porte": True,
            },
            None,
            "sem-dado",
            MOTIVO_RAZAO_ETAPA_MISSING.format(etapa="pre"),
        ),
        (
            {
                "is_razao_alunos_docente_missing": False,
                "is_razao_alunos_docente_nao_aplicavel": True,
                "is_razao_alunos_docente_inconsistente": True,
                "is_razao_alunos_docente_abaixo_porte": True,
            },
            None,
            "nao-aplicavel",
            MOTIVO_RAZAO_ETAPA_NAO_APLICAVEL.format(etapa="pre"),
        ),
        (
            {
                "is_razao_alunos_docente_missing": False,
                "is_razao_alunos_docente_nao_aplicavel": False,
                "is_razao_alunos_docente_inconsistente": True,
                "is_razao_alunos_docente_abaixo_porte": True,
            },
            None,
            "inconsistente",
            MOTIVO_RAZAO_ETAPA_INCONSISTENTE.format(etapa="pre"),
        ),
        (
            {
                "is_razao_alunos_docente_missing": False,
                "is_razao_alunos_docente_nao_aplicavel": False,
                "is_razao_alunos_docente_inconsistente": False,
                "is_razao_alunos_docente_abaixo_porte": True,
            },
            None,
            "abaixo-porte",
            MOTIVO_RAZAO_ETAPA_ABAIXO_PORTE.format(etapa="pre"),
        ),
        (
            {
                "is_razao_alunos_docente_missing": False,
                "is_razao_alunos_docente_nao_aplicavel": False,
                "is_razao_alunos_docente_inconsistente": False,
                "is_razao_alunos_docente_abaixo_porte": False,
            },
            None,
            "sem-dado",
            MOTIVO_EFICIENCIA_VALOR_AUSENTE,
        ),
    ],
)
def test_razao_etapa_flags_exclusivas_respeitam_a_precedencia(
    client, repository, flags, valor, estado, motivo
):
    repository.etapa_razao = [
        etapa_razao_row("pre", razao_alunos_docente_aprox=valor, **flags)
    ]
    html = _ficha(client, repository, razao_alunos_docente=9.8)
    razao = _celulas(_linha(html, "Pré-escola"))[3]

    assert f'data-estado="{estado}"' in razao
    assert motivo in razao
    if estado != "valor":
        assert 'data-estado="valor"' not in razao
    assert ">0<" not in razao


def test_razao_etapa_sem_linha_no_ano_vira_sem_dado_nunca_zero(client, repository):
    # Sem linha para a etapa no ano de referência: ausência vira `sem dado` com
    # o motivo de valor ausente — nunca 0 e nunca `False` inventado.
    repository.etapa_razao = [etapa_razao_row("fund_ai")]
    html = _ficha(client, repository, razao_alunos_docente=9.8)

    pre = _celulas(_linha(html, "Pré-escola"))[3]
    assert pre == (
        f'<span class="estado" data-estado="sem-dado" '
        f'title="{MOTIVO_EFICIENCIA_VALOR_AUSENTE}">'
        '<span class="estado__marca" aria-hidden="true">∅</span>sem dado</span>'
    )
    fund_ai = _celulas(_linha(html, "Ensino fundamental I"))[3]
    assert 'data-estado="valor"' in fund_ai and "15,28" in fund_ai


# -- consultas e não privada/ativa --------------------------------------------


def test_privada_ativa_mantem_as_leituras_de_e1_mais_evolution_e_location(
    client, repository
):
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
        "get_school_enem",
    ]
    assert "get_school" not in _leituras(repository)
    assert '<tbody id="corpo-eficiencia">' in _secao(html)


@pytest.mark.parametrize(
    ("dependencia", "situacao", "motivo"),
    [
        ("3", "1", MOTIVO_PUBLICA),
        ("4", "2", MOTIVO_INATIVA),
    ],
)
def test_publica_ou_inativa_so_mostra_nao_se_aplica_sem_consultar(
    client, repository, dependencia, situacao, motivo
):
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
    repository.evolution = [evolution_row()]

    html = _html(client.get(ESCOLA))
    secao = _secao(html)

    assert _leituras(repository) == [
        "get_school_history",
        "get_school_evolution",
        "school_exists",
        "get_school_location",
        "get_school_detail",
    ]
    assert f'<div class="definicao"><strong>Não se aplica.</strong> {motivo}</div>' in secao
    # Sem thead/tbody de linhas, sem presença, legenda ou nota de método.
    for proibido in (
        "corpo-eficiencia",
        "presenca-indicadores",
        "legenda-estados",
        "nota-metodo",
        "tabela--eficiencia",
        "fato_escola_etapa_ano",
    ):
        assert proibido not in secao, proibido


def test_privada_ativa_sem_linha_na_mart_mostra_nao_se_aplica(client, repository):
    repository.schools = [school_row()]
    repository.history = [
        history_row(nu_ano_censo=2025, tp_dependencia="4", tp_situacao_funcionamento="1")
    ]
    repository.indicators = []
    repository.evolution = [evolution_row()]

    html = _html(client.get(ESCOLA))
    secao = _secao(html)

    assert "Os indicadores só existem para escolas privadas ativas" in secao
    assert "corpo-eficiencia" not in secao
    # A falha fechada: consultou indicadores (privada ativa) e não competidores;
    # o `get_school` é o diagnóstico do 404 do `/v1` (comportamento de E1).
    leituras = _leituras(repository)
    assert leituras[:2] == ["get_school_history", "get_school_indicators"]
    assert "get_school_competidores" not in leituras
    assert set(leituras) <= {
        "get_school_history",
        "get_school_indicators",
        "get_school_evolution",
        "get_school",
        "school_exists",
        "get_school_location",
        "get_school_detail",
        "get_school_enem",
    }


# -- subnav --------------------------------------------------------------------


def test_subnav_tem_eficiencia_apontando_para_ancora_existente(client, repository):
    html = _ficha(client, repository)
    subnav = re.search(r'<nav class="subnav".*?</nav>', html, flags=re.S)
    assert subnav is not None

    assert '<a href="#eficiencia">Eficiência</a>' in subnav.group(0)
    assert 'href="#eficiencia" aria-current' not in subnav.group(0)
    assert 'id="eficiencia"' in html


# -- sigilo agregado -----------------------------------------------------------


def test_sigilo_agregado_vira_aviso_visivel_na_secao(client, repository, monkeypatch):
    import panorama_api.web.routes as routes
    from panorama_api.schemas.indicators import IndicatorItem

    campos_etapa = {
        nome: None for nome in IndicatorItem.model_fields if "_aprox_" in nome
    }
    item = IndicatorItem(**indicator_row(), **campos_etapa)
    resposta = IndicatorsResponse(
        data=Indicators(
            co_entidade="31000001",
            no_entidade="ESCOLA MODELO",
            co_municipio="3106200",
            no_municipio="BELO HORIZONTE",
            items=[item],
        ),
        meta=Meta(
            contract_version="mvp-5",
            ano_referencia=2025,
            etapa="bas",
            universo="privadas_ativas_mg",
            fonte=Fonte(orgao="INEP", base="Censo Escolar", tabela="mart_escola_indicadores"),
            avisos=["SIGILO_AGREGADO"],
        ),
    )

    def fake_indicadores(request, *, co_entidade, ano=None):
        return resposta

    repository.schools = [school_row()]
    repository.history = [
        history_row(nu_ano_censo=2025, tp_dependencia="4", tp_situacao_funcionamento="1")
    ]
    repository.competidores = [competidor_row()]
    monkeypatch.setattr(routes.dados, "indicadores_escola", fake_indicadores)

    html = _html(client.get(ESCOLA))
    secao = _secao(html)

    texto = traduzir_aviso("SIGILO_AGREGADO")
    assert "sigilo" in texto.lower()
    assert '<div class="aviso">' in secao
    assert f"<p>{texto}</p>" in secao


# -- proibições ----------------------------------------------------------------


def test_eficiencia_sem_style_sem_none_nem_evasao_como_rotulo(client, repository):
    html = _ficha(client, repository)
    secao = _secao(html)

    assert "style=" not in html
    assert "None" not in html
    assert "nan" not in secao.lower()
    assert "evasão" not in secao.lower()
