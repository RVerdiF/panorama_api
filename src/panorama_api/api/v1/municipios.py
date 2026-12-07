"""Endpoints municipais: contexto populacional e de renda (`t_d070bbf0`).

A rota é dedicada (`/v1/municipios/{co_municipio}/contexto`) em vez de um
enriquecimento de `/markets`: o grão (1 linha por município × ano de
referência), a fonte (IBGE, não INEP) e o universo (`municipios_mg`) são
distintos da mart de mercado.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends

from panorama_api.api.v1.deps import (
    PROBLEM_RESPONSES,
    get_app_settings,
    get_repository,
    unknown_params_guard,
)
from panorama_api.config import Settings
from panorama_api.core import validation
from panorama_api.repositories.serving import ServingRepository
from panorama_api.schemas.contexto import ContextoResponse
from panorama_api.services import contexto as service

router = APIRouter(tags=["municipios"])

#: O ano **não** é parâmetro: a linha servida é a mais recente da mart
#: (`ORDER BY nu_ano_referencia DESC LIMIT 1`). Qualquer query string responde 400.
CONTEXTO_PARAMS = frozenset()


@router.get(
    "/municipios/{co_municipio}/contexto",
    response_model=ContextoResponse,
    responses=PROBLEM_RESPONSES,
    summary=(
        "Contexto municipal: população (Censo 2022) e renda do responsável "
        "(mart_contexto_municipio)"
    ),
    dependencies=[Depends(unknown_params_guard(CONTEXTO_PARAMS))],
)
def contexto(
    co_municipio: str,
    repository: ServingRepository = Depends(get_repository),
    settings: Settings = Depends(get_app_settings),
) -> ContextoResponse:
    """Devolve a linha mais recente de `mart_contexto_municipio` do município."""
    municipio = validation.co_municipio(co_municipio)
    return service.contexto(repository, settings, co_municipio=municipio)
