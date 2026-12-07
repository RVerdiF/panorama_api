"""Caso de uso da razão despesa-educação/renda da POF (`t_38ccca44`).

`GET /v1/referencias/razao-educacao` publica `dim_razao_educacao` como **tabela
de referência nacional**: 14 linhas no grão `(edicao, classe_ordem)`, lista
plana e sem paginação. Nada é calculado aqui — a razão, os limites em SM e as
famílias expandidas vêm como publicados (NULL ≠ 0).

Decisões D3 do card:

* `data_referencia_precos` sai como veio do serving (`str | None`, ISO), sem
  conversão para `date` e **sem default**; quando alguma linha devolvida tem
  `null`, a resposta avisa `PRECOS_SEM_DATA_REFERENCIA` (a edição `2024-2025`
  não teve a data confirmada em fonte oficial);
* as colunas `fonte_*`/`sha256_*` saem planas, com o nome do serving, sem
  `COALESCE` e sem agrupar em objeto — são a evidência auditável de que o
  número não foi recalculado pela API.
"""

from __future__ import annotations

import logging
from typing import Any, Final, Mapping

from panorama_api.config import Settings
from panorama_api.contract import FONTE_BASE_POF, FONTE_ORGAO_IBGE, UNIVERSO_POF_BRASIL
from panorama_api.repositories.queries import RAZAO_EDUCACAO_ROW_CAP
from panorama_api.repositories.serving import ServingRepository
from panorama_api.schemas.common import build_meta
from panorama_api.schemas.razao import RazaoEducacaoItem, RazaoEducacaoResponse

logger = logging.getLogger(__name__)

TABELA_RAZAO = "dim_razao_educacao"

#: `meta.avisos`: alguma linha devolvida não tem data de referência dos preços.
AVISO_PRECOS_SEM_DATA = "PRECOS_SEM_DATA_REFERENCIA"

#: Definições semânticas publicadas em `meta.definicoes` (as 4 do card + a de
#: proveniência exigida por D3). É o que impede ler a razão como se fosse um
#: indicador municipal do Censo Escolar.
DEFINICOES: Final[dict[str, str]] = {
    "razao_educacao_renda": (
        "Despesa média mensal com Educação ÷ rendimento total e variação "
        "patrimonial médio mensal da unidade de consumo (POF/IBGE). NULL ≠ 0: "
        "é null quando algum dos termos é null ou quando a renda é ≤ 0 — "
        "nunca 0."
    ),
    "conceito_renda": (
        "A POF mede rendimento total da unidade de consumo, incluindo "
        "rendimento não monetário e variação patrimonial; o Censo Demográfico "
        "mede rendimento nominal monetário do responsável. A equivalência em "
        "salários mínimos alinha os cortes das faixas, não os conceitos: os "
        "números não são comparáveis 1:1 entre as duas fontes."
    ),
    "faixa_censo_id": (
        "Identificador da faixa de renda equivalente no Censo 2022, pelo "
        "mapeamento versionado `ingestion/pof_mapeamento_censo.csv`. O "
        "mapeamento alinha cortes em SM; não converte a razão da POF em "
        "indicador municipal."
    ),
    "fl_edicao_calibracao": (
        "2024-2025 é a edição de calibração/padrão do estudo (a série de "
        "referência para decisões); 2017-2018 é a edição histórica, mantida "
        "para comparação."
    ),
    "proveniencia": (
        "As colunas fonte_* e sha256_* são os pinos auditáveis dos insumos do "
        "IBGE: fonte_*_url é o endereço do arquivo, fonte_*_membro o arquivo "
        "dentro do ZIP, fonte_*_aba a aba/planilha lida; sha256_*_zip é o "
        "SHA-256 do ZIP publicado e sha256_*_membro o do membro extraído. "
        "Sai como publicado, sem COALESCE e sem agrupamento em objeto."
    ),
}


def _item(row: Mapping[str, Any]) -> RazaoEducacaoItem:
    """Mapeamento 1:1 das 31 colunas — sem cálculo e sem default numérico."""
    return RazaoEducacaoItem(
        edicao=row["edicao"],
        fl_edicao_calibracao=row.get("fl_edicao_calibracao"),
        classe_ordem=row["classe_ordem"],
        classe_rotulo=row.get("classe_rotulo"),
        renda_lim_inf_brl=row.get("renda_lim_inf_brl"),
        renda_lim_sup_brl=row.get("renda_lim_sup_brl"),
        renda_media_mensal_brl=row.get("renda_media_mensal_brl"),
        despesa_educacao_media_mensal_brl=row.get(
            "despesa_educacao_media_mensal_brl"
        ),
        razao_educacao_renda=row.get("razao_educacao_renda"),
        qt_familias_expandida=row.get("qt_familias_expandida"),
        qt_ucs_amostra=row.get("qt_ucs_amostra"),
        data_referencia_precos=row.get("data_referencia_precos"),
        faixa_censo_id=row.get("faixa_censo_id"),
        censo_lim_inf_brl=row.get("censo_lim_inf_brl"),
        censo_lim_sup_brl=row.get("censo_lim_sup_brl"),
        sm_ref_pof_brl=row.get("sm_ref_pof_brl"),
        sm_ref_censo_brl=row.get("sm_ref_censo_brl"),
        fonte_despesa_url=row.get("fonte_despesa_url"),
        fonte_despesa_membro=row.get("fonte_despesa_membro"),
        fonte_despesa_aba=row.get("fonte_despesa_aba"),
        sha256_despesa_zip=row.get("sha256_despesa_zip"),
        sha256_despesa_membro=row.get("sha256_despesa_membro"),
        fonte_renda_url=row.get("fonte_renda_url"),
        fonte_renda_membro=row.get("fonte_renda_membro"),
        fonte_renda_aba=row.get("fonte_renda_aba"),
        sha256_renda_zip=row.get("sha256_renda_zip"),
        sha256_renda_membro=row.get("sha256_renda_membro"),
        fonte_microdados_url=row.get("fonte_microdados_url"),
        fonte_microdados_membro=row.get("fonte_microdados_membro"),
        sha256_microdados_zip=row.get("sha256_microdados_zip"),
        sha256_microdados_membro=row.get("sha256_microdados_membro"),
    )


def _avisos(rows: list[dict[str, Any]]) -> list[str]:
    """`PRECOS_SEM_DATA_REFERENCIA` quando alguma linha devolvida não tem data.

    O aviso é sobre o que voltou, não sobre a tabela: `2017-2018` tem data em
    todas as linhas e não avisa; `2024-2025` não tem e avisa; edição não
    publicada devolve `data: []` e não avisa (não há preço servido).
    """
    if any(row.get("data_referencia_precos") is None for row in rows):
        return [AVISO_PRECOS_SEM_DATA]
    return []


def razao_educacao(
    repository: ServingRepository, settings: Settings, *, edicao: str | None
) -> RazaoEducacaoResponse:
    """Lista plana da POF; edição não publicada → `data: []` (200, ausência)."""
    rows = repository.get_razao_educacao(edicao=edicao)
    if len(rows) > RAZAO_EDUCACAO_ROW_CAP:
        # O grão publicado tem 14 linhas e o teto é a trava de resposta, não
        # paginação. Estourar significa que a dimensão cresceu sem revisão do
        # contrato: corta no teto e deixa o rastro no log (nada silencioso na
        # resposta, que continua sem `page`).
        logger.warning(
            "razao_educacao acima da trava de linhas: %s > %s",
            len(rows),
            RAZAO_EDUCACAO_ROW_CAP,
        )
        rows = rows[:RAZAO_EDUCACAO_ROW_CAP]

    data = [_item(row) for row in rows]
    meta = build_meta(
        contract_version=settings.contract_version,
        # A edição cobre dois anos: não existe um ano único a declarar e o
        # recorte geográfico é o Brasil, não um município (`cobertura` vazia).
        ano_referencia=None,
        etapa=None,
        universo=UNIVERSO_POF_BRASIL,
        tabela=TABELA_RAZAO,
        orgao=FONTE_ORGAO_IBGE,
        base=FONTE_BASE_POF,
        cobertura=None,
        avisos=_avisos(rows),
        definicoes=dict(DEFINICOES),
    )
    return RazaoEducacaoResponse(data=data, meta=meta)
