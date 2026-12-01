"""Schemas de `/v1/mantenedoras/{cnpj_raiz}` e `/v1/mantenedoras/{cnpj_raiz}/share`.

`A1` (dimensão) e `A2` (market share da rede) do plano `t_d0b33dc0`.
"""

from __future__ import annotations

from pydantic import BaseModel, Field

from panorama_api.contract import Etapa
from panorama_api.schemas.common import Envelope, PagedEnvelope
from panorama_api.schemas.markets import ShareItem


class Mantenedora(BaseModel):
    """Linha de `dim_mantenedora` — as 5 colunas publicadas, sem agregação."""

    cnpj_raiz_mantenedora: str = Field(description="Raiz do CNPJ (8 dígitos, string)")
    no_grupo: str | None = Field(
        description=(
            "Rótulo estável do censo (`'Rede CNPJ <raiz>'`). **Não** é a razão "
            "social da empresa."
        )
    )
    no_municipio_principal: str | None
    cnpj_completo_amostra: str | None = Field(
        description="CNPJ completo de uma escola da rede (amostra), nunca da matriz."
    )
    nu_ano_ultimo_registro: int | None = Field(
        description="Ano do último registro de escola da rede no censo."
    )


class MantenedoraShareItem(ShareItem):
    """Item de share por CNPJ raiz: mesmos campos de `ShareItem` + a geografia.

    Os campos de `ShareItem` vêm da mart **como estão** (nunca recalculados); o
    grão `co_municipio × nu_ano_censo × etapa` sai explícito porque nesta rota
    não há um município/etapa no envelope.
    """

    co_municipio: str
    nu_ano_censo: int
    etapa: Etapa


class MantenedoraShare(BaseModel):
    cnpj_raiz: str
    items: list[MantenedoraShareItem] = Field(
        description=(
            "Uma linha por `co_municipio × nu_ano_censo × etapa`. Lista vazia "
            "significa ausência de linha no recorte, **não** share zero."
        )
    )


class MantenedoraResponse(Envelope[Mantenedora]):
    pass


class MantenedoraShareResponse(PagedEnvelope[MantenedoraShare]):
    pass
