"""Endpoints de mantenedora (rede/grupo econômico): dimensão, share e resumo.

`A1` (`/v1/mantenedoras/{cnpj_raiz}`) responde só a dimensão `dim_mantenedora`;
`A2` (`/v1/mantenedoras/{cnpj_raiz}/share`) responde o share da rede em
`mart_market_share`, sempre com `entidade_tipo = 'mantenedora'` fixo no SQL —
não existe parâmetro de query para trocar o tipo de entidade (D3).
`V7-D R1` (`/v1/mantenedoras/{cnpj_raiz}/resumo`) responde série, unidades e
oferta da rede com 2 consultas (`mart_escola_indicadores` + `mart_mercado` /
`mart_escola`), em recorte municipal (`co_municipio`) ou estadual (MG).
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
    RedeResumoResponse,
)
from panorama_api.services import mantenedoras as service

router = APIRouter(tags=["mantenedoras"])

#: A dimensão não tem parâmetro de query: qualquer um responde 400.
MANTENEDORA_PARAMS = frozenset()
#: `entidade_tipo` **não** está aqui de propósito: é filtro fixo do endpoint.
MANTENEDORA_SHARE_PARAMS = frozenset({"ano", "etapa", "co_municipio", "limit", "offset"})
#: `V7-D R1`: só `co_municipio` (recorte) e `ano` (referência) são aceitos.
MANTENEDORA_RESUMO_PARAMS = frozenset({"co_municipio", "ano"})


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
    """Devolve as 6 colunas de `dim_mantenedora`; nada é agregado (D1)."""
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


@router.get(
    "/mantenedoras/{cnpj_raiz}/resumo",
    response_model=RedeResumoResponse,
    responses=PROBLEM_RESPONSES,
    summary="Resumo da rede: série anual, unidades e oferta (V7-D R1)",
    dependencies=[Depends(unknown_params_guard(MANTENEDORA_RESUMO_PARAMS))],
)
def mantenedora_resumo(
    cnpj_raiz: str,
    co_municipio: str | None = Query(
        None,
        description="Código IBGE de MG (^31\\d{5}$); ausente = recorte estadual",
    ),
    ano: int | None = Query(
        None, description="Ano do censo; ausente = maior ano de APP_ANOS_DISPONIVEIS"
    ),
    repository: ServingRepository = Depends(get_repository),
    settings: Settings = Depends(get_app_settings),
) -> RedeResumoResponse:
    """Série anual da rede (municipal ou MG), unidades do ano e oferta por etapa.

    `cnpj_raiz` fora de 8 dígitos → 422; `co_municipio` fora de `^31\\d{5}$` →
    422; parâmetro fora da allowlist → 400. Raiz sem escola privada ativa de MG
    em ano algum (ou sem unidade no município em ano algum) → 404. Ausência de
    unidade no ano pedido é 200 com `unidades: []` — nunca zero.
    """
    raiz = validation.cnpj_raiz(cnpj_raiz)
    municipio = (
        validation.co_municipio(co_municipio, loc="query")
        if co_municipio is not None
        else None
    )
    ano_ref = validation.ano(ano)
    return service.resumo(
        repository,
        settings,
        cnpj_raiz=raiz,
        co_municipio=municipio,
        ano=ano_ref,
    )
