"""Endpoints de mantenedora (rede/grupo econômico): dimensão e market share.

`A1` (`/v1/mantenedoras/{cnpj_raiz}`) responde só a dimensão `dim_mantenedora`;
`A2` (`/v1/mantenedoras/{cnpj_raiz}/share`) responde o share da rede em
`mart_market_share`, sempre com `entidade_tipo = 'mantenedora'` fixo no SQL —
não existe parâmetro de query para trocar o tipo de entidade (D3).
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
from panorama_api.core.errors import bad_request
from panorama_api.repositories.serving import ServingRepository
from panorama_api.schemas.mantenedoras import (
    MantenedoraResponse,
    MantenedoraShareResponse,
)
from panorama_api.services import mantenedoras as service

router = APIRouter(tags=["mantenedoras"])

#: A dimensão não tem parâmetro de query: qualquer um responde 400.
MANTENEDORA_PARAMS = frozenset()
#: `entidade_tipo` **não** está aqui de propósito: é filtro fixo do endpoint.
MANTENEDORA_SHARE_PARAMS = frozenset({"ano", "etapa", "co_municipio", "limit", "offset"})


@router.get(
    "/mantenedoras/{cnpj_raiz}",
    response_model=MantenedoraResponse,
    responses=PROBLEM_RESPONSES,
    summary="Mantenedora por CNPJ raiz (dim_mantenedora)",
    dependencies=[Depends(unknown_params_guard(MANTENEDORA_PARAMS))],
)
def mantenedora(
    cnpj_raiz: str,
    repository: ServingRepository = Depends(get_repository),
    settings: Settings = Depends(get_app_settings),
) -> MantenedoraResponse:
    """Devolve as 5 colunas de `dim_mantenedora`; nada é agregado (D1)."""
    raiz = validation.cnpj_raiz(cnpj_raiz)
    return service.mantenedora(repository, settings, cnpj_raiz=raiz)


@router.get(
    "/mantenedoras/{cnpj_raiz}/share",
    response_model=MantenedoraShareResponse,
    responses=PROBLEM_RESPONSES,
    summary="Market share da mantenedora (mart_market_share, entidade_tipo mantenedora)",
    dependencies=[Depends(unknown_params_guard(MANTENEDORA_SHARE_PARAMS))],
)
def mantenedora_share(
    cnpj_raiz: str,
    ano: int | None = Query(
        None, description="Ano do censo (obrigatório: ausência responde 400)"
    ),
    etapa: str | None = Query(None, description="Etapa; ao menos ela ou `co_municipio`"),
    co_municipio: str | None = Query(
        None, description="Código IBGE de MG (^31\\d{5}$); ao menos ele ou `etapa`"
    ),
    limit: int | None = Query(None),
    offset: int | None = Query(None),
    repository: ServingRepository = Depends(get_repository),
    settings: Settings = Depends(get_app_settings),
) -> MantenedoraShareResponse:
    """`ano` + (`etapa` ou `co_municipio`) são obrigatórios (D4)."""
    raiz = validation.cnpj_raiz(cnpj_raiz)
    if ano is None:
        raise bad_request("ano é obrigatório", loc=("query", "ano"))
    ano_ref = validation.ano(ano, required=True)
    etapa_ref = validation.etapa(etapa)
    municipio = (
        validation.co_municipio(co_municipio, loc="query")
        if co_municipio is not None
        else None
    )
    if etapa_ref is None and municipio is None:
        raise bad_request(
            "informe etapa ou co_municipio além de ano "
            "(sem o segundo filtro o scan não é limitado)",
            loc=("query", "etapa"),
        )
    limite = validation.limit(limit, default=50, maximum=200)
    deslocamento = validation.offset(offset)

    return service.mantenedora_share(
        repository,
        settings,
        cnpj_raiz=raiz,
        ano=ano_ref,
        etapa=etapa_ref,
        co_municipio=municipio,
        limit=limite,
        offset=deslocamento,
    )
