"""`GET /health` — liveness, sem consulta analítica (não toca no BigQuery).

`contract` continua nomeando o par declarado (`serving-marts/<versão>`), agora
`mvp-3` (decisão D1). `generation`/`active_run_id` são o que está **publicado**
segundo o snapshot em memória de `meta_publicacao`: `null` enquanto nenhum
snapshot existir. O handler **nunca** dispara a leitura (usa `peek()`), então
`/health` responde `200` mesmo com o BigQuery fora — a idade do snapshot é
sinalizada em `/v1/meta`, não aqui (decisão D6).
"""

from __future__ import annotations

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from panorama_api import __version__
from panorama_api.config import Settings
from panorama_api.contract import CONTRACT
from panorama_api.services.meta import MetaRuntime

router = APIRouter()


class Health(BaseModel):
    status: str
    version: str
    contract: str
    generation: int | None = Field(
        default=None,
        description="Geração publicada (`meta_publicacao.generation`); `null` sem snapshot.",
    )
    active_run_id: str | None = Field(
        default=None,
        description="Run publicado (`meta_publicacao.active_run_id`); `null` sem snapshot.",
    )


@router.get(
    "/health",
    response_model=Health,
    tags=["health"],
    summary="Liveness da API (sem BigQuery)",
)
def health(request: Request) -> Health:
    settings: Settings = request.app.state.settings
    runtime: MetaRuntime | None = getattr(request.app.state, "meta", None)
    # `peek()` só lê o cache: nenhuma consulta ao BigQuery nesta requisição.
    snapshot = runtime.peek() if runtime is not None else None
    publicado = snapshot.meta if snapshot is not None else None
    return Health(
        status="ok",
        version=__version__,
        contract=f"{CONTRACT}/{settings.contract_version}",
        generation=publicado.generation if publicado is not None else None,
        active_run_id=publicado.active_run_id if publicado is not None else None,
    )
