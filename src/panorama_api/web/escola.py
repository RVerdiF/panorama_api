"""Regras da tela da escola `/app/escolas/{co_entidade}` (card `t_49960786`).

Tudo aqui é **puro**: recebe os objetos do contrato (os mesmos do `/v1`) e
devolve o contexto do template. Nenhum acesso a dado — quem consulta é
`web/dados.py`, chamado pela rota em `web/routes.py`.

Duas decisões moram neste módulo:

1. **Universo de indicadores/competidores.** A comparação municipal só existe
   para escola privada ativa; a decisão sai do item **mais recente** da série de
   `history` (`tp_dependencia == "4"` e `tp_situacao_funcionamento == "1"`).
   Qualquer outro estado — pública, inativa ou campo nulo — não consulta as
   marts privadas (falha fechada: não gasta cota, não inventa seção). Quando a
   escola é privada ativa mas a mart não tem a linha do ano, o `/v1` responde
   404 e a seção diz "não se aplica" — a causa exibida é sempre um texto fixo
   daqui (`conteudo.MOTIVO_SECAO_*`), nunca o detalhe de diagnóstico da API.
2. **Série de matrículas.** O gráfico é SVG inline gerado no servidor
   (`<svg aria-hidden>`) e a leitura assistiva fica com a tabela equivalente:
   ausência de dado é sempre ``sem dado`` com a flag de origem, nunca `0`.
"""

from __future__ import annotations

import json
from math import isfinite
from typing import Any, Mapping, NamedTuple, Protocol, Sequence, TypeVar
from urllib.parse import quote

from markupsafe import Markup

from panorama_api.contract import Etapa
from panorama_api.schemas.common import Meta
from panorama_api.schemas.enem import EnemItem, EnemResponse
from panorama_api.schemas.competitors import Competicao
from panorama_api.schemas.indicators import IndicatorItem
from panorama_api.schemas.schools import (
    EvolutionItem,
    EvolutionResponse,
    HistoryItem,
    HistoryResponse,
    LocationResponse,
    SchoolDetailResponse,
)
from panorama_api.web import PREFIXO_WEB
from panorama_api.web.conteudo import (
    AVISO_SECAO_ENEM,
    DEFINICAO_CONCORRENCIA,
    ESTADOS_AUSENCIA,
    ETAPAS_EFICIENCIA,
    EVOLUCAO_FLAGS,
    EXPLICACAO_ABAIXO_PORTE,
    EXPLICACAO_OFERTA_DESCONHECIDA,
    MOTIVO_EFICIENCIA_BAS_ATU_HAD,
    MOTIVO_EFICIENCIA_BAS_DSU,
    MOTIVO_EFICIENCIA_VALOR_AUSENTE,
    MOTIVO_ANO_AUSENTE,
    MOTIVO_SEM_EVOLUCAO,
    MOTIVO_FORA_DO_UNIVERSO_PRIVADO,
    MOTIVO_MUNICIPIOS_DIFERENTES,
    MOTIVO_RAZAO_BAS_ABAIXO_PORTE,
    MOTIVO_RAZAO_BAS_INCONSISTENTE,
    MOTIVO_RAZAO_BAS_MISSING,
    MOTIVO_RAZAO_BAS_NAO_APLICAVEL,
    MOTIVO_RAZAO_BAS_VALOR,
    MOTIVO_RAZAO_ETAPA_ABAIXO_PORTE,
    MOTIVO_RAZAO_ETAPA_INCONSISTENTE,
    MOTIVO_RAZAO_ETAPA_MISSING,
    MOTIVO_RAZAO_ETAPA_NAO_APLICAVEL,
    MOTIVO_RAZAO_ETAPA_VALOR,
    MOTIVO_SECAO_COMPETIDORES,
    MOTIVO_SECAO_ENEM,
    MOTIVO_SECAO_ESCOLA_INATIVA,
    MOTIVO_SECAO_ESCOLA_PUBLICA,
    MOTIVO_SECAO_INDICADORES,
    MOTIVO_SEM_ANO_COMUM,
    NAO_SE_APLICA,
    MUDANCA_ESTADOS,
    NOTA_GRUPO_ETAPAS,
    NOTA_GRUPO_MODALIDADES,
    NOTA_GRUPO_TOTAL,
    PRESENCA_INDICADORES,
    PRESENCA_TEXTO,
    PRESENCA_TITULO,
    ROTULO_COMPARAR_ENTRADA,
    ROTULO_CADASTRO,
    ROTULO_EFICIENCIA,
    ROTULO_LOCALIZACAO,
    ROTULO_MUDANCAS,
    TITULO_SEM_BASE,
    ROTULO_POSICAO_CRESCIMENTO_MG,
    ROTULO_POSICAO_CRESCIMENTO_MUNICIPIO,
    ROTULO_VISAO_GERAL,
    TEXTO_NESTA_PAGINA,
    TITULO_COMPARACAO,
    TITULO_GRUPO_ETAPAS,
    TITULO_GRUPO_MODALIDADES,
    TITULO_GRUPO_TOTAL,
    UNIVERSOS,
    rotulo_etapa,
    traduzir_aviso,
    traduzir_avisos,
)
from panorama_api.web.filters import (
    SEM_DADO,
    fmt_ano,
    fmt_bruto,
    fmt_contagem,
    fmt_nulo,
)
from panorama_api.web.mercado import barra_share

#: Códigos INEP usados na classificação (os mesmos de `services/schools.py`).
DEPENDENCIA_PRIVADA = "4"
SITUACAO_ATIVA = "1"

#: Rótulos completos dos códigos INEP de dependência administrativa
#: (`TP_DEPENDENCIA`). O código continua visível ao lado; o rótulo é a leitura
#: do código, nunca uma classificação inventada (não existe "não privada": 2 é
#: Estadual, 3 é Municipal, 1 é Federal).
ROTULOS_DEPENDENCIA: dict[str, str] = {
    "1": "Federal",
    "2": "Estadual",
    "3": "Municipal",
    "4": "Privada",
}

#: Rótulos completos dos códigos INEP de situação de funcionamento
#: (`TP_SITUACAO_FUNCIONAMENTO`). "não ativa" colapsava 2 (paralisada) e 3
#: (extinta) no mesmo texto; cada código tem sua leitura.
ROTULOS_SITUACAO: dict[str, str] = {
    "1": "Em atividade",
    "2": "Paralisada",
    "3": "Extinta",
    "4": "Extinta no ano anterior",
}

#: Leitura de código ausente ou fora da tabela INEP — nunca deduzida.
ROTULO_NAO_INFORMADO = "não informado"
ROTULO_NAO_RECONHECIDO = "código não reconhecido"

#: Aviso de `meta.avisos` que muda a leitura dos indicadores comparativos.
AVISO_ABAIXO_PORTE = "IS_ABAIXO_PORTE"
#: Aviso de `meta.avisos` que marca célula sigilosa no agregado (V9-E2). O
#: aviso precisa aparecer na seção de eficiência, nunca ser silenciado.
AVISO_SIGILO_AGREGADO = "SIGILO_AGREGADO"


class CampoMatricula(NamedTuple):
    """Matrícula de uma etapa: campo do contrato + flag de ausência."""

    etapa: Etapa
    campo: str
    flag: str


class CampoRendimento(NamedTuple):
    """Taxa de rendimento: rótulo de tela, campo e flag de ausência."""

    rotulo: str
    campo: str
    flag: str

    @property
    def chave(self) -> str:
        """Chave da coluna no `data-campo` do protótipo (`tx_*` sem o prefixo)."""
        return self.campo.removeprefix("tx_")


#: Matrícula por etapa na ordem do contrato.
MATRICULAS: tuple[CampoMatricula, ...] = (
    CampoMatricula("bas", "qt_mat_bas", "is_qt_mat_bas_missing"),
    CampoMatricula("creche", "qt_mat_creche", "is_qt_mat_creche_missing"),
    CampoMatricula("pre", "qt_mat_pre", "is_qt_mat_pre_missing"),
    CampoMatricula("fund_ai", "qt_mat_fund_ai", "is_qt_mat_fund_ai_missing"),
    CampoMatricula("fund_af", "qt_mat_fund_af", "is_qt_mat_fund_af_missing"),
    CampoMatricula("med", "qt_mat_med", "is_qt_mat_med_missing"),
    CampoMatricula("prof", "qt_mat_prof", "is_qt_mat_prof_missing"),
    CampoMatricula("eja", "qt_mat_eja", "is_qt_mat_eja_missing"),
    CampoMatricula("esp", "qt_mat_esp", "is_qt_mat_esp_missing"),
)

#: Etapa → campo do contrato + flag de ausência, derivado de `MATRICULAS`: o
#: mapa campo/flag não é escrito duas vezes.
CAMPOS_MATRICULA: dict[Etapa, CampoMatricula] = {
    campo.etapa: campo for campo in MATRICULAS
}


class GrupoEtapas(NamedTuple):
    """Grupo semântico da tabela de oferta: título, nota e etapas.

    ``fixa`` marca as etapas que **não** são parcelas comparáveis do grupo: o
    total oficial do Censo (`bas`) fica na posição original quando o leitor
    ordena a tabela no cliente (card `t_ee9b1eec`) — ele não é "mais uma
    etapa" e não pode descer para o meio delas.
    """

    titulo: str
    nota: str
    etapas: tuple[Etapa, ...]
    fixa: bool = False


#: Grupos da tabela "Oferta e matrícula por etapa" (card F11). As linhas não são
#: irmãs somáveis: `bas` é o total oficial do Censo; creche…médio e EJA são
#: parcelas aditivas; `prof` acompanha o médio (o técnico integrado é contado
#: nas duas linhas) e `esp` é modalidade transversal — nenhuma das duas entra na
#: soma. Sem essa separação a escola 31005371 aparecia com 2.061 alunos em 680.
GRUPOS_ETAPAS: tuple[GrupoEtapas, ...] = (
    GrupoEtapas(TITULO_GRUPO_TOTAL, NOTA_GRUPO_TOTAL, ("bas",), fixa=True),
    GrupoEtapas(
        TITULO_GRUPO_ETAPAS,
        NOTA_GRUPO_ETAPAS,
        ("creche", "pre", "fund_ai", "fund_af", "med", "eja"),
    ),
    GrupoEtapas(
        TITULO_GRUPO_MODALIDADES,
        NOTA_GRUPO_MODALIDADES,
        ("prof", "esp"),
    ),
)

#: Rendimento por ano. Nenhum rótulo é "evasão": `tx_aband_*` é taxa de
#: abandono e o proxy de retenção tem rótulo próprio na nota de método.
#: Rótulos literais do protótipo 15/12 (`panorama-escola-escola.html:116-121`).
RENDIMENTO: tuple[CampoRendimento, ...] = (
    CampoRendimento(
        "Aprovação — fund. (total)", "tx_aprov_fund_t", "is_tx_aprov_fund_t_missing"
    ),
    CampoRendimento(
        "Aprovação — anos iniciais", "tx_aprov_fund_ai", "is_tx_aprov_fund_ai_missing"
    ),
    CampoRendimento(
        "Aprovação — anos finais", "tx_aprov_fund_af", "is_tx_aprov_fund_af_missing"
    ),
    CampoRendimento(
        "Aprovação — ensino médio", "tx_aprov_med_t", "is_tx_aprov_med_t_missing"
    ),
    CampoRendimento(
        "Reprovação — fund. (total)",
        "tx_reprov_fund_t",
        "is_tx_reprov_fund_t_missing",
    ),
    CampoRendimento(
        "Abandono — fund. (total)", "tx_aband_fund_t", "is_tx_aband_fund_t_missing"
    ),
)

#: Dimensões do gráfico da série (SVG inline, gerado no servidor).
LARGURA_SVG = 640
ALTURA_SVG = 200
#: Altura mínima de uma barra: zero declarado continua visível (não é lacuna).
ALTURA_MINIMA_BARRA = 2.0


class ComAno(Protocol):
    """Item de série com ano censitário (history, indicators e competitors)."""

    nu_ano_censo: int


ItemT = TypeVar("ItemT", bound=ComAno)


def item_mais_recente(items: Sequence[ItemT]) -> ItemT | None:
    """Item de maior `nu_ano_censo` (a série vem ASC; não confiar só na ordem)."""
    return max(items, key=lambda item: item.nu_ano_censo) if items else None


def pertence_ao_universo_privado(item: HistoryItem | None) -> bool:
    """Escola privada **e** ativa segundo o item mais recente da série.

    Campo ausente nunca é lido como "privada": só o par explícito habilita as
    consultas de indicadores/competidores.
    """
    if item is None:
        return False
    return (
        item.tp_dependencia == DEPENDENCIA_PRIVADA
        and item.tp_situacao_funcionamento == SITUACAO_ATIVA
    )


def aplica_enem(item: HistoryItem | None) -> bool:
    """O bloco ENEM existe para privada ativa **com ensino médio**.

    A decisão sai do item mais recente de `history` (sem consulta): privada
    ativa e `oferta.med is True`. `of_med` é tri-estado — desconhecido (`null`)
    ou oferta ausente não prova ensino médio e cai em "não se aplica" sem
    consultar a rota do ENEM (regra D8 do card `t_0d13e89c`).
    """
    if item is None or not pertence_ao_universo_privado(item):
        return False
    return item.oferta.med is True


def _motivo(flag: bool | None, nome_flag: str) -> str | None:
    return nome_flag if flag else None


def rotulo_dependencia(codigo: str | None) -> str:
    """Leitura do código INEP de dependência (1 Federal … 4 Privada).

    Código ausente é "não informado" e código fora da tabela é "código não
    reconhecido": nenhum dos dois vira "não privada", que colapsaria Federal,
    Estadual e Municipal numa classificação que o INEP não usa.
    """
    if not codigo:
        return ROTULO_NAO_INFORMADO
    return ROTULOS_DEPENDENCIA.get(codigo, ROTULO_NAO_RECONHECIDO)


def rotulo_situacao(codigo: str | None) -> str:
    """Leitura do código INEP de situação de funcionamento.

    Cada código tem seu texto (2 Paralisada e 3 Extinta não são o mesmo estado);
    ausência e código desconhecido também não se confundem.
    """
    if not codigo:
        return ROTULO_NAO_INFORMADO
    return ROTULOS_SITUACAO.get(codigo, ROTULO_NAO_RECONHECIDO)


def _celula(valor: Any, *, motivo: str | None = None, unidade: str = "") -> dict[str, Any]:
    """Célula exibida pelo template: valor, motivo da ausência e unidade."""
    return {"valor": valor, "motivo": motivo, "unidade": unidade}


def serie_matriculas(items: Sequence[HistoryItem]) -> dict[str, Any]:
    """Série de matrícula da educação básica + o SVG do gráfico.

    A tabela (e o gráfico) cobre **todo ano entre o primeiro e o último da
    série**, não só os anos que têm registro: um ano censitário ausente da
    fonte continua visível com ``sem dado (ano ausente na fonte)``. Sem isso a
    lacuna desaparece e o leitor lê a série como se fosse contínua (e nunca
    como ``0``).

    `svg` é ``None`` quando não há **nenhum** ano com matrícula observada: o
    template mostra "sem dado" em vez de um gráfico de zeros.
    """
    pontos = _pontos_da_serie(items)
    return {"pontos": pontos, "svg": svg_serie(pontos), "ilha": _ilha_serie(pontos)}


def _ilha_serie(pontos: Sequence[dict[str, Any]]) -> Markup:
    """Ilha JSON da série para hidratação no cliente (`static/app.js`).

    ``{"anos": [...], "valores": [...]}`` com os números do SSR — ``null``
    onde falta dado, nunca ``0``. O `app.js` lê a ilha por
    ``JSON.parse(textContent)`` dentro da `section#serie` e desenha linha/área
    com dica `aria-live`; sem ilha válida, ele usa a tabela SSR da seção.
    O JSON nasce só de inteiros/`None` (`json.dumps`), então o ``Markup`` é
    seguro sem escape adicional.
    """
    anos = [int(ponto["ano"]) for ponto in pontos]
    valores = [
        int(ponto["valor"]) if ponto["valor"] is not None else None
        for ponto in pontos
    ]
    return Markup(json.dumps({"anos": anos, "valores": valores}))


def _pontos_da_serie(items: Sequence[HistoryItem]) -> list[dict[str, Any]]:
    """Um ponto por ano do intervalo da série, com o registro quando existir."""
    registros = {item.nu_ano_censo: item for item in items}
    if not registros:
        return []
    primeiro, ultimo = min(registros), max(registros)
    pontos: list[dict[str, Any]] = []
    for ano in range(primeiro, ultimo + 1):
        item = registros.get(ano)
        pontos.append(
            {
                "ano": ano,
                "valor": item.qt_mat_bas if item is not None else None,
                "motivo": (
                    _motivo(item.is_qt_mat_bas_missing, "is_qt_mat_bas_missing")
                    if item is not None
                    else MOTIVO_ANO_AUSENTE
                ),
            }
        )
    _acrescentar_variacoes(pontos)
    return pontos


def _acrescentar_variacoes(pontos: list[dict[str, Any]]) -> None:
    """Variação ano a ano de cada ponto (card V2 `t_cbd54a92`).

    Compara cada ano observado com o **ano observado anterior** (não o ano
    anterior no calendário): uma lacuna no meio da série não transforma a
    variação seguinte numa taxa contra zero. Sem ano anterior observado, ou com
    base zero, a variação é ``None`` — nunca ``0`` nem ``100%`` inventado.
    """
    anterior: int | None = None
    for ponto in pontos:
        valor = ponto["valor"]
        if valor is None or anterior is None or not anterior:
            ponto["variacao"] = None
        else:
            ponto["variacao"] = (valor - anterior) / anterior * 100
        if valor is not None:
            anterior = valor


# -- ficha consolidada (V2 `t_cbd54a92`): KPIs, posição e ranking municipal ---


def texto_variacao(pct: float | None) -> str:
    """Variação anual com sinal tipográfico; ausência continua ``sem dado``."""
    if pct is None:
        return SEM_DADO
    return f"{'+' if pct >= 0 else '−'}{fmt_nulo(abs(pct))}%"


def _classe_variacao(pct: float | None) -> str:
    """Classe de cor do valor: ``var-pos``/``var-neg``; vazio quando sem dado."""
    if pct is None:
        return ""
    return "var-pos" if pct >= 0 else "var-neg"


def total_privadas_ativas(competicao: Competicao | None) -> int | None:
    """Privadas ativas do município/ano contando a própria escola.

    `n_concorrentes_privados_municipio` exclui esta escola; a posição ("de N
    escolas privadas ativas") conta todas. ``None`` quando a base não traz a
    contagem — nunca ``1`` por suposição.
    """
    if competicao is None or competicao.n_concorrentes_privados_municipio is None:
        return None
    return competicao.n_concorrentes_privados_municipio + 1


def kpis_da_escola(
    *,
    recente: HistoryItem | None,
    item: IndicatorItem | None,
    competicao: Competicao | None,
) -> list[dict[str, Any]]:
    """Os quatro KPIs do topo da ficha (card V2 `t_cbd54a92`).

    Matrícula BAS do ano recente, variação anual, posição municipal por
    matrícula e o gap para o líder. Cada número sai da resposta de indicadores
    quando ela existe; a matrícula cai na série (`history`) quando não há linha
    na mart. Ausência é sempre ``sem dado``, nunca ``0``.
    """
    ano = getattr(recente, "nu_ano_censo", None)
    qt_mat = (
        getattr(item, "qt_mat_bas", None)
        if item is not None
        else getattr(recente, "qt_mat_bas", None)
    )
    prev = getattr(item, "prev_qt_mat_bas", None) if item is not None else None
    variacao = getattr(item, "crescimento_yoy_pct", None) if item is not None else None
    if variacao is None and qt_mat is not None and prev:
        variacao = (qt_mat - prev) / prev * 100

    rank = competicao.rank_mat_bas_municipio if competicao is not None else None
    total = total_privadas_ativas(competicao)
    gap = competicao.gap_mat_bas_para_lider if competicao is not None else None
    lider = competicao.lider_no_entidade if competicao is not None else None
    lider_mat = competicao.lider_qt_mat_bas if competicao is not None else None

    if gap is None:
        nota_gap = SEM_DADO
    elif gap == 0:
        nota_gap = "a escola é a maior do município"
    elif lider:
        nota_gap = f"matrículas atrás de {lider}"
        if lider_mat is not None:
            nota_gap += f" ({fmt_nulo(lider_mat)} matrículas)"
    else:
        nota_gap = "escola líder do município sem nome publicado"

    return [
        {
            "rotulo": f"Matrícula {fmt_ano(ano)}",
            "valor": fmt_nulo(qt_mat),
            "classe": "",
            "nota": "educação básica · total oficial do Censo",
        },
        {
            "rotulo": "Variação anual",
            "valor": texto_variacao(variacao),
            "classe": _classe_variacao(variacao),
            "nota": (
                f"matrícula vs. {fmt_ano(ano - 1)}"
                if variacao is not None and ano is not None
                else "sem ano anterior observado para comparar"
            ),
        },
        {
            "rotulo": "Posição no município",
            "valor": f"{rank}.º" if rank is not None else SEM_DADO,
            "classe": "",
            "nota": (
                f"de {total} escolas privadas ativas"
                if total is not None
                else "sem comparação municipal para este ano"
            ),
        },
        {
            "rotulo": "Gap para o líder",
            "valor": "lidera" if gap == 0 else fmt_nulo(gap),
            "classe": "",
            "nota": nota_gap,
        },
    ]


def posicao_crescimento(
    *, item: IndicatorItem | None, total: int | None
) -> dict[str, Any]:
    """Posições por **crescimento** (município e MG) para a lista de posição.

    `rank_crec_*` é posição por crescimento anual da matrícula, não por
    matrícula nem de creche (`conteudo.ROTULO_POSICAO_CRESCIMENTO_*`).
    """
    return {
        "municipio": {
            "rank": getattr(item, "rank_crec_municipio", None),
            "total": total,
        },
        "mg": {"rank": getattr(item, "rank_crec_mg", None), "total": None},
    }


def ranking_municipal(
    *,
    cabecalho: Mapping[str, Any],
    item: IndicatorItem | None,
    competicao: Competicao | None,
) -> dict[str, Any]:
    """Ranking municipal por matrícula reduzido à **própria escola**.

    `mart_competidores` publica contagens e a posição da escola, mas **não** a
    lista nominal de concorrentes (ver `schemas/competitors.py`). Por isso o
    `<ul class="ranking">` traz só a linha desta escola, com a posição, o nome
    (link para a ficha) e a matrícula; a lista completa vive no ranking de share
    do mercado (`/app/mercados/{co}/escolas`), que é quem consulta
    `mart_market_share`. Inventar as demais linhas não é uma opção.
    """
    rank = competicao.rank_mat_bas_municipio if competicao is not None else None
    qt_mat = (
        getattr(item, "qt_mat_bas", None)
        if item is not None
        else None
    )
    share = getattr(item, "share_privado_pct", None) if item is not None else None
    linhas: list[dict[str, Any]] = []
    if rank is not None or qt_mat is not None:
        linhas.append(
            {
                "posicao": rank,
                "id_entidade": cabecalho["co_entidade"],
                "no_entidade": cabecalho.get("no_entidade"),
                "matricula": qt_mat,
                "share_privado_pct": share,
                "barra": barra_share(share),
                "destaque": True,
            }
        )
    return {
        "linhas": linhas,
        "total": total_privadas_ativas(competicao),
        "co_municipio": cabecalho.get("co_municipio"),
    }


def contexto_concorrencia_na_ficha(
    *,
    item: IndicatorItem | None,
    competicao: Competicao | None,
    cabecalho: Mapping[str, Any],
    aviso_abaixo_porte: bool,
) -> dict[str, Any]:
    """Bloco ``#concorrencia`` da ficha: posição por crescimento e ranking."""
    total = total_privadas_ativas(competicao)
    return {
        "indicador": item,
        "competicao": competicao,
        "posicao": posicao_crescimento(item=item, total=total),
        "rotulo_posicao_municipio": ROTULO_POSICAO_CRESCIMENTO_MUNICIPIO,
        "rotulo_posicao_mg": ROTULO_POSICAO_CRESCIMENTO_MG,
        "ranking": ranking_municipal(
            cabecalho=cabecalho, item=item, competicao=competicao
        ),
        "definicao_concorrencia": DEFINICAO_CONCORRENCIA,
        "aviso_abaixo_porte": aviso_abaixo_porte,
        "texto_abaixo_porte": EXPLICACAO_ABAIXO_PORTE,
        "motivo_sem_comparacao": (
            None
            if competicao is not None
            else MOTIVO_SECAO_COMPETIDORES
        ),
    }



# -- eficiência por etapa (V9-E2 `t_93b90712`) --------------------------------
#
# Tudo sai do MESMO `IndicatorItem` já consultado por E1 (`/indicators`): nenhuma
# consulta nova no web, nenhum número inventado. ATU/HAD/DSU são valores oficiais
# do INEP por etapa; a razão alunos/docente sai exata para o total BAS e
# **aproximada** por etapa (`fato_escola_etapa_ano`, pass-through do serving no
# mesmo item — o docente que leciona em várias etapas é contado em cada uma,
# nota `eficiencia_etapa_aproximacao`). Ausência nunca vira zero: cada célula
# carrega estado + marca + motivo no `title`, no markup do `celulaEscolar` do
# protótipo.


def _fmt_medida(valor: float, casas: int = 1, sufixo: str = "") -> str:
    """Número de medida no formato de tela (vírgula decimal, ``h``/``%``)."""
    return f"{float(valor):.{casas}f}".replace(".", ",") + sufixo


def _celula_valor(texto: str, *, motivo: str | None = None) -> dict[str, Any]:
    """Célula de valor publicado (`span.estado[data-estado="valor"]`)."""
    return {"estado": "valor", "marca": "", "texto": texto, "motivo": motivo}


def _celula_ausencia(estado: str, *, motivo: str | None = None) -> dict[str, Any]:
    """Célula de estado de ausência: marca + texto literais do protótipo."""
    marca, texto = ESTADOS_AUSENCIA[estado]
    return {"estado": estado, "marca": marca, "texto": texto, "motivo": motivo}


def _celula_taxa(
    valor: Any,
    flag: Any,
    nome_flag: str,
    *,
    casas: int = 1,
    sufixo: str = "",
) -> dict[str, Any]:
    """ATU/HAD/DSU: valor quando presente e a flag `_missing` não é true.

    Flag true → ``sem-dado`` com a flag no `title`; valor nulo sem flag → 
    ``sem-dado`` com motivo ``valor ausente``. `null` **nunca** vira ``0``.
    """
    if flag is True:
        return _celula_ausencia("sem-dado", motivo=nome_flag)
    if valor is None:
        return _celula_ausencia(
            "sem-dado", motivo=MOTIVO_EFICIENCIA_VALOR_AUSENTE
        )
    return _celula_valor(_fmt_medida(valor, casas, sufixo))


def _celula_razao_bas(item: IndicatorItem) -> dict[str, Any]:
    """Razão alunos/docente BAS: 4 flags exclusivas com precedência fixa.

    Ordem: sem dado → não se aplica → inconsistente → abaixo do porte. Só com
    todas as flags falsas/nulas e valor não nulo a célula é `valor` (2 casas).
    O nome da flag de origem viaja no `title` da célula.
    """
    valor = getattr(item, "razao_alunos_docente", None)
    if getattr(item, "is_razao_alunos_docente_missing", None) is True:
        return _celula_ausencia("sem-dado", motivo=MOTIVO_RAZAO_BAS_MISSING)
    if getattr(item, "is_razao_alunos_docente_nao_aplicavel", None) is True:
        return _celula_ausencia("nao-aplicavel", motivo=MOTIVO_RAZAO_BAS_NAO_APLICAVEL)
    if getattr(item, "is_razao_alunos_docente_inconsistente", None) is True:
        return _celula_ausencia("inconsistente", motivo=MOTIVO_RAZAO_BAS_INCONSISTENTE)
    if getattr(item, "is_razao_alunos_docente_abaixo_porte", None) is True:
        return _celula_ausencia("abaixo-porte", motivo=MOTIVO_RAZAO_BAS_ABAIXO_PORTE)
    if valor is None:
        return _celula_ausencia("sem-dado", motivo=MOTIVO_EFICIENCIA_VALOR_AUSENTE)
    return _celula_valor(_fmt_medida(valor, 2), motivo=MOTIVO_RAZAO_BAS_VALOR)


def _celula_razao_etapa(item: IndicatorItem, etapa: str) -> dict[str, Any]:
    """Razão alunos/docente **aproximada** da etapa: mesma precedência do BAS.

    Ordem: sem dado → não se aplica → inconsistente → abaixo do porte → valor
    (2 casas). Só o valor publicado vira número; `null` nunca vira `0`. O nome
    da flag de origem (`..._aprox_<etapa>_<sufixo>`) viaja no `title`.
    """
    valor = getattr(item, f"razao_alunos_docente_aprox_{etapa}", None)
    if getattr(item, f"is_razao_alunos_docente_aprox_{etapa}_missing", None) is True:
        return _celula_ausencia(
            "sem-dado", motivo=MOTIVO_RAZAO_ETAPA_MISSING.format(etapa=etapa)
        )
    if (
        getattr(item, f"is_razao_alunos_docente_aprox_{etapa}_nao_aplicavel", None)
        is True
    ):
        return _celula_ausencia(
            "nao-aplicavel",
            motivo=MOTIVO_RAZAO_ETAPA_NAO_APLICAVEL.format(etapa=etapa),
        )
    if (
        getattr(item, f"is_razao_alunos_docente_aprox_{etapa}_inconsistente", None)
        is True
    ):
        return _celula_ausencia(
            "inconsistente",
            motivo=MOTIVO_RAZAO_ETAPA_INCONSISTENTE.format(etapa=etapa),
        )
    if (
        getattr(item, f"is_razao_alunos_docente_aprox_{etapa}_abaixo_porte", None)
        is True
    ):
        return _celula_ausencia(
            "abaixo-porte",
            motivo=MOTIVO_RAZAO_ETAPA_ABAIXO_PORTE.format(etapa=etapa),
        )
    if valor is None:
        return _celula_ausencia("sem-dado", motivo=MOTIVO_EFICIENCIA_VALOR_AUSENTE)
    return _celula_valor(_fmt_medida(valor, 2), motivo=MOTIVO_RAZAO_ETAPA_VALOR)


def _presenca_eficiencia(item: IndicatorItem) -> list[dict[str, Any]]:
    """Presença tri-estado dos indicadores oficiais (`possui_atu/had/dsu`)."""
    itens: list[dict[str, Any]] = []
    for chave, nome, campo in PRESENCA_INDICADORES:
        valor = getattr(item, campo, None)
        if valor is True:
            estado = "sim"
        elif valor is False:
            estado = "nao"
        else:
            estado = "desconhecido"
        itens.append(
            {
                "nome": nome,
                "estado": estado,
                "texto": PRESENCA_TEXTO[estado],
                "titulo": PRESENCA_TITULO[estado],
            }
        )
    return itens


def _linha_eficiencia(
    item: IndicatorItem, chave: str, rotulo: str
) -> dict[str, Any]:
    """Uma linha da tabela de eficiência: ATU, HAD, DSU e razão."""
    if chave == "bas":
        atu = _celula_ausencia("nao-aplicavel", motivo=MOTIVO_EFICIENCIA_BAS_ATU_HAD)
        had = _celula_ausencia("nao-aplicavel", motivo=MOTIVO_EFICIENCIA_BAS_ATU_HAD)
        dsu = _celula_ausencia("nao-aplicavel", motivo=MOTIVO_EFICIENCIA_BAS_DSU)
        razao = _celula_razao_bas(item)
    else:
        atu = _celula_taxa(
            getattr(item, f"atu_media_alunos_turma_{chave}", None),
            getattr(item, f"is_atu_media_alunos_turma_{chave}_missing", None),
            f"is_atu_media_alunos_turma_{chave}_missing",
        )
        had = _celula_taxa(
            getattr(item, f"had_media_horas_aula_{chave}", None),
            getattr(item, f"is_had_media_horas_aula_{chave}_missing", None),
            f"is_had_media_horas_aula_{chave}_missing",
            sufixo=" h",
        )
        dsu = _celula_taxa(
            getattr(item, f"dsu_pct_docentes_superior_{chave}", None),
            getattr(item, f"is_dsu_pct_docentes_superior_{chave}_missing", None),
            f"is_dsu_pct_docentes_superior_{chave}_missing",
            sufixo="%",
        )
        # Razão alunos/docente por etapa: aproximação (o docente que leciona em
        # várias etapas é contado em cada uma), pass-through de
        # `fato_escola_etapa_ano` no próprio item do `/indicators`.
        razao = _celula_razao_etapa(item, chave)
    return {
        "chave": chave,
        "rotulo": rotulo,
        "classe": "linha-bas" if chave == "bas" else "",
        "atu": atu,
        "had": had,
        "dsu": dsu,
        "razao": razao,
    }


def contexto_eficiencia(
    item: IndicatorItem | None,
    *,
    motivo: str | None = None,
    aviso_sigilo: bool = False,
) -> dict[str, Any]:
    """Bloco ``section#eficiencia`` da ficha — mesma leitura do `/indicators`.

    ``item`` é o indicador mais recente já consultado por E1. Quando ele não
    existe (escola pública/inativa, ou privada ativa sem linha na mart), a
    seção existe com o id `#eficiencia` — âncora válida do subnav — e mostra
    só "não se aplica" com o motivo, sem renderizar tabela/legenda/nota. O
    sigilo agregado (`SIGILO_AGREGADO` em `meta.avisos`) vira aviso visível na
    seção, com a tradução humana de `conteudo.traduzir_aviso`.
    """
    if item is None:
        return {
            "motivo_eficiencia": motivo or MOTIVO_SECAO_INDICADORES,
            "eficiencia": None,
            "aviso_sigilo_eficiencia": False,
            "texto_aviso_sigilo": None,
        }
    return {
        "motivo_eficiencia": None,
        "eficiencia": {
            "presenca": _presenca_eficiencia(item),
            "linhas": [
                _linha_eficiencia(item, chave, rotulo)
                for chave, rotulo in ETAPAS_EFICIENCIA
            ],
        },
        "aviso_sigilo_eficiencia": aviso_sigilo,
        "texto_aviso_sigilo": (
            traduzir_aviso(AVISO_SIGILO_AGREGADO) if aviso_sigilo else None
        ),
    }


def _celula_mudanca(valor: bool | None) -> dict[str, Any]:
    """Flag de mudança tri-estado: ``true``/``false``/``null``, sem truthiness.

    `null` **nunca** vira ``false`` nem "igual": é ``sem-base`` com o ``title``
    que explica a ausência de comparação. A flag chega pronta do contrato
    (`flg_oferta_mudou` inclui a regra 2024→2025 da API) — nada é recalculado
    aqui.
    """
    if valor is True:
        estado = "mudou"
    elif valor is False:
        estado = "igual"
    else:
        estado = "sem-base"
    marca, texto = MUDANCA_ESTADOS[estado]
    return {
        "estado": estado,
        "marca": marca,
        "texto": texto,
        "titulo": TITULO_SEM_BASE if estado == "sem-base" else None,
    }


def _linha_mudancas(item: EvolutionItem) -> dict[str, Any]:
    """Linha do ano no painel `#mudancas`: ano + as 6 flags na ordem do protótipo."""
    return {
        "ano": item.nu_ano_censo,
        "flags": [
            _celula_mudanca(getattr(item, campo, None))
            for campo, _rotulo in EVOLUCAO_FLAGS
        ],
    }


def contexto_mudancas(evolucao: EvolutionResponse | None) -> dict[str, Any]:
    """Bloco ``section#mudancas`` da ficha — flags tri-estado do `/evolution`.

    ``evolucao`` é a resposta de `dados.evolucao_escola` (já consultada uma vez
    por render, para toda escola). Sem série (ou 404 de escola em MG sem linha
    no mart), a seção existe com o id `#mudancas` — âncora válida do subnav — e
    mostra "sem dado" explicado, nunca zero nem tabela vazia.
    """
    itens = list(evolucao.data.items) if evolucao is not None else []
    if not itens:
        return {"mudancas": None, "motivo_mudancas": MOTIVO_SEM_EVOLUCAO}
    linhas = [
        _linha_mudancas(item)
        for item in sorted(itens, key=lambda item: item.nu_ano_censo)
    ]
    return {"mudancas": {"linhas": linhas}, "motivo_mudancas": None}


# -- localização (V9-E4 `t_6ca43b7f`) ----------------------------------------
#
# Tudo sai de `dados.localizacao_escola` (`/v1/schools/{id}/location`). O
# protótipo 15/12 não tem mapa embutido: a seção não carrega tile, iframe,
# script nem domínio externo de mapa (CSP inalterada) e a ação é um link para
# o OpenStreetMap quando `is_geolocalizada` é verdadeiro. Ausência é
# `sem dado` — nunca `0`, nunca `None`.

#: Tradução da precisão do geocode do protótipo (`app.js` do design). Código
#: fora da tabela sai cru, como no protótipo (`{...}[v] || v`).
PRECISAO_GEOCODE: dict[str, str] = {
    "house": "endereço (casa)",
    "street": "logradouro",
    "locality": "localidade",
    "city": "município",
}


def _texto_localizacao(valor: Any) -> str | None:
    """``String(valor)`` do protótipo; ausência (``None``/``""``/NaN) → ``None``.

    ``None`` vira ``<span class="sem-dado">sem dado</span>`` no template —
    nunca ``0`` e nunca o texto ``"None"``. Número segue o ``String()`` do
    JavaScript: float integral não ganha casas (``-20.0`` → ``-20``).
    """
    if valor is None:
        return None
    if isinstance(valor, str):
        return valor if valor != "" else None
    if isinstance(valor, bool):
        return "true" if valor else "false"
    if isinstance(valor, float):
        if not isfinite(valor):
            return None
        if valor.is_integer():
            return str(int(valor))
    return str(valor)


def _confianca_localizacao(valor: float | None) -> str | None:
    """Confiança com 2 casas no formato de tela (``0,92``); ausência → ``None``."""
    if valor is None or valor == "":
        return None
    if isinstance(valor, float) and not isfinite(valor):
        return None
    return f"{float(valor):.2f}".replace(".", ",")


def _precisao_localizacao(valor: Any) -> str | None:
    """Precisão do geocode traduzida para os 4 rótulos; desconheceu, sai cru."""
    texto = _texto_localizacao(valor)
    if texto is None:
        return None
    return PRECISAO_GEOCODE.get(texto, texto)


def _url_openstreetmap(latitude: Any, longitude: Any) -> str | None:
    """URL do OSM com o escape equivalente ao ``encodeURIComponent``.

    A âncora ``#map=16/lat/lon`` não vai ao servidor; o ``&`` entre ``mlat``
    e ``mlon`` é escapado como ``&amp;`` pelo autoescape do Jinja.
    """
    lat = _texto_localizacao(latitude)
    lon = _texto_localizacao(longitude)
    if lat is None or lon is None:
        return None
    # encodeURIComponent preserva `- . _ ~ ! * ' ( )`; coordenada só usa `- .` e dígitos.
    lat_q = quote(lat, safe="-._~!*'()")
    lon_q = quote(lon, safe="-._~!*'()")
    return (
        f"https://www.openstreetmap.org/?mlat={lat_q}&mlon={lon_q}"
        f"#map=16/{lat}/{lon}"
    )


def contexto_localizacao(
    localizacao: LocationResponse | None,
) -> dict[str, Any]:
    """Bloco ``section#localizacao`` da ficha — espelha o `app.js` do design.

    ``localizacao`` é a resposta de `dados.localizacao_escola` (2 leituras:
    `school_exists` + `get_school_location`). Sem resposta (escola sem linha
    em MG, 404), a seção existe com o id `#localizacao` — âncora válida do
    subnav — e toda linha vira `sem dado`; nenhum bloco novo é inventado. O
    link para o OpenStreetMap só aparece com `is_geolocalizada` verdadeiro e
    as duas coordenadas presentes: a seção não carrega tile, iframe, script
    nem domínio externo de mapa (CSP inalterada).
    """
    dados = localizacao.data if localizacao is not None else None
    geo = getattr(dados, "is_geolocalizada", None) is True
    latitude = _texto_localizacao(getattr(dados, "latitude", None))
    longitude = _texto_localizacao(getattr(dados, "longitude", None))
    tem_coordenada = geo and latitude is not None and longitude is not None
    revisao_bruta = getattr(dados, "needs_review", None)
    revisao = _texto_localizacao(revisao_bruta) if revisao_bruta else None
    return {
        "localizacao": {
            "endereco_origem": _texto_localizacao(
                getattr(dados, "endereco_origem", None)
            ),
            "ano_endereco_origem": _texto_localizacao(
                getattr(dados, "ano_endereco_origem", None)
            ),
            "latitude": latitude,
            "longitude": longitude,
            "precisao": _precisao_localizacao(
                getattr(dados, "geocode_precision", None)
            ),
            "confianca": _confianca_localizacao(
                getattr(dados, "confidence_score", None)
            ),
            "geocoder": _texto_localizacao(getattr(dados, "geocoder", None)),
            "geolocalizada": "sim" if geo else None,
            "coord": f"{latitude}, {longitude}" if tem_coordenada else None,
            "url_osm": (
                _url_openstreetmap(latitude, longitude) if tem_coordenada else None
            ),
            "needs_review": revisao,
        }
    }


# -- detalhe cadastral (V9-E5 `t_17f925e0`) ----------------------------------
#
# Espelha o `iniciarEscola` → `cadastro-conteudo` do `app.js` do design: os 5
# grupos e as 29 linhas `<dt>/<dd class="cad-dd">` cobrem as 31 colunas de
# resposta de `dim_escola` (Identificação combina `sg_uf · co_uf` e
# `no_municipio · co_municipio`; `no_escola_busca` é filtro interno da busca e
# fica fora). `null`/ausente/vazio é `não informado` — nunca zero, nunca
# "sem mantenedora"; booleano é tri-estado `sim`/`não`/`desconhecido`; as nove
# flags `of_*` vêm de `data.oferta` do próprio detalhe (sem reconsultar
# `history`).

#: Rótulos INEP de categoria da escola privada (código → leitura).
ROTULOS_CATEGORIA_PRIVADA: dict[str, str] = {
    "1": "Particular",
    "2": "Comunitária",
    "3": "Confessional",
    "4": "Filantrópica",
}
#: Rótulos INEP de localização (código → leitura).
ROTULOS_LOCALIZACAO: dict[str, str] = {
    "1": "Urbana",
    "2": "Rural",
}
#: Rótulo INEP de localização diferenciada: só o código `0` tem mapa no
#: contrato; os demais códigos saem crus (o protótipo não inventa mapa).
ROTULOS_LOCALIZACAO_DIFERENCIADA: dict[str, str] = {
    "0": "Não se aplica",
}
#: Nome de tela e campo da oferta (`of_*`) na ordem do protótipo.
OFERTA_FLAGS_CADASTRO: tuple[tuple[str, str], ...] = (
    ("of_bas", "Total oficial (BAS)"),
    ("of_creche", "Creche"),
    ("of_pre", "Pré-escola"),
    ("of_fund_ai", "Fund. I"),
    ("of_fund_af", "Fund. II"),
    ("of_med", "Ensino médio"),
    ("of_prof", "Profissional"),
    ("of_eja", "EJA"),
    ("of_esp", "Especial"),
)


def _combinar_cadastro(primeiro: Any, segundo: Any) -> str | None:
    """Valor combinado `a · b` (UF, município) sem concatenar ``None``.

    Um dos lados ausente não vira ``"MG · None"``: mostra só o lado presente;
    os dois ausentes viram ``None`` (``não informado`` no template).
    """
    partes = [
        texto
        for texto in (_texto_localizacao(primeiro), _texto_localizacao(segundo))
        if texto is not None
    ]
    return " · ".join(partes) if partes else None


def _formatar_cnpj(valor: Any) -> str | None:
    """CNPJ de 14 dígitos → ``00.000.000/0000-00``; inválido sai cru.

    Ausência (``None``/``""``) continua ``None`` (``não informado``): documento
    inválido nunca é completado nem zerado.
    """
    texto = _texto_localizacao(valor)
    if texto is None:
        return None
    digitos = "".join(caractere for caractere in texto if caractere.isdigit())
    if len(digitos) != 14:
        return texto
    return (
        f"{digitos[0:2]}.{digitos[2:5]}.{digitos[5:8]}/"
        f"{digitos[8:12]}-{digitos[12:14]}"
    )


def _com_rotulo_inep(valor: Any, mapa: Mapping[str, str]) -> str | None:
    """Código INEP + rótulo completo quando há mapa; código cru se não há."""
    texto = _texto_localizacao(valor)
    if texto is None:
        return None
    rotulo = mapa.get(texto)
    return f"{texto} — {rotulo}" if rotulo else texto


def _sim_nao_desconhecido(valor: Any) -> str:
    """Booleano tri-estado do cadastro: ``sim`` / ``não`` / ``desconhecido``."""
    if valor is True:
        return "sim"
    if valor is False:
        return "não"
    return "desconhecido"


def _linha_cadastro(rotulo: str, valor: Any) -> dict[str, Any]:
    """Linha `<dt>/<dd class="cad-dd">` de valor textual (ou ``None``)."""
    return {"rotulo": rotulo, "valor": valor}


def _linha_oferta_cadastro(campo: str, rotulo: str, oferta: Any) -> dict[str, Any]:
    """Linha `of_*`: `dt` nome + `(campo)`; `dd` com o tri-estado da oferta."""
    return {
        "rotulo": rotulo,
        "campo": campo,
        "oferta": getattr(oferta, campo.removeprefix("of_"), None),
    }


def contexto_cadastro(
    detalhe: SchoolDetailResponse | None,
) -> dict[str, Any]:
    """Bloco ``section#cadastro`` da ficha — 5 grupos, 29 linhas, 31 colunas.

    ``detalhe`` é a resposta de `dados.detalhe_escola` (`/v1/schools/{id}`, 1
    leitura de `dim_escola`). Sem resposta (404 do detalhe), ``cadastro`` é
    ``None`` e a seção mantém o id `#cadastro`/o container literal, com a nota
    "sem dado" — nunca derruba a página.
    """
    if detalhe is None:
        return {"cadastro": None}
    dados = detalhe.data
    grupos = [
        {
            "titulo": "Identificação",
            "nota": "colunas de dim_escola",
            "linhas": [
                _linha_cadastro(
                    "Código INEP (co_entidade)",
                    _texto_localizacao(dados.co_entidade),
                ),
                _linha_cadastro(
                    "Nome (no_entidade)",
                    _texto_localizacao(dados.no_entidade),
                ),
                _linha_cadastro(
                    "UF (sg_uf · co_uf)",
                    _combinar_cadastro(dados.sg_uf, dados.co_uf),
                ),
                _linha_cadastro(
                    "Município (no_municipio · co_municipio)",
                    _combinar_cadastro(dados.no_municipio, dados.co_municipio),
                ),
                _linha_cadastro(
                    "Distrito (co_distrito)",
                    _texto_localizacao(dados.co_distrito),
                ),
            ],
        },
        {
            "titulo": "Cadastro",
            "nota": "códigos INEP preservados",
            "linhas": [
                _linha_cadastro(
                    "Dependência (tp_dependencia)",
                    _com_rotulo_inep(
                        dados.tp_dependencia, ROTULOS_DEPENDENCIA
                    ),
                ),
                _linha_cadastro(
                    "Categoria privada (tp_categoria_escola_privada)",
                    _com_rotulo_inep(
                        dados.tp_categoria_escola_privada,
                        ROTULOS_CATEGORIA_PRIVADA,
                    ),
                ),
                _linha_cadastro(
                    "Localização (tp_localizacao)",
                    _com_rotulo_inep(dados.tp_localizacao, ROTULOS_LOCALIZACAO),
                ),
                _linha_cadastro(
                    "Localização diferenciada (tp_localizacao_diferenciada)",
                    _com_rotulo_inep(
                        dados.tp_localizacao_diferenciada,
                        ROTULOS_LOCALIZACAO_DIFERENCIADA,
                    ),
                ),
                _linha_cadastro(
                    "Situação (tp_situacao_funcionamento)",
                    _com_rotulo_inep(
                        dados.tp_situacao_funcionamento, ROTULOS_SITUACAO
                    ),
                ),
            ],
        },
        {
            "titulo": "Mantenedora e CNPJ",
            "nota": "null ≡ não informado",
            "linhas": [
                _linha_cadastro(
                    "CNPJ da escola (nu_cnpj_escola_privada)",
                    _formatar_cnpj(dados.nu_cnpj_escola_privada),
                ),
                _linha_cadastro(
                    "CNPJ completo da mantenedora (cnpj_completo_mantenedora)",
                    _formatar_cnpj(dados.cnpj_completo_mantenedora),
                ),
                _linha_cadastro(
                    "CNPJ raiz da mantenedora (cnpj_raiz_mantenedora)",
                    _texto_localizacao(dados.cnpj_raiz_mantenedora),
                ),
                _linha_cadastro(
                    "CNPJ genérico (is_cnpj_generic)",
                    _sim_nao_desconhecido(dados.is_cnpj_generic),
                ),
                _linha_cadastro(
                    "CNPJ da mantenedora ausente (is_cnpj_mantenedora_missing)",
                    _sim_nao_desconhecido(dados.is_cnpj_mantenedora_missing),
                ),
            ],
        },
        {
            "titulo": "Série e oferta",
            "nota": "resumo da série e flags of_*",
            "linhas": [
                _linha_cadastro(
                    "Ano de referência (nu_ano_ultimo_registro)",
                    _texto_localizacao(dados.nu_ano_ultimo_registro),
                ),
                _linha_cadastro(
                    "Primeiro ano da série (ano_primeiro_registro)",
                    _texto_localizacao(dados.ano_primeiro_registro),
                ),
                _linha_cadastro(
                    "Último ano da série (ano_ultimo_registro)",
                    _texto_localizacao(dados.ano_ultimo_registro),
                ),
                _linha_cadastro(
                    "Anos na série (n_anos_serie)",
                    _texto_localizacao(dados.n_anos_serie),
                ),
                _linha_cadastro(
                    "Oferta desconhecida (is_oferta_desconhecida)",
                    _sim_nao_desconhecido(dados.is_oferta_desconhecida),
                ),
            ],
        },
        {
            "titulo": "Oferta — flags of_*",
            "nota": "mesmos valores do bloco Oferta por etapa",
            "linhas": [
                _linha_oferta_cadastro(campo, rotulo, dados.oferta)
                for campo, rotulo in OFERTA_FLAGS_CADASTRO
            ],
        },
    ]
    return {"cadastro": {"grupos": grupos}}


def _valor_bruto(valor: int) -> str:
    """Número inteiro no formato de tela (milhar com ponto)."""
    return f"{valor:,}".replace(",", ".")


#: Áreas do ENEM na ordem das colunas do protótipo: (campo da média, campo do
#: N de notas da área). O piso N ≥ 10 e as flags são do mart — o front não
#: reaplica a regra; `null` nunca vira `0`.
ENEM_AREAS: tuple[tuple[str, str], ...] = (
    ("media_cn", "qt_nota_cn"),
    ("media_ch", "qt_nota_ch"),
    ("media_lc", "qt_nota_lc"),
    ("media_mt", "qt_nota_mt"),
    ("media_redacao", "qt_nota_redacao"),
)

#: Títulos dos estados de ausência do ENEM (copy do card `t_0d13e89c`).
TITULO_ENEM_SEM_PARTICIPANTE = "sem participante no ENEM"
TITULO_ENEM_ABAIXO_PISO = "piso de 10 participantes (N de notas)"
TITULO_ENEM_AREA_SEM_NOTA = "menos de 10 notas nesta área (N de notas: {n})"
SELO_ENEM_ABAIXO_PISO = "abaixo do piso (N < 10)"


def _celula_participantes_enem(item: EnemItem) -> dict[str, Any]:
    """Célula ``Participantes``: contagem observada; ausência não vira 0."""
    if item.qt_participantes is None:
        return {
            "estado": "sem-dado",
            "texto": SEM_DADO,
            "data_valor": "",
            "titulo": None,
            "selo": None,
        }
    celula: dict[str, Any] = {
        "estado": "valor",
        "texto": fmt_contagem(item.qt_participantes),
        "data_valor": fmt_bruto(item.qt_participantes),
        "titulo": None,
        "selo": None,
    }
    if item.is_sem_participante_enem is True:
        # `0` é zero observado (sem participante no ano), nunca ausência.
        celula["titulo"] = "Participantes: 0"
    elif item.is_abaixo_n_minimo is True:
        celula["selo"] = SELO_ENEM_ABAIXO_PISO
    return celula


def _celula_area_enem(item: EnemItem, campo: str, nota: str) -> dict[str, Any]:
    """Célula de média de área: 1 casa na tela, valor integral no `title`."""
    media = getattr(item, campo, None)
    if media is not None:
        bruto = fmt_bruto(media)
        return {
            "estado": "valor",
            "texto": _fmt_medida(media),
            "data_valor": bruto,
            "titulo": bruto,
        }
    if item.is_sem_participante_enem is True:
        return {
            "estado": "sem-dado",
            "texto": TITULO_ENEM_SEM_PARTICIPANTE,
            "data_valor": "",
            "titulo": TITULO_ENEM_SEM_PARTICIPANTE,
        }
    if item.is_abaixo_n_minimo is True:
        return {
            "estado": "sem-dado",
            "texto": SEM_DADO,
            "data_valor": "",
            "titulo": TITULO_ENEM_ABAIXO_PISO,
        }
    quantidade = getattr(item, nota, None)
    return {
        "estado": "sem-dado",
        "texto": SEM_DADO,
        "data_valor": "",
        "titulo": TITULO_ENEM_AREA_SEM_NOTA.format(
            n=SEM_DADO if quantidade is None else quantidade
        ),
    }


def _linha_enem(item: EnemItem) -> dict[str, Any]:
    """Linha do ano no painel `#enem` (ano + participantes + 5 áreas)."""
    return {
        "ano": item.nu_ano_censo,
        "participantes": _celula_participantes_enem(item),
        "areas": [
            _celula_area_enem(item, campo, nota)
            for campo, nota in ENEM_AREAS
        ],
    }


def contexto_enem(
    *,
    aplica: bool,
    enem: EnemResponse | None = None,
    aviso: bool = False,
) -> dict[str, Any]:
    """Bloco ``section#enem`` da ficha — resultado do ENEM por escola.

    * ``aplica=False`` → "não se aplica" com a copy do card, **sem consulta**
      (privada ativa com ensino médio é o único caso que consulta);
    * ``aviso=True`` → falha da consulta vira `div.aviso` no bloco e a ficha
      continua 200;
    * resposta vazia (`data: []`) → bloco "sem dado";
    * senão, só as linhas que a API devolveu (sem fabricar ano) e os estados
      `is_sem_participante_enem`/`is_abaixo_n_minimo`/média `NULL` da linha.
    """
    if not aplica:
        return {
            "motivo_enem": MOTIVO_SECAO_ENEM,
            "aviso_enem": None,
            "enem": None,
        }
    if aviso:
        return {
            "motivo_enem": None,
            "aviso_enem": AVISO_SECAO_ENEM,
            "enem": None,
        }
    itens = list(enem.data) if enem is not None else []
    linhas = [_linha_enem(item) for item in sorted(itens, key=lambda i: i.nu_ano_censo)]
    return {
        "motivo_enem": None,
        "aviso_enem": None,
        "enem": {"linhas": linhas},
    }


def svg_serie(pontos: Sequence[dict[str, Any]]) -> Markup | None:
    """Gráfico de barras em SVG inline, sem JS e sem eixo de zero inventado.

    Só anos com matrícula observada ganham barra; os demais ficam como lacuna
    marcada (a tabela ao lado informa "sem dado" e o motivo). O elemento é
    `role="img"` focável com `aria-label` literal ao protótipo; a leitura ano a
    ano por setas vem do `app.js`, e a tabela ao lado segue como equivalente.
    Só inteiros entram no markup — nenhuma string externa é interpolada.
    """
    observados = [ponto for ponto in pontos if ponto["valor"] is not None]
    if not observados:
        return None

    maximo = max(int(ponto["valor"]) for ponto in observados) or 1
    margem_esq, margem_dir = 8, 8
    margem_topo, margem_base = 18, 26
    largura_util = LARGURA_SVG - margem_esq - margem_dir
    altura_util = ALTURA_SVG - margem_topo - margem_base
    passo = largura_util / max(len(pontos), 1)
    largura_barra = min(56.0, passo * 0.62)
    base = margem_topo + altura_util

    partes: list[str] = [
        f'<line x1="{margem_esq}" y1="{base:.1f}" '
        f'x2="{LARGURA_SVG - margem_dir}" y2="{base:.1f}" class="serie__eixo"/>'
    ]
    for indice, ponto in enumerate(pontos):
        centro = margem_esq + passo * (indice + 0.5)
        partes.append(
            f'<text x="{centro:.1f}" y="{ALTURA_SVG - 8}" text-anchor="middle" '
            f'class="serie__ano">{int(ponto["ano"])}</text>'
        )
        if ponto["valor"] is None:
            # Lacuna: marca a ausência sem desenhar barra de altura zero.
            partes.append(
                f'<line x1="{centro:.1f}" y1="{base:.1f}" '
                f'x2="{centro:.1f}" y2="{base - 6:.1f}" class="serie__ausente"/>'
            )
            continue
        valor = int(ponto["valor"])
        altura = max(altura_util * valor / maximo, ALTURA_MINIMA_BARRA)
        x = centro - largura_barra / 2
        y = base - altura
        partes.append(
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{largura_barra:.1f}" '
            f'height="{altura:.1f}" class="serie__barra"/>'
        )
        partes.append(
            f'<text x="{centro:.1f}" y="{y - 5:.1f}" text-anchor="middle" '
            f'class="serie__valor">{_valor_bruto(valor)}</text>'
        )

    return Markup(
        f'<svg class="serie" viewBox="0 0 {LARGURA_SVG} {ALTURA_SVG}" '
        f'role="img" tabindex="0" aria-label="Série de matrículas de '
        f'{int(pontos[0]["ano"])} a {int(pontos[-1]["ano"])}. Use as setas do '
        f'teclado para ler ano a ano." xmlns="http://www.w3.org/2000/svg">'
        f'{"".join(partes)}</svg>'
    )


def _linha_etapa(item: HistoryItem, campo: CampoMatricula) -> dict[str, Any]:
    """Linha de etapa: rótulo, oferta tri-estado e matrícula com a flag."""
    return {
        "rotulo": rotulo_etapa(campo.etapa),
        "oferta": getattr(item.oferta, campo.etapa),
        "matricula": _celula(
            getattr(item, campo.campo),
            motivo=_motivo(getattr(item, campo.flag), campo.flag),
        ),
    }


def etapas_do_ano(item: HistoryItem) -> list[dict[str, Any]]:
    """Oferta e matrícula do ano, agrupadas pela natureza de cada linha.

    Oferta e matrícula vêm do MESMO item (mesmo ano censitário); a matrícula
    carrega a flag de ausência para que `null` nunca vire `0`. Os grupos
    (`GRUPOS_ETAPAS`) existem para que total oficial, etapas aditivas e
    modalidades/subconjuntos não sejam lidos como irmãos somáveis: somar as
    nove linhas triplicava a matrícula da escola (card F11).
    """
    return [
        {
            "titulo": grupo.titulo,
            "nota": grupo.nota,
            "fixa": grupo.fixa,
            "linhas": [
                _linha_etapa(item, CAMPOS_MATRICULA[etapa]) for etapa in grupo.etapas
            ],
        }
        for grupo in GRUPOS_ETAPAS
    ]


def rendimento_por_ano(items: Sequence[HistoryItem]) -> list[dict[str, Any]]:
    """Rendimento por ano, com a flag de ausência em cada taxa."""
    return [
        {
            "ano": item.nu_ano_censo,
            "celulas": [
                _celula(
                    getattr(item, campo.campo),
                    motivo=_motivo(getattr(item, campo.flag), campo.flag),
                    unidade="%",
                )
                for campo in RENDIMENTO
            ],
        }
        for item in items
    ]


def resumo_meta(meta: Meta) -> dict[str, Any]:
    """Recorte obrigatório de toda tela: ano, etapa, universo, fonte e avisos."""
    return {
        "ano_referencia": meta.ano_referencia,
        "etapa": rotulo_etapa(meta.etapa),
        "universo": meta.universo,
        "universo_texto": UNIVERSOS.get(meta.universo),
        "orgao": meta.fonte.orgao,
        "base": meta.fonte.base,
        "tabela": meta.fonte.tabela,
        "avisos": [
            {"codigo": codigo, "texto": traduzir_aviso(codigo)}
            for codigo in meta.avisos
        ],
    }


#: Ativo/identificador da seção inicial da ficha no subnav.
VISAO_GERAL = "visao_geral"


def motivo_concorrencia_nao_se_aplica(
    item: Any | None, *, padrao: str = MOTIVO_FORA_DO_UNIVERSO_PRIVADO
) -> str:
    """Por que a rota de indicadores não existe para esta escola (sem consulta).

    A decisão sai do item mais recente da série (`history`): dependência
    diferente de privada é escola **pública**; privada que não está em atividade
    é **inativa**. Campo ausente não vira rótulo de terceiro estado — cai em
    ``padrao``, a explicação de quem chamou:

    * Visão geral (`history`) → ``MOTIVO_FORA_DO_UNIVERSO_PRIVADO``: a escola não
      é privada ativa **ou** a série não traz os campos;
    * rota de concorrência (`get_school` já disse privada ativa) →
      ``MOTIVO_SECAO_INDICADORES``: o universo está certo, falta a linha da mart.
      Dizer "fora do universo" aqui afirmaria o contrário do que a própria
      consulta de identidade respondeu.
    """
    if item is None:
        return padrao
    dependencia = getattr(item, "tp_dependencia", None)
    situacao = getattr(item, "tp_situacao_funcionamento", None)
    if dependencia and dependencia != DEPENDENCIA_PRIVADA:
        return MOTIVO_SECAO_ESCOLA_PUBLICA
    if dependencia == DEPENDENCIA_PRIVADA and situacao and situacao != SITUACAO_ATIVA:
        return MOTIVO_SECAO_ESCOLA_INATIVA
    return padrao


def _campos_do_cabecalho(escola: Any) -> dict[str, Any]:
    """Campos de cabeçalho comuns às duas rotas da ficha (nome e município)."""
    return {
        "co_entidade": escola.co_entidade,
        "no_entidade": getattr(escola, "no_entidade", None),
        "co_municipio": getattr(escola, "co_municipio", None),
        "no_municipio": getattr(escola, "no_municipio", None),
    }


def _migalhas(
    cabecalho: Mapping[str, Any], *, href_escola: str | None, ultimo: str | None
) -> list[dict[str, Any]]:
    """Itens da trilha: Escolas › município › escola [› seção atual].

    O município é link para o mercado, a escola é link para a Visão geral e o
    último item (a tela atual) não é link. Nome ausente continua ``sem dado``.
    """
    itens: list[dict[str, Any]] = [{"rotulo": "Escolas", "href": f"{PREFIXO_WEB}/"}]
    if cabecalho["co_municipio"]:
        itens.append(
            {
                "rotulo": fmt_nulo(cabecalho["no_municipio"]),
                "href": f"{PREFIXO_WEB}/mercados/{cabecalho['co_municipio']}",
            }
        )
    rotulo_escola = cabecalho["no_entidade"] or f"Escola {cabecalho['co_entidade']}"
    itens.append({"rotulo": rotulo_escola, "href": href_escola})
    if ultimo is not None:
        itens.append({"rotulo": ultimo, "href": None})
    return itens


def itens_subnav(
    *,
    cabecalho: Mapping[str, Any],
    ativo: str,
) -> list[dict[str, Any]]:
    """Itens do subnav de seções da ficha — âncoras na **mesma** página.

    A ficha é uma página só: o subnav aponta para a âncora interna ``#resumo``
    e leva ao mercado do município. As seções das telas seguintes ganham item
    junto com a própria âncora (V9), para nunca existir âncora morta; o antigo
    item "Indicadores e concorrência" saiu na V9 (`#concorrencia` continua
    sendo o id da seção "Posição no município"). ``ativo`` é mantido por
    compatibilidade da assinatura.
    """
    itens: list[dict[str, Any]] = [
        {
            "rotulo": ROTULO_VISAO_GERAL,
            "href": "#resumo",
            "ativo": True,
            "classe": "",
        },
        # V9-E2: a seção "Eficiência por etapa" (#eficiencia) nasce com a
        # ficha, então o item entra depois de Visão geral, como no protótipo.
        {
            "rotulo": ROTULO_EFICIENCIA,
            "href": "#eficiencia",
            "ativo": False,
            "classe": "",
        },
        # V9-E3: "Mudanças" (#mudancas) entra entre Eficiência e o mercado.
        {
            "rotulo": ROTULO_MUDANCAS,
            "href": "#mudancas",
            "ativo": False,
            "classe": "",
        },
        # V9-E4: "Localização" (#localizacao) entre Mudanças e o mercado.
        {
            "rotulo": ROTULO_LOCALIZACAO,
            "href": "#localizacao",
            "ativo": False,
            "classe": "",
        },
        # V9-E5: "Cadastro" (#cadastro) entre Localização e o mercado.
        {
            "rotulo": ROTULO_CADASTRO,
            "href": "#cadastro",
            "ativo": False,
            "classe": "",
        },
    ]
    if cabecalho["co_municipio"]:
        itens.append(
            {
                "rotulo": (
                    "Mercado de "
                    f"{cabecalho['no_municipio'] or cabecalho['co_municipio']} →"
                ),
                "href": f"{PREFIXO_WEB}/mercados/{cabecalho['co_municipio']}",
                "ativo": False,
                "classe": "subnav__saida",
            }
        )
    return itens


def contexto_visao_geral(*, historico: HistoryResponse) -> dict[str, Any]:
    """Contexto da **Visão geral** — a parte da ficha que sai de `history`.

    A série, a oferta e o rendimento saem daqui; KPIs, posição e ranking são
    agregados pela rota depois da consulta de indicadores. Quando a escola está
    fora do universo de privadas ativas, a página explica a ausência da seção
    sem gastar consulta — a decisão sai do item mais recente da série.
    """
    itens: list[HistoryItem] = list(historico.data.items)
    recente = item_mais_recente(itens)
    privada_ativa = pertence_ao_universo_privado(recente)
    cabecalho = _campos_do_cabecalho(historico.data)

    return {
        "escola": historico.data,
        "cabecalho": cabecalho,
        "sem_nome": SEM_DADO,
        "migalhas": _migalhas(cabecalho, href_escola=None, ultimo=None),
        # Entrada da comparação lado a lado (card C4): a ficha já tem o id, e o
        # destino é a página com **um** id, que oferece a busca da segunda.
        "href_comparar": (
            f"{PREFIXO_WEB}/comparar?escolas={cabecalho['co_entidade']}"
        ),
        "rotulo_comparar": ROTULO_COMPARAR_ENTRADA,
        "subnav_itens": itens_subnav(cabecalho=cabecalho, ativo=VISAO_GERAL),
        "itens": itens,
        "recente": recente,
        "ano_inicial": min((item.nu_ano_censo for item in itens), default=None),
        "dependencia_rotulo": (
            rotulo_dependencia(recente.tp_dependencia) if recente else None
        ),
        "situacao_rotulo": (
            rotulo_situacao(recente.tp_situacao_funcionamento) if recente else None
        ),
        "serie": serie_matriculas(itens),
        "etapas": etapas_do_ano(recente) if recente is not None else [],
        "rendimento": rendimento_por_ano(itens),
        "campos_rendimento": [
            {"rotulo": campo.rotulo, "chave": campo.chave} for campo in RENDIMENTO
        ],
        # Nota fixa quando a seção de indicadores não existe para a escola.
        "motivo_concorrencia": (
            None if privada_ativa else motivo_concorrencia_nao_se_aplica(recente)
        ),
        "texto_nesta_pagina": TEXTO_NESTA_PAGINA,
        "nao_se_aplica_titulo": NAO_SE_APLICA,
        "meta": resumo_meta(historico.meta),
        "texto_oferta_desconhecida": EXPLICACAO_OFERTA_DESCONHECIDA,
    }


# -- comparação entre duas escolas (card C4, `t_58f9adbb`) --------------------
#
# A página `/app/comparar?escolas=A,B` reusa **as mesmas** respostas de
# `history` da ficha (`dados.historico_escola`): série e oferta saem do mesmo
# item, então o custo é o da ficha por escola e nunca há consulta nova. As
# funções abaixo são puras, como as da ficha.


def _celula_por_ano(itens: Sequence[HistoryItem]) -> dict[int, dict[str, Any]]:
    """Matrícula BAS de cada ano da série, com a flag de ausência."""
    return {
        item.nu_ano_censo: {
            "valor": item.qt_mat_bas,
            "motivo": _motivo(item.is_qt_mat_bas_missing, "is_qt_mat_bas_missing"),
        }
        for item in itens
    }


def serie_comparada(
    itens_a: Sequence[HistoryItem], itens_b: Sequence[HistoryItem]
) -> dict[str, Any]:
    """Série das duas escolas, ano a ano, cobrindo a **união dos intervalos**.

    Cada ponto traz a célula de cada escola (``{"valor", "motivo"}``). Ano que
    só uma delas tem vira ``sem dado (ano ausente na fonte)`` do outro lado —
    nunca ``0`` —, e a lacuna fica visível nos dois sentidos (tabela e SVG).
    Sem nenhum ano em nenhuma das séries, não há pontos nem gráfico.
    """
    registros_a = _celula_por_ano(itens_a)
    registros_b = _celula_por_ano(itens_b)
    anos = set(registros_a) | set(registros_b)
    if not anos:
        return {"pontos": [], "svg": None}

    vazio = {"valor": None, "motivo": MOTIVO_ANO_AUSENTE}
    pontos = [
        {
            "ano": ano,
            "a": registros_a.get(ano, vazio),
            "b": registros_b.get(ano, vazio),
        }
        for ano in range(min(anos), max(anos) + 1)
    ]
    return {"pontos": pontos, "svg": svg_serie_comparada(pontos)}


def svg_serie_comparada(pontos: Sequence[dict[str, Any]]) -> Markup | None:
    """Barras agrupadas por ano, duas séries, geradas no servidor (sem JS).

    As duas séries se distinguem **também sem cor**: a de A é preenchimento
    sólido (`.serie__barra`) e a de B é só contorno tracejado
    (`.serie__barra--b`). A legenda textual fica na figura e o equivalente
    acessível é a tabela; o SVG é decorativo (`aria-hidden`), como na ficha.
    ``None`` quando nenhuma das escolas tem matrícula observada.
    """
    observados = [
        int(celula["valor"])
        for ponto in pontos
        for celula in (ponto["a"], ponto["b"])
        if celula["valor"] is not None
    ]
    if not observados:
        return None

    maximo = max(observados) or 1
    margem_esq, margem_dir = 8, 8
    margem_topo, margem_base = 18, 26
    largura_util = LARGURA_SVG - margem_esq - margem_dir
    altura_util = ALTURA_SVG - margem_topo - margem_base
    passo = largura_util / max(len(pontos), 1)
    largura_barra = max(min(22.0, passo * 0.26), 3.0)
    base = margem_topo + altura_util

    partes: list[str] = [
        f'<line x1="{margem_esq}" y1="{base:.1f}" '
        f'x2="{LARGURA_SVG - margem_dir}" y2="{base:.1f}" class="serie__eixo"/>'
    ]
    series = ((-0.62, "a", "serie__barra"), (0.62, "b", "serie__barra serie__barra--b"))
    for indice, ponto in enumerate(pontos):
        centro = margem_esq + passo * (indice + 0.5)
        partes.append(
            f'<text x="{centro:.1f}" y="{ALTURA_SVG - 8}" text-anchor="middle" '
            f'class="serie__ano">{int(ponto["ano"])}</text>'
        )
        for deslocamento, chave, classe in series:
            eixo_barra = centro + deslocamento * largura_barra
            valor = ponto[chave]["valor"]
            if valor is None:
                # Lacuna: marca a ausência sem desenhar barra de altura zero.
                partes.append(
                    f'<line x1="{eixo_barra:.1f}" y1="{base:.1f}" '
                    f'x2="{eixo_barra:.1f}" y2="{base - 6:.1f}" class="serie__ausente"/>'
                )
                continue
            altura = max(altura_util * int(valor) / maximo, ALTURA_MINIMA_BARRA)
            partes.append(
                f'<rect x="{eixo_barra - largura_barra / 2:.1f}" '
                f'y="{base - altura:.1f}" width="{largura_barra:.1f}" '
                f'height="{altura:.1f}" class="{classe}"/>'
            )

    return Markup(
        f'<svg class="serie" viewBox="0 0 {LARGURA_SVG} {ALTURA_SVG}" '
        f'aria-hidden="true" xmlns="http://www.w3.org/2000/svg">'
        f'{"".join(partes)}</svg>'
    )


def etapas_comparadas(escola_a: HistoryItem, escola_b: HistoryItem) -> list[dict[str, Any]]:
    """Oferta e matrícula por etapa das duas escolas **no mesmo ano**.

    Reusa `_linha_etapa` (a mesma leitura tri-estado da ficha) para cada lado e
    mantém os grupos de `GRUPOS_ETAPAS`: total oficial, etapas que somam e
    modalidades que não somam continuam separados — lado a lado, somar as nove
    linhas somaria duas vezes.
    """
    grupos: list[dict[str, Any]] = []
    for grupo in GRUPOS_ETAPAS:
        linhas: list[dict[str, Any]] = []
        for etapa in grupo.etapas:
            campo = CAMPOS_MATRICULA[etapa]
            linha_a = _linha_etapa(escola_a, campo)
            linha_b = _linha_etapa(escola_b, campo)
            linhas.append(
                {
                    "rotulo": linha_a["rotulo"],
                    "oferta_a": linha_a["oferta"],
                    "matricula_a": linha_a["matricula"],
                    "oferta_b": linha_b["oferta"],
                    "matricula_b": linha_b["matricula"],
                }
            )
        grupos.append({"titulo": grupo.titulo, "nota": grupo.nota, "linhas": linhas})
    return grupos


def _escola_comparada(escola: Any) -> dict[str, Any]:
    """Identificação de um lado da comparação (nome, município e link da ficha)."""
    cabecalho = _campos_do_cabecalho(escola)
    co_entidade = cabecalho["co_entidade"]
    return {
        **cabecalho,
        "rotulo": cabecalho["no_entidade"] or f"Escola {co_entidade}",
        "href": f"{PREFIXO_WEB}/escolas/{co_entidade}",
    }


def _recorte_comparacao(historicos: Sequence[HistoryResponse]) -> dict[str, Any]:
    """Recorte da comparação: universo, fonte e avisos das duas respostas.

    Não existe "ano de referência" único (cada série tem o seu), então o bloco
    declara o recorte comum — universo, fonte e avisos, na ordem em que
    aparecem — em vez de repetir um ano que valeria só para um dos lados.
    """
    meta = historicos[0].meta
    avisos: list[str] = []
    for historico in historicos:
        for texto in traduzir_avisos(historico.meta.avisos):
            if texto not in avisos:
                avisos.append(texto)
    return {
        "universo": meta.universo,
        "universo_texto": UNIVERSOS.get(meta.universo),
        "orgao": meta.fonte.orgao,
        "base": meta.fonte.base,
        "tabela": meta.fonte.tabela,
        "avisos": avisos,
    }


def _escola_unica(historico: HistoryResponse) -> dict[str, Any]:
    """Escola A da página com um só id: identificação, série e leitura INEP."""
    itens = list(historico.data.items)
    recente = item_mais_recente(itens)
    return {
        "cabecalho": _campos_do_cabecalho(historico.data),
        "recente": recente,
        "itens": itens,
        "serie": serie_matriculas(itens),
        "dependencia_rotulo": (
            rotulo_dependencia(recente.tp_dependencia) if recente is not None else None
        ),
        "situacao_rotulo": (
            rotulo_situacao(recente.tp_situacao_funcionamento)
            if recente is not None
            else None
        ),
    }


def contexto_comparacao(
    *, historicos: Sequence[HistoryResponse]
) -> dict[str, Any]:
    """Contexto de `/app/comparar?escolas=` com um ou dois ids.

    Com **dois** ids: série comparada (união dos intervalos), oferta por etapa
    do ano mais recente **comum** às duas escolas e o aviso de municípios
    diferentes. Com **um** id: a escola A (identificação + série) e nada de
    comparação — quem escolhe a segunda escola é o formulário de busca da
    própria página.
    """
    escolas = [_escola_comparada(historico.data) for historico in historicos]
    contexto: dict[str, Any] = {
        "escolas": escolas,
        "duas": len(historicos) == 2,
        "escola_unica": None,
        "titulo_secao": TITULO_COMPARACAO,
        "migalhas": [
            {"rotulo": "Escolas", "href": f"{PREFIXO_WEB}/"},
            {"rotulo": TITULO_COMPARACAO, "href": None},
        ],
        "recorte": _recorte_comparacao(historicos),
        "aviso_municipios": None,
        "serie": {"pontos": [], "svg": None},
        "ano_comum": None,
        "motivo_sem_ano_comum": None,
        "etapas": [],
    }
    if len(historicos) == 1:
        contexto["escola_unica"] = _escola_unica(historicos[0])
        return contexto

    itens_a = list(historicos[0].data.items)
    itens_b = list(historicos[1].data.items)
    contexto["serie"] = serie_comparada(itens_a, itens_b)

    anos_a = {item.nu_ano_censo for item in itens_a}
    anos_b = {item.nu_ano_censo for item in itens_b}
    comuns = sorted(anos_a & anos_b)
    if not comuns:
        contexto["motivo_sem_ano_comum"] = MOTIVO_SEM_ANO_COMUM
    else:
        ano_comum = comuns[-1]
        contexto["ano_comum"] = ano_comum
        contexto["etapas"] = etapas_comparadas(
            next(item for item in itens_a if item.nu_ano_censo == ano_comum),
            next(item for item in itens_b if item.nu_ano_censo == ano_comum),
        )

    municipios = {escola["co_municipio"] for escola in escolas if escola["co_municipio"]}
    if len(municipios) > 1:
        contexto["aviso_municipios"] = MOTIVO_MUNICIPIOS_DIFERENTES
    return contexto


__all__ = [
    "AVISO_ABAIXO_PORTE",
    "AVISO_SIGILO_AGREGADO",
    "VISAO_GERAL",
    "aplica_enem",
    "contexto_cadastro",
    "contexto_comparacao",
    "contexto_concorrencia_na_ficha",
    "contexto_eficiencia",
    "contexto_enem",
    "contexto_localizacao",
    "contexto_mudancas",
    "contexto_visao_geral",
    "etapas_comparadas",
    "item_mais_recente",
    "itens_subnav",
    "kpis_da_escola",
    "motivo_concorrencia_nao_se_aplica",
    "pertence_ao_universo_privado",
    "posicao_crescimento",
    "ranking_municipal",
    "rotulo_dependencia",
    "rotulo_situacao",
    "serie_comparada",
    "texto_variacao",
    "total_privadas_ativas",
    "svg_serie_comparada",
]
