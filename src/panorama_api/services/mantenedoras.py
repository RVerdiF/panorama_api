"""Casos de uso de mantenedora: dimensão (`A1`), share (`A2`) e resumo da rede (`V7-D R1`).

`A1` — `GET /v1/mantenedoras/{cnpj_raiz}` devolve **só** as colunas de
`dim_mantenedora`. Nenhuma contagem/soma da rede é calculada aqui: KPI de rede
não pertence à dimensão (decisão D1 do card `t_b50f6af9`). A disponibilidade de
métrica é respondida por `/share` e `/resumo`.

`V7-D R1` — `GET /v1/mantenedoras/{cnpj_raiz}/resumo`: com **duas** consultas
(série `rede_serie` + unidades `rede_unidades`) devolve a série anual da rede
(recorte municipal ou estadual), as unidades do ano com ranking/oferta e o
share/variação calculados com as regras 3.3 de `rede.md` (macros
`panorama_escola/dbt/macros/inep_analitica.sql`).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from panorama_api.config import Settings
from panorama_api.contract import (
    UNIVERSO_ESCOLAS_ATIVAS_MG,
    UNIVERSO_ESCOLAS_MG,
    UNIVERSO_PRIVADAS_ATIVAS_MG,
    Etapa,
)
from panorama_api.core.errors import ano_fora_do_contrato, not_found
from panorama_api.repositories.serving import ServingRepository
from panorama_api.schemas.common import build_meta, page_from
from panorama_api.schemas.mantenedoras import (
    Mantenedora,
    MantenedoraResponse,
    MantenedoraShare,
    MantenedoraShareItem,
    MantenedoraShareResponse,
    RedeMunicipioMaior,
    RedeResumo,
    RedeResumoResponse,
    RedeSerieEstadualItem,
    RedeSerieMunicipalItem,
    RedeUnidadeItem,
)
from panorama_api.services.mappers import flags_abaixo_porte, tri_state
from panorama_api.services.markets import _share_item

TABELA_MANTENEDORA = "dim_mantenedora"
TABELA_SHARE = "mart_market_share"
TABELA_INDICADORES = "mart_escola_indicadores"

#: `no_grupo` é rótulo do censo (`'Rede CNPJ <raiz>'`), nunca a razão social.
#: Continua válido para o rótulo; é o fallback de exibição quando `razao_social`
#: é `null`.
DEFINICAO_NO_GRUPO = (
    "Rótulo estável do censo ('Rede CNPJ <raiz>'). Não é a razão social da "
    "empresa nem o nome fantasia do grupo econômico; é o fallback de exibição "
    "quando a razão social da Receita Federal não é recuperada."
)

#: `razao_social` é o nome da empresa (pessoa jurídica) na Receita Federal.
DEFINICAO_RAZAO_SOCIAL = (
    "Razão social da mantenedora na Receita Federal (dados abertos do CNPJ, "
    "competência do arquivo publicado), repassada de "
    "dim_mantenedora.razao_social. `null` quando a raiz não tem empresa na RFB "
    "— nunca um rótulo fabricado."
)

#: Definição obrigatória do recorte de `/share` (D8).
DEFINICAO_ENTIDADE_TIPO = (
    "linhas agregadas por CNPJ raiz (mart_market_share.entidade_tipo='mantenedora')"
)


def _mantenedora(row: Mapping[str, Any]) -> Mantenedora:
    return Mantenedora(
        cnpj_raiz_mantenedora=row["cnpj_raiz_mantenedora"],
        no_grupo=row.get("no_grupo"),
        razao_social=row.get("razao_social"),
        no_municipio_principal=row.get("no_municipio_principal"),
        cnpj_completo_amostra=row.get("cnpj_completo_amostra"),
        nu_ano_ultimo_registro=row.get("nu_ano_ultimo_registro"),
    )


def mantenedora(
    repository: ServingRepository, settings: Settings, *, cnpj_raiz: str
) -> MantenedoraResponse:
    """Lookup da dimensão: raiz ausente de `dim_mantenedora` → 404."""
    row = repository.get_mantenedora(cnpj_raiz)
    if row is None:
        raise not_found(f"mantenedora {cnpj_raiz} não encontrada em dim_mantenedora")

    meta = build_meta(
        contract_version=settings.contract_version,
        ano_referencia=row.get("nu_ano_ultimo_registro"),
        etapa="bas",
        universo=UNIVERSO_ESCOLAS_MG,
        tabela=TABELA_MANTENEDORA,
        definicoes={
            "no_grupo": DEFINICAO_NO_GRUPO,
            "razao_social": DEFINICAO_RAZAO_SOCIAL,
        },
    )
    return MantenedoraResponse(data=_mantenedora(row), meta=meta)


def mantenedora_share(
    repository: ServingRepository,
    settings: Settings,
    *,
    cnpj_raiz: str,
    ano: int,
    etapa: Etapa | None,
    co_municipio: str | None,
    limit: int,
    offset: int,
) -> MantenedoraShareResponse:
    """Share da rede: dimensão ausente → 404; sem linha no recorte → 200 `items: []`."""
    if repository.get_mantenedora(cnpj_raiz) is None:
        raise not_found(f"mantenedora {cnpj_raiz} não encontrada em dim_mantenedora")

    fetched = repository.get_mantenedora_share(
        cnpj_raiz=cnpj_raiz,
        ano=ano,
        etapa=etapa,
        co_municipio=co_municipio,
        limit=limit,
        offset=offset,
    )
    rows, page = page_from(fetched, limit=limit, offset=offset)

    meta = build_meta(
        contract_version=settings.contract_version,
        ano_referencia=ano,
        etapa=etapa,
        universo=UNIVERSO_ESCOLAS_ATIVAS_MG,
        tabela=TABELA_SHARE,
        avisos=flags_abaixo_porte(rows),
        definicoes={"entidade_tipo": DEFINICAO_ENTIDADE_TIPO},
    )
    data = MantenedoraShare(
        cnpj_raiz=cnpj_raiz,
        items=[_item(row) for row in rows],
    )
    return MantenedoraShareResponse(data=data, meta=meta, page=page)


def _item(row: Mapping[str, Any]) -> MantenedoraShareItem:
    """Item de share: mapeamento único de `ShareItem` + a geografia do grão."""
    base = _share_item(row, "mantenedora")
    return MantenedoraShareItem(
        **base.model_dump(),
        co_municipio=row["co_municipio"],
        nu_ano_censo=row["nu_ano_censo"],
        etapa=row["etapa"],
    )


# -- Rede (`V7-D R1`): `GET /v1/mantenedoras/{cnpj_raiz}/resumo` --------------

#: Porte mínimo de matrícula para expor `share_privado_pct` e a variação anual
#: da rede — `var('porte_minimo_matricula', 10)` dos macros `inep_pct_porte` e
#: `inep_growth_pct` (`panorama_escola/dbt/macros/inep_analitica.sql`). Abaixo
#: do porte o percentual é NULL, nunca 0.
PORTE_MINIMO_MATRICULA = 10

#: Definição do share no recorte municipal (`rede.md` §3.3/§4).
DEFINICAO_SHARE_REDE_MUNICIPAL = (
    "Share da rede = soma da matrícula das unidades dividida pela matrícula "
    "privada do município no ano. É participação, não índice de concentração. "
    "Sem total privado publicado, com denominador ≤ 0 ou matrícula da rede "
    "abaixo do porte mínimo (10), o share é null — nunca zero."
)
#: Definição do share no recorte estadual (`rede.md` §3.3/§4).
DEFINICAO_SHARE_REDE_ESTADUAL = (
    "Share da rede = soma da matrícula das unidades em municípios com total "
    "privado publicado dividida pela soma da matrícula privada de MG nesses "
    "municípios (mat_rede_coberta ÷ qt_mat_privada_mg). É participação, não "
    "índice de concentração. Municípios com escola privada e sem total "
    "publicado ficam fora do numerador e do denominador e são contados em "
    "n_mun_denominador_nulo. Sem denominador, com denominador ≤ 0 ou matrícula "
    "coberta abaixo do porte mínimo (10), o share é null — nunca zero."
)
#: Regra 3.3 de `rede.md` / macro `inep_growth_pct`.
DEFINICAO_VARIACAO_ANUAL = (
    "Variação anual = 100 × (matrícula da rede no ano − matrícula da rede no "
    "ano anterior) ÷ matrícula da rede no ano anterior, sobre mat_rede, sem "
    "clamp (pode ser negativa ou superar 100%). Sem o ano anterior na série, "
    "com base zero ou matrícula do ano abaixo do porte mínimo (10), a variação "
    "é null — nunca zero."
)


def _pct_porte(numerador: float | None, denominador: float | None) -> float | None:
    """`inep_pct_porte`: percentual em [0, 100] com piso de porte.

    NULL quando numerador ou denominador ausente, denominador ≤ 0 ou numerador
    abaixo de `PORTE_MINIMO_MATRICULA` — nunca 0.
    """
    if numerador is None or denominador is None or denominador <= 0:
        return None
    if numerador < PORTE_MINIMO_MATRICULA:
        return None
    return max(0.0, min(100.0, 100.0 * numerador / denominador))


def _growth_pct(
    mat_t: float | None, mat_anterior: float | None
) -> float | None:
    """`inep_growth_pct`: `100·(t − t−1)/t−1`, sem clamp.

    NULL quando a matrícula do ano ou da base está ausente, a base é 0 ou a
    matrícula do ano está abaixo de `PORTE_MINIMO_MATRICULA` — nunca 0.
    """
    if mat_t is None or mat_anterior is None or mat_anterior == 0:
        return None
    if mat_t < PORTE_MINIMO_MATRICULA:
        return None
    return 100.0 * (mat_t - mat_anterior) / mat_anterior


def _municipio_maior(row: Mapping[str, Any]) -> RedeMunicipioMaior | None:
    co_municipio = row.get("municipio_maior_co_municipio")
    if co_municipio is None:
        return None
    return RedeMunicipioMaior(
        co_municipio=co_municipio,
        no_municipio=row.get("municipio_maior_no_municipio"),
        mat_rede=row.get("municipio_maior_mat_rede"),
    )


def _serie(
    rows: Sequence[Mapping[str, Any]], *, co_municipio: str | None
) -> list[RedeSerieMunicipalItem | RedeSerieEstadualItem]:
    """Itens da série (ascendente) com share e variação calculados no serviço."""
    ordenadas = sorted(rows, key=lambda row: row["nu_ano_censo"])
    mat_por_ano = {row["nu_ano_censo"]: row.get("mat_rede") for row in ordenadas}

    itens: list[RedeSerieMunicipalItem | RedeSerieEstadualItem] = []
    for row in ordenadas:
        ano = row["nu_ano_censo"]
        mat_rede = row.get("mat_rede")
        variacao = _growth_pct(mat_rede, mat_por_ano.get(ano - 1))
        if co_municipio is not None:
            itens.append(
                RedeSerieMunicipalItem(
                    nu_ano_censo=ano,
                    mat_rede=mat_rede,
                    n_unid=row["n_unid"],
                    n_unid_com_mat=row["n_unid_com_mat"],
                    n_unid_missing=row["n_unid_missing"],
                    variacao_pct=variacao,
                    qt_mat_privada=row.get("qt_mat_privada"),
                    n_escolas_privadas=row.get("n_escolas_privadas"),
                    share_privado_pct=_pct_porte(mat_rede, row.get("qt_mat_privada")),
                )
            )
        else:
            itens.append(
                RedeSerieEstadualItem(
                    nu_ano_censo=ano,
                    mat_rede=mat_rede,
                    n_unid=row["n_unid"],
                    n_unid_com_mat=row["n_unid_com_mat"],
                    n_unid_missing=row["n_unid_missing"],
                    variacao_pct=variacao,
                    mat_rede_coberta=row.get("mat_rede_coberta"),
                    n_mun=row["n_mun"],
                    qt_mat_privada_mg=row.get("qt_mat_privada_mg"),
                    n_mun_denominador_nulo=row["n_mun_denominador_nulo"],
                    municipio_maior=_municipio_maior(row),
                    share_privado_pct=_pct_porte(
                        row.get("mat_rede_coberta"), row.get("qt_mat_privada_mg")
                    ),
                )
            )
    return itens


def _unidade(row: Mapping[str, Any]) -> RedeUnidadeItem:
    """Unidade da rede: métricas da mart como publicadas; oferta tri-estado."""
    return RedeUnidadeItem(
        co_entidade=row["co_entidade"],
        no_entidade=row.get("no_entidade"),
        co_municipio=row.get("co_municipio"),
        no_municipio=row.get("no_municipio"),
        qt_mat_bas=row.get("qt_mat_bas"),
        is_qt_mat_bas_missing=row.get("is_qt_mat_bas_missing"),
        crescimento_yoy_pct=row.get("crescimento_yoy_pct"),
        share_privado_pct=row.get("share_privado_pct"),
        is_abaixo_porte=row.get("is_abaixo_porte"),
        rank_mat_municipio=row.get("rank_mat_municipio"),
        of_creche=tri_state(row.get("of_creche")),
        of_pre=tri_state(row.get("of_pre")),
        of_fund_ai=tri_state(row.get("of_fund_ai")),
        of_fund_af=tri_state(row.get("of_fund_af")),
        of_med=tri_state(row.get("of_med")),
        of_prof=tri_state(row.get("of_prof")),
        of_esp=tri_state(row.get("of_esp")),
        # NULL da flag continua null (nunca vira `false`); a oferta `of_*` segue
        # tri-estado pelo mesmo mapper do detalhe/indicadores.
        is_oferta_desconhecida=row.get("is_oferta_desconhecida"),
    )


def resumo(
    repository: ServingRepository,
    settings: Settings,
    *,
    cnpj_raiz: str,
    co_municipio: str | None = None,
    ano: int | None = None,
) -> RedeResumoResponse:
    """Resumo da rede: 2 consultas (série + unidades do ano).

    - `ano` ausente → maior ano de `APP_ANOS_DISPONIVEIS` (`settings`); fora
      dessa lista → 404 `ANO_FORA_DO_CONTRATO` (como as demais rotas).
    - Recorte estadual quando `co_municipio` é `None`; municipal quando vem o
      código IBGE.
    - Série vazia (nenhuma escola privada ativa MG com a raiz em ano algum,
      ou nenhuma unidade no município em ano algum) → 404 `NAO_ENCONTRADO`
      (1 chamada). Raiz com série mas sem unidade no ano pedido → 200 com
      `unidades: []` e a série completa (2 chamadas).
    - `share_privado_pct` e `variacao_pct` são calculados aqui pela regra 3.3
      do `rede.md` (nunca recalculados em cima de percentual publicado).
    """
    anos = settings.anos_disponiveis
    if ano is None:
        ano_ref = max(anos)
    elif ano in anos:
        ano_ref = ano
    else:
        raise ano_fora_do_contrato(
            f"ano {ano} fora dos anos disponíveis "
            f"({', '.join(str(item) for item in anos)})"
        )

    rows = repository.get_rede_serie(cnpj_raiz=cnpj_raiz, co_municipio=co_municipio)
    if not rows:
        if co_municipio is None:
            raise not_found(
                f"nenhuma escola privada ativa de MG com o CNPJ raiz {cnpj_raiz}"
            )
        raise not_found(
            f"nenhuma escola privada ativa de MG com o CNPJ raiz {cnpj_raiz} "
            f"no município {co_municipio}"
        )

    serie = _serie(rows, co_municipio=co_municipio)
    unidades = [
        _unidade(row)
        for row in repository.get_rede_unidades(
            cnpj_raiz=cnpj_raiz, co_municipio=co_municipio, ano=ano_ref
        )
    ]

    meta = build_meta(
        contract_version=settings.contract_version,
        ano_referencia=ano_ref,
        etapa="bas",
        universo=UNIVERSO_PRIVADAS_ATIVAS_MG,
        tabela=TABELA_INDICADORES,
        definicoes={
            "share_rede": (
                DEFINICAO_SHARE_REDE_MUNICIPAL
                if co_municipio is not None
                else DEFINICAO_SHARE_REDE_ESTADUAL
            ),
            "variacao_anual": DEFINICAO_VARIACAO_ANUAL,
        },
    )
    data = RedeResumo(
        cnpj_raiz_mantenedora=cnpj_raiz,
        razao_social=rows[0].get("razao_social"),
        co_municipio=co_municipio,
        ano_referencia=ano_ref,
        serie=serie,
        unidades=unidades,
    )
    return RedeResumoResponse(data=data, meta=meta)


# -- Índice de redes (`V7-D R3`): `GET /app/redes/` ---------------------------


@dataclass(frozen=True)
class RedeIndiceLinha:
    """Uma rede do índice: grão `id_entidade × ano`, com mais de uma unidade.

    `razao_social` vem do `LEFT JOIN dim_mantenedora` da consulta; `None`
    quando a raiz não tem empresa na RFB (a web cai no rótulo `Rede CNPJ …`).
    """

    id_entidade: str
    n_unid: int | None
    n_mun: int | None
    mat_rede: float | int | None
    razao_social: str | None = None


@dataclass(frozen=True)
class IndiceRedes:
    """Índice de redes do ano (ordem do SQL: `mat_rede DESC NULLS LAST`)."""

    ano: int
    co_municipio: str | None
    linhas: list[RedeIndiceLinha]


def indice_redes(
    repository: ServingRepository,
    settings: Settings,
    *,
    ano: int | None = None,
    co_municipio: str | None = None,
) -> IndiceRedes:
    """Índice de redes com mais de uma unidade no ano: **1 consulta**.

    - `ano` ausente → maior ano de `APP_ANOS_DISPONIVEIS` (`settings`); fora
      dessa lista → 404 `ANO_FORA_DO_CONTRATO`, como nas demais rotas;
    - `co_municipio` é opcional: `None` é o recorte estadual; o código IBGE
      recorta as redes com mais de uma unidade **naquele município** (mesma
      consulta, mesmo custo);
    - sem cálculo no front: a ordem (`mat_rede DESC NULLS LAST,
      id_entidade ASC`) e o `HAVING SUM(n_unidades) > 1` já vêm do SQL; a
      contagem do recorte é o `len` das linhas.
    """
    anos = settings.anos_disponiveis
    if ano is None:
        ano_ref = max(anos)
    elif ano in anos:
        ano_ref = ano
    else:
        raise ano_fora_do_contrato(
            f"ano {ano} fora dos anos disponíveis "
            f"({', '.join(str(item) for item in anos)})"
        )

    rows = repository.get_redes_indice(ano=ano_ref, co_municipio=co_municipio)
    linhas = [
        RedeIndiceLinha(
            id_entidade=row["id_entidade"],
            n_unid=row.get("n_unid"),
            n_mun=row.get("n_mun"),
            mat_rede=row.get("mat_rede"),
            razao_social=row.get("razao_social"),
        )
        for row in rows
    ]
    return IndiceRedes(ano=ano_ref, co_municipio=co_municipio, linhas=linhas)
