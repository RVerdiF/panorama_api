"""Schema de `GET /v1/municipios/{co_municipio}/contexto` (`t_d070bbf0`).

As 29 colunas de `mart_contexto_municipio`, na ordem do schema esperado
(`EXPECTED_COLUMNS`) — nenhuma é derivada na API. NULL ≠ 0: campo sem dado
sai como `null`, nunca como 0, e não existe default numérico no schema.
"""

from __future__ import annotations

from pydantic import BaseModel, Field

from panorama_api.schemas.common import Envelope


class ContextoMunicipio(BaseModel):
    """Linha de `mart_contexto_municipio`: população e renda do município.

    O grão é 1 linha por município × ano de referência. Não há
    `renda_per_capita` (a mart não publica essa métrica e derivá-la seria
    aritmética sobre renda) nem `pop_0_5`/`pop_6_10`/`pop_11_14` (as faixas
    publicadas são as do Censo 2022: `pop_0_4`, `pop_5_9`, `pop_10_14`...).
    """

    co_municipio: str
    nu_ano_referencia: int = Field(
        description="Ano de referência da linha (Censo Demográfico 2022)."
    )
    pop_total: int | None
    pop_0_4: int | None
    pop_5_9: int | None
    pop_10_14: int | None
    pop_15_19: int | None = Field(
        description=(
            "Faixa de 15 a 19 anos. Proxy da faixa de 15 a 17 (ensino médio): "
            "inclui 18 e 19 anos e superestima a faixa de referência."
        )
    )
    pop_20_24: int | None
    pop_25_29: int | None
    pop_30_39: int | None
    pop_40_49: int | None
    pop_50_59: int | None
    pop_60_69: int | None
    pop_70_mais: int | None
    pop_5_14: int | None = Field(
        description=(
            "pop_5_9 + pop_10_14 (Censo 2022), como publicado na mart; `null` "
            "quando qualquer parcela é `null`."
        )
    )
    qt_responsaveis_dpp: int | None
    renda_responsavel_media: float | None = Field(
        description=(
            "Rendimento nominal médio mensal dos responsáveis com rendimento. "
            "Não é renda per capita."
        )
    )
    renda_responsavel_mediana: float | None = Field(
        description=(
            "Rendimento nominal mediano mensal dos responsáveis com rendimento. "
            "Não é renda per capita."
        )
    )
    pop_estimada: int | None = Field(
        description=(
            "População estimada de 2026 (Estimativas). Série distinta do "
            "Censo 2022: não comparar os anos."
        )
    )
    nu_ano_estimativa: int | None = Field(
        description="Ano da estimativa populacional (`pop_estimada`)."
    )
    fonte_edicao_demografia: str | None
    fonte_arquivo_demografia: str | None
    sha256_insumo_demografia: str | None
    fonte_edicao_renda: str | None
    fonte_arquivo_renda: str | None
    sha256_insumo_renda: str | None
    fonte_edicao_pop: str | None
    fonte_arquivo_pop: str | None
    sha256_insumo_pop: str | None


class ContextoResponse(Envelope[ContextoMunicipio]):
    pass
