"""Endpoints de referência: tabelas do IBGE que não são recorte de escolas.

A primeira rota é a razão despesa-educação/renda da POF (`t_38ccca44`). Ela é
**nacional** (`universo = pof_brasil`), não municipal, e vive em
`/v1/referencias/*` — junto de outras tabelas de referência, e não dentro de
`/v1/municipios/*`, para o caminho não sugerir um recorte geográfico que o dado
não tem.

A rota é pública: a v1 não tem autenticação por rota (o gate é o IAM do Cloud
Run) e criar uma rota "interna" exigiria um mecanismo que não existe. O que
protege o uso é a documentação metodológica obrigatória em `meta.definicoes`.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from panorama_api.api.v1.deps import (
    PROBLEM_RESPONSES,
    get_app_settings,
    get_repository,
    unknown_params_guard,
)
from panorama_api.config import Settings
from panorama_api.core import validation
from panorama_api.repositories.serving import ServingRepository
from panorama_api.schemas.razao import RazaoEducacaoResponse
from panorama_api.services import razao as service

router = APIRouter(tags=["referencias"])

#: Allowlist da rota. `edicao` é o único parâmetro: não existe `ano` (a edição
#: cobre dois anos) nem `etapa`. Qualquer outro nome responde 400.
RAZAO_EDUCACAO_PARAMS = frozenset({"edicao"})


@router.get(
    "/referencias/razao-educacao",
    response_model=RazaoEducacaoResponse,
    responses=PROBLEM_RESPONSES,
    summary="Razão despesa-educação/renda por classe de renda da POF (IBGE)",
    dependencies=[Depends(unknown_params_guard(RAZAO_EDUCACAO_PARAMS))],
)
def razao_educacao(
    edicao: str | None = Query(
        default=None,
        description=(
            "Edição da POF no formato AAAA-AAAA (ex.: `2024-2025`). Omitida, "
            "devolve as duas edições publicadas. Edição válida e não "
            "publicada devolve `data: []`."
        ),
        examples=["2024-2025"],
    ),
    repository: ServingRepository = Depends(get_repository),
    settings: Settings = Depends(get_app_settings),
) -> RazaoEducacaoResponse:
    """Lista plana de `dim_razao_educacao`: 14 linhas no grão edição × classe."""
    return service.razao_educacao(
        repository, settings, edicao=validation.edicao_pof(edicao)
    )
