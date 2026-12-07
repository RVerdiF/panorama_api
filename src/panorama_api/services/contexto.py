"""Caso de uso do contexto municipal (`t_d070bbf0`).

`GET /v1/municipios/{co_municipio}/contexto` responde **uma** linha de
`mart_contexto_municipio`: a do ano de referência mais recente do município.
Nada é agregado na API — as 29 colunas vêm como publicadas na mart (NULL ≠ 0).
A fonte é o IBGE (Censo Demográfico 2022 + Estimativas), não o Censo Escolar.
"""

from __future__ import annotations

from typing import Any, Final, Mapping

from panorama_api.config import Settings
from panorama_api.contract import (
    FONTE_BASE_CENSO_DEMOGRAFICO_2022,
    FONTE_ORGAO_IBGE,
    UNIVERSO_MUNICIPIOS_MG,
)
from panorama_api.core.errors import not_found
from panorama_api.repositories.serving import ServingRepository
from panorama_api.schemas.common import build_meta
from panorama_api.schemas.contexto import ContextoMunicipio, ContextoResponse

TABELA_CONTEXTO = "mart_contexto_municipio"

#: Definições semânticas publicadas em `meta.definicoes` (as 5 do card).
DEFINICOES: Final[dict[str, str]] = {
    "pop_5_14": (
        "Soma de pop_5_9 + pop_10_14 (Censo Demográfico 2022); NULL quando "
        "qualquer parcela é NULL. É o único campo derivado de faixa etária."
    ),
    "pop_15_19": (
        "Faixa de 15 a 19 anos. Proxy da faixa de 15 a 17 (ensino médio): "
        "inclui 18 e 19 anos, portanto superestima a faixa de referência."
    ),
    "renda_responsavel_media": (
        "Rendimento nominal médio mensal dos responsáveis com rendimento "
        "(Censo Demográfico 2022). Não é renda per capita e não deve ser "
        "derivada."
    ),
    "renda_responsavel_mediana": (
        "Rendimento nominal mediano mensal dos responsáveis com rendimento "
        "(Censo Demográfico 2022). Não é renda per capita e não deve ser "
        "derivada."
    ),
    "pop_estimada": (
        "População estimada de 2026 (série de Estimativas, com "
        "nu_ano_estimativa próprio). Série distinta do Censo Demográfico 2022: "
        "não comparar os anos."
    ),
}


def _contexto(row: Mapping[str, Any]) -> ContextoMunicipio:
    """Mapeamento 1:1 das 29 colunas — sem cálculo, sem default numérico."""
    return ContextoMunicipio(
        co_municipio=row["co_municipio"],
        nu_ano_referencia=row["nu_ano_referencia"],
        pop_total=row.get("pop_total"),
        pop_0_4=row.get("pop_0_4"),
        pop_5_9=row.get("pop_5_9"),
        pop_10_14=row.get("pop_10_14"),
        pop_15_19=row.get("pop_15_19"),
        pop_20_24=row.get("pop_20_24"),
        pop_25_29=row.get("pop_25_29"),
        pop_30_39=row.get("pop_30_39"),
        pop_40_49=row.get("pop_40_49"),
        pop_50_59=row.get("pop_50_59"),
        pop_60_69=row.get("pop_60_69"),
        pop_70_mais=row.get("pop_70_mais"),
        pop_5_14=row.get("pop_5_14"),
        qt_responsaveis_dpp=row.get("qt_responsaveis_dpp"),
        renda_responsavel_media=row.get("renda_responsavel_media"),
        renda_responsavel_mediana=row.get("renda_responsavel_mediana"),
        pop_estimada=row.get("pop_estimada"),
        nu_ano_estimativa=row.get("nu_ano_estimativa"),
        fonte_edicao_demografia=row.get("fonte_edicao_demografia"),
        fonte_arquivo_demografia=row.get("fonte_arquivo_demografia"),
        sha256_insumo_demografia=row.get("sha256_insumo_demografia"),
        fonte_edicao_renda=row.get("fonte_edicao_renda"),
        fonte_arquivo_renda=row.get("fonte_arquivo_renda"),
        sha256_insumo_renda=row.get("sha256_insumo_renda"),
        fonte_edicao_pop=row.get("fonte_edicao_pop"),
        fonte_arquivo_pop=row.get("fonte_arquivo_pop"),
        sha256_insumo_pop=row.get("sha256_insumo_pop"),
    )


def contexto(
    repository: ServingRepository, settings: Settings, *, co_municipio: str
) -> ContextoResponse:
    """Contexto do município; sem linha em `mart_contexto_municipio` → 404."""
    row = repository.get_contexto_municipio(co_municipio)
    if row is None:
        raise not_found(
            f"município {co_municipio} sem linha em {TABELA_CONTEXTO}"
        )

    data = _contexto(row)
    meta = build_meta(
        contract_version=settings.contract_version,
        ano_referencia=data.nu_ano_referencia,
        etapa=None,
        universo=UNIVERSO_MUNICIPIOS_MG,
        tabela=TABELA_CONTEXTO,
        orgao=FONTE_ORGAO_IBGE,
        base=FONTE_BASE_CENSO_DEMOGRAFICO_2022,
        cobertura=None,
        definicoes=dict(DEFINICOES),
    )
    return ContextoResponse(data=data, meta=meta)
