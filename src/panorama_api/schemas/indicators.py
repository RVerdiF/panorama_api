"""Schemas de `/v1/schools/{co_entidade}/indicators`."""

from __future__ import annotations

from pydantic import BaseModel, Field

from panorama_api.schemas.common import Envelope
# `Competicao` descreve a linha de `mart_competidores` e passou a ser compartilhada
# com `/v1/schools/{co_entidade}/competitors`; o re-export mantém o nome antigo
# importável daqui.
from panorama_api.schemas.competitors import Competicao

__all__ = ["Competicao", "IndicatorItem", "Indicators", "IndicatorsResponse"]


class IndicatorItem(BaseModel):
    """Linha de `mart_escola_indicadores` (privadas ativas MG, base BAS)."""

    co_entidade: str
    nu_ano_censo: int
    no_entidade: str | None
    co_municipio: str | None
    no_municipio: str | None
    cnpj_raiz_mantenedora: str | None
    is_cnpj_generic: bool | None
    is_oferta_desconhecida: bool | None

    qt_mat_bas: int | None
    is_qt_mat_bas_missing: bool | None
    qt_mat_creche: int | None
    qt_mat_pre: int | None
    qt_mat_fund_ai: int | None
    qt_mat_fund_af: int | None
    qt_mat_med: int | None
    qt_mat_prof: int | None
    qt_mat_eja: int | None
    qt_mat_esp: int | None

    prev_qt_mat_bas: int | None
    crescimento_yoy_pct: float | None
    saldo_serie_matriculas: int | None
    retencao_liquida_proxy_pct: float | None = Field(
        description=(
            "Proxy de retenção líquida (saldo de série): mat_t / mat_{t-1} × 100. "
            "Não é taxa de evasão."
        )
    )
    cagr_pct: float | None
    ano_ini_cagr: int | None
    ano_fim_cagr: int | None

    tx_aprov_fund_t: float | None
    tx_reprov_fund_t: float | None
    tx_aband_fund_t: float | None
    tx_aprov_med_t: float | None
    tx_reprov_med_t: float | None
    tx_aband_med_t: float | None
    is_tx_aprov_fund_t_missing: bool | None
    is_tx_aprov_med_t_missing: bool | None
    is_tx_reprov_fund_t_missing: bool | None
    is_tx_aband_fund_t_missing: bool | None

    share_privado_pct: float | None
    share_total_pct: float | None
    is_abaixo_porte: bool | None
    hhi_municipio_priv_escola_bas: float | None
    rank_mat_municipio: int | None
    rank_crec_municipio: int | None
    rank_crec_mg: int | None
    flg_entrou_mercado: bool | None
    n_etapas_metodologia_incomparavel: int | None

    # -- 38 colunas de eficiência do serving mvp-5 (valores e flags crus; NULL ≠ 0) --
    razao_alunos_docente: float | None = Field(
        description=(
            "Alunos por docente-vínculo (etapa BAS). NULL quando missing/não "
            "aplicável/inconsistente/abaixo do porte; nunca 0."
        )
    )
    is_razao_alunos_docente_missing: bool | None = Field(
        description="TRUE quando numerador ou denominador da razão BAS é NULL."
    )
    is_razao_alunos_docente_nao_aplicavel: bool | None = Field(
        description="TRUE quando numerador e denominador são 0 (escola não oferta a etapa BAS)."
    )
    is_razao_alunos_docente_inconsistente: bool | None = Field(
        description="TRUE quando o denominador é 0 com numerador > 0; razão NULL, nunca 0."
    )
    is_razao_alunos_docente_abaixo_porte: bool | None = Field(
        description="TRUE quando a matrícula da razão fica abaixo do porte mínimo."
    )

    possui_atu: bool | None = Field(
        description=(
            "TRUE = escola×ano existe no arquivo oficial ATU; FALSE = ausente do "
            "arquivo; null = não avaliado (não deve ocorrer)."
        )
    )
    possui_had: bool | None = Field(
        description=(
            "TRUE = escola×ano existe no arquivo oficial HAD; FALSE = ausente do "
            "arquivo; null = não avaliado (não deve ocorrer)."
        )
    )
    possui_dsu: bool | None = Field(
        description=(
            "TRUE = escola×ano existe no arquivo oficial DSU; FALSE = ausente do "
            "arquivo; null = não avaliado (não deve ocorrer)."
        )
    )

    atu_media_alunos_turma_creche: float | None = Field(
        description=(
            "ATU oficial INEP (alunos por turma, creche). NULL = ausente/suprimido "
            "no arquivo oficial; ver a flag `_missing`."
        )
    )
    is_atu_media_alunos_turma_creche_missing: bool | None = Field(
        description="TRUE = ATU ausente/suprimido no arquivo oficial na creche; FALSE = presente."
    )
    atu_media_alunos_turma_pre: float | None = Field(
        description=(
            "ATU oficial INEP (alunos por turma, pré-escola). NULL = ausente/suprimido "
            "no arquivo oficial; ver a flag `_missing`."
        )
    )
    is_atu_media_alunos_turma_pre_missing: bool | None = Field(
        description="TRUE = ATU ausente/suprimido no arquivo oficial na pré-escola; FALSE = presente."
    )
    atu_media_alunos_turma_fund_ai: float | None = Field(
        description=(
            "ATU oficial INEP (alunos por turma, fundamental anos iniciais). NULL = "
            "ausente/suprimido no arquivo oficial; ver a flag `_missing`."
        )
    )
    is_atu_media_alunos_turma_fund_ai_missing: bool | None = Field(
        description="TRUE = ATU ausente/suprimido no arquivo oficial no fund_ai; FALSE = presente."
    )
    atu_media_alunos_turma_fund_af: float | None = Field(
        description=(
            "ATU oficial INEP (alunos por turma, fundamental anos finais). NULL = "
            "ausente/suprimido no arquivo oficial; ver a flag `_missing`."
        )
    )
    is_atu_media_alunos_turma_fund_af_missing: bool | None = Field(
        description="TRUE = ATU ausente/suprimido no arquivo oficial no fund_af; FALSE = presente."
    )
    atu_media_alunos_turma_med: float | None = Field(
        description=(
            "ATU oficial INEP (alunos por turma, ensino médio). NULL = "
            "ausente/suprimido no arquivo oficial; ver a flag `_missing`."
        )
    )
    is_atu_media_alunos_turma_med_missing: bool | None = Field(
        description="TRUE = ATU ausente/suprimido no arquivo oficial no ensino médio; FALSE = presente."
    )

    had_media_horas_aula_creche: float | None = Field(
        description=(
            "HAD oficial INEP (horas-aula diárias médias, creche). NULL = "
            "ausente/suprimido no arquivo oficial; ver a flag `_missing`."
        )
    )
    is_had_media_horas_aula_creche_missing: bool | None = Field(
        description="TRUE = HAD ausente/suprimido no arquivo oficial na creche; FALSE = presente."
    )
    had_media_horas_aula_pre: float | None = Field(
        description=(
            "HAD oficial INEP (horas-aula diárias médias, pré-escola). NULL = "
            "ausente/suprimido no arquivo oficial; ver a flag `_missing`."
        )
    )
    is_had_media_horas_aula_pre_missing: bool | None = Field(
        description="TRUE = HAD ausente/suprimido no arquivo oficial na pré-escola; FALSE = presente."
    )
    had_media_horas_aula_fund_ai: float | None = Field(
        description=(
            "HAD oficial INEP (horas-aula diárias médias, fundamental anos iniciais). "
            "NULL = ausente/suprimido no arquivo oficial; ver a flag `_missing`."
        )
    )
    is_had_media_horas_aula_fund_ai_missing: bool | None = Field(
        description="TRUE = HAD ausente/suprimido no arquivo oficial no fund_ai; FALSE = presente."
    )
    had_media_horas_aula_fund_af: float | None = Field(
        description=(
            "HAD oficial INEP (horas-aula diárias médias, fundamental anos finais). "
            "NULL = ausente/suprimido no arquivo oficial; ver a flag `_missing`."
        )
    )
    is_had_media_horas_aula_fund_af_missing: bool | None = Field(
        description="TRUE = HAD ausente/suprimido no arquivo oficial no fund_af; FALSE = presente."
    )
    had_media_horas_aula_med: float | None = Field(
        description=(
            "HAD oficial INEP (horas-aula diárias médias, ensino médio). NULL = "
            "ausente/suprimido no arquivo oficial; ver a flag `_missing`."
        )
    )
    is_had_media_horas_aula_med_missing: bool | None = Field(
        description="TRUE = HAD ausente/suprimido no arquivo oficial no ensino médio; FALSE = presente."
    )

    dsu_pct_docentes_superior_creche: float | None = Field(
        description=(
            "DSU oficial INEP (% de funções docentes com curso superior, creche). "
            "NULL = ausente/suprimido no arquivo oficial; ver a flag `_missing`."
        )
    )
    is_dsu_pct_docentes_superior_creche_missing: bool | None = Field(
        description="TRUE = DSU ausente/suprimido no arquivo oficial na creche; FALSE = presente."
    )
    dsu_pct_docentes_superior_pre: float | None = Field(
        description=(
            "DSU oficial INEP (% de funções docentes com curso superior, pré-escola). "
            "NULL = ausente/suprimido no arquivo oficial; ver a flag `_missing`."
        )
    )
    is_dsu_pct_docentes_superior_pre_missing: bool | None = Field(
        description="TRUE = DSU ausente/suprimido no arquivo oficial na pré-escola; FALSE = presente."
    )
    dsu_pct_docentes_superior_fund_ai: float | None = Field(
        description=(
            "DSU oficial INEP (% de funções docentes com curso superior, fundamental "
            "anos iniciais). NULL = ausente/suprimido no arquivo oficial; ver a flag `_missing`."
        )
    )
    is_dsu_pct_docentes_superior_fund_ai_missing: bool | None = Field(
        description="TRUE = DSU ausente/suprimido no arquivo oficial no fund_ai; FALSE = presente."
    )
    dsu_pct_docentes_superior_fund_af: float | None = Field(
        description=(
            "DSU oficial INEP (% de funções docentes com curso superior, fundamental "
            "anos finais). NULL = ausente/suprimido no arquivo oficial; ver a flag `_missing`."
        )
    )
    is_dsu_pct_docentes_superior_fund_af_missing: bool | None = Field(
        description="TRUE = DSU ausente/suprimido no arquivo oficial no fund_af; FALSE = presente."
    )
    dsu_pct_docentes_superior_med: float | None = Field(
        description=(
            "DSU oficial INEP (% de funções docentes com curso superior, ensino médio). "
            "NULL = ausente/suprimido no arquivo oficial; ver a flag `_missing`."
        )
    )
    is_dsu_pct_docentes_superior_med_missing: bool | None = Field(
        description="TRUE = DSU ausente/suprimido no arquivo oficial no ensino médio; FALSE = presente."
    )

    # -- razão alunos/docente APROXIMADA por etapa (`fato_escola_etapa_ano`) --
    # Pass-through do serving (sem aritmética): valor + `tem_*` + as 4 flags D3
    # exclusivas por etapa de `_ETAPAS_RAZAO_APROX`. Por etapa é aproximação (o
    # docente que leciona em várias etapas é contado em cada uma; nota
    # `eficiencia_etapa_aproximacao` em `meta.definicoes`). Preenchidos para o
    # ano de referência da resposta (`ano` pedido ou o mais recente da série);
    # nos demais anos da série ficam `null` (ano não consultado — a leitura é
    # por ano e custa ~218 MB). `bas` continua com a razão exata acima.
    razao_alunos_docente_aprox_creche: float | None = Field(
        description=(
            "Razão alunos/docente aproximada (creche) — `fato_escola_etapa_ano."
            "razao_alunos_docente_aprox`, pass-through. Aproximação: o docente de "
            "várias etapas conta em cada uma. NULL quando ausente/flag D3; nunca 0."
        )
    )
    tem_razao_alunos_docente_aprox_creche: bool | None = Field(
        description="TRUE = creche tem indicador de razão no serving (`tem_razao_alunos_docente`); null = ano não consultado."
    )
    is_razao_alunos_docente_aprox_creche_missing: bool | None = Field(
        description="TRUE = numerador ou denominador da razão da creche é NULL na fonte; razão NULL, nunca 0."
    )
    is_razao_alunos_docente_aprox_creche_nao_aplicavel: bool | None = Field(
        description="TRUE = numerador e denominador são 0 (escola não oferta creche)."
    )
    is_razao_alunos_docente_aprox_creche_inconsistente: bool | None = Field(
        description="TRUE = denominador 0 com numerador > 0 na creche; razão NULL, nunca 0."
    )
    is_razao_alunos_docente_aprox_creche_abaixo_porte: bool | None = Field(
        description="TRUE = matrícula da creche abaixo do porte mínimo (10)."
    )
    razao_alunos_docente_aprox_pre: float | None = Field(
        description=(
            "Razão alunos/docente aproximada (pré-escola) — `fato_escola_etapa_ano."
            "razao_alunos_docente_aprox`, pass-through. Aproximação: o docente de "
            "várias etapas conta em cada uma. NULL quando ausente/flag D3; nunca 0."
        )
    )
    tem_razao_alunos_docente_aprox_pre: bool | None = Field(
        description="TRUE = pré-escola tem indicador de razão no serving (`tem_razao_alunos_docente`); null = ano não consultado."
    )
    is_razao_alunos_docente_aprox_pre_missing: bool | None = Field(
        description="TRUE = numerador ou denominador da razão da pré-escola é NULL na fonte; razão NULL, nunca 0."
    )
    is_razao_alunos_docente_aprox_pre_nao_aplicavel: bool | None = Field(
        description="TRUE = numerador e denominador são 0 (escola não oferta pré-escola)."
    )
    is_razao_alunos_docente_aprox_pre_inconsistente: bool | None = Field(
        description="TRUE = denominador 0 com numerador > 0 na pré-escola; razão NULL, nunca 0."
    )
    is_razao_alunos_docente_aprox_pre_abaixo_porte: bool | None = Field(
        description="TRUE = matrícula da pré-escola abaixo do porte mínimo (10)."
    )
    razao_alunos_docente_aprox_fund_ai: float | None = Field(
        description=(
            "Razão alunos/docente aproximada (fundamental anos iniciais) — "
            "`fato_escola_etapa_ano.razao_alunos_docente_aprox`, pass-through. "
            "Aproximação: o docente de várias etapas conta em cada uma. NULL "
            "quando ausente/flag D3; nunca 0."
        )
    )
    tem_razao_alunos_docente_aprox_fund_ai: bool | None = Field(
        description="TRUE = fundamental anos iniciais tem indicador de razão no serving (`tem_razao_alunos_docente`); null = ano não consultado."
    )
    is_razao_alunos_docente_aprox_fund_ai_missing: bool | None = Field(
        description="TRUE = numerador ou denominador da razão do fund_ai é NULL na fonte; razão NULL, nunca 0."
    )
    is_razao_alunos_docente_aprox_fund_ai_nao_aplicavel: bool | None = Field(
        description="TRUE = numerador e denominador são 0 (escola não oferta fundamental anos iniciais)."
    )
    is_razao_alunos_docente_aprox_fund_ai_inconsistente: bool | None = Field(
        description="TRUE = denominador 0 com numerador > 0 no fund_ai; razão NULL, nunca 0."
    )
    is_razao_alunos_docente_aprox_fund_ai_abaixo_porte: bool | None = Field(
        description="TRUE = matrícula do fund_ai abaixo do porte mínimo (10)."
    )
    razao_alunos_docente_aprox_fund_af: float | None = Field(
        description=(
            "Razão alunos/docente aproximada (fundamental anos finais) — "
            "`fato_escola_etapa_ano.razao_alunos_docente_aprox`, pass-through. "
            "Aproximação: o docente de várias etapas conta em cada uma. NULL "
            "quando ausente/flag D3; nunca 0."
        )
    )
    tem_razao_alunos_docente_aprox_fund_af: bool | None = Field(
        description="TRUE = fundamental anos finais tem indicador de razão no serving (`tem_razao_alunos_docente`); null = ano não consultado."
    )
    is_razao_alunos_docente_aprox_fund_af_missing: bool | None = Field(
        description="TRUE = numerador ou denominador da razão do fund_af é NULL na fonte; razão NULL, nunca 0."
    )
    is_razao_alunos_docente_aprox_fund_af_nao_aplicavel: bool | None = Field(
        description="TRUE = numerador e denominador são 0 (escola não oferta fundamental anos finais)."
    )
    is_razao_alunos_docente_aprox_fund_af_inconsistente: bool | None = Field(
        description="TRUE = denominador 0 com numerador > 0 no fund_af; razão NULL, nunca 0."
    )
    is_razao_alunos_docente_aprox_fund_af_abaixo_porte: bool | None = Field(
        description="TRUE = matrícula do fund_af abaixo do porte mínimo (10)."
    )
    razao_alunos_docente_aprox_med: float | None = Field(
        description=(
            "Razão alunos/docente aproximada (ensino médio) — `fato_escola_etapa_ano."
            "razao_alunos_docente_aprox`, pass-through. Aproximação: o docente de "
            "várias etapas conta em cada uma. NULL quando ausente/flag D3; nunca 0."
        )
    )
    tem_razao_alunos_docente_aprox_med: bool | None = Field(
        description="TRUE = ensino médio tem indicador de razão no serving (`tem_razao_alunos_docente`); null = ano não consultado."
    )
    is_razao_alunos_docente_aprox_med_missing: bool | None = Field(
        description="TRUE = numerador ou denominador da razão do ensino médio é NULL na fonte; razão NULL, nunca 0."
    )
    is_razao_alunos_docente_aprox_med_nao_aplicavel: bool | None = Field(
        description="TRUE = numerador e denominador são 0 (escola não oferta ensino médio)."
    )
    is_razao_alunos_docente_aprox_med_inconsistente: bool | None = Field(
        description="TRUE = denominador 0 com numerador > 0 no ensino médio; razão NULL, nunca 0."
    )
    is_razao_alunos_docente_aprox_med_abaixo_porte: bool | None = Field(
        description="TRUE = matrícula do ensino médio abaixo do porte mínimo (10)."
    )

    competicao: Competicao | None = Field(
        default=None,
        description=(
            "Ranking só com matrícula observada; `null` quando a escola-ano não tem "
            "linha em `mart_competidores`."
        ),
    )


class Indicators(BaseModel):
    co_entidade: str
    no_entidade: str | None
    co_municipio: str | None
    no_municipio: str | None
    items: list[IndicatorItem] = Field(description="Ordenado por nu_ano_censo ASC.")


class IndicatorsResponse(Envelope[Indicators]):
    pass
