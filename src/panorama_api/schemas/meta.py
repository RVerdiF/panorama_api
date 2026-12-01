"""Schema do `GET /v1/meta`: o que está publicado no serving.

`data` traz exatamente as 5 colunas de `meta_publicacao` mais a idade do
snapshot em memória; não é recorte de escolas, então não há `page` (envelope
`{data, meta}` — decisão D4 do card `t_a47b53c7`).
"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field

from panorama_api.schemas.common import Envelope


class MetaPublicacaoData(BaseModel):
    """Linha de `meta_publicacao` + idade do cache in-process."""

    active_run_id: str | None = Field(
        description="Run de publicação ativo (`meta_publicacao.active_run_id`)."
    )
    generation: int | None = Field(
        description="Geração do run publicado; `null` quando a view não a publica."
    )
    published_at: datetime | None = Field(
        description="Instante da publicação (UTC), como publicado na view."
    )
    anos_disponiveis: list[int] = Field(
        description=(
            "Anos publicados (`ARRAY<INT64>`). É esta lista que alimenta o "
            "seletor de ano do front e a validação de `ano`."
        )
    )
    ano_mais_recente: int | None = Field(
        description="Ano mais recente publicado (default do seletor)."
    )
    snapshot_idade_segundos: int = Field(
        ge=0,
        description=(
            "Segundos desde a leitura do snapshot em memória. Snapshot velho "
            "continua sendo servido com `200`; este campo é o que sinaliza a idade."
        ),
    )


class MetaResponse(Envelope[MetaPublicacaoData]):
    """Envelope `{data, meta}` — este endpoint não pagina."""
