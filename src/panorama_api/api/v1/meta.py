"""`GET /v1/meta` — o que está publicado (run, geração e anos).

Serve o snapshot de `meta_publicacao` mantido em cache pelo
:class:`panorama_api.services.meta.MetaRuntime`. Sem snapshot algum a resposta
é `503 FONTE_INDISPONIVEL` (problem+json); com snapshot **velho** é `200` e a
idade vai em `data.snapshot_idade_segundos` (decisão D4).

A resposta sai com `Cache-Control: no-store`: ela descreve o estado de runtime
(muda quando a publicação muda, sem deploy de código), então o cache HTTP de 1
dia do `/v1` mentiria — o middleware respeita o veto e não a guarda no LRU.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response

from panorama_api.api.v1.deps import (
    PROBLEM_RESPONSES,
    unknown_params_guard,
)
from panorama_api.config import Settings
from panorama_api.contract import UNIVERSO_PUBLICACAO
from panorama_api.core.errors import ErrorCode, ProblemError
from panorama_api.schemas.common import build_meta
from panorama_api.schemas.meta import MetaPublicacaoData, MetaResponse
from panorama_api.services.meta import MetaRuntime

router = APIRouter(tags=["meta"])

#: `/v1/meta` não aceita parâmetro nenhum (mesma política dos outros endpoints).
META_PARAMS: frozenset[str] = frozenset()


@router.get(
    "/meta",
    response_model=MetaResponse,
    responses=PROBLEM_RESPONSES,
    summary="Publicação ativa: run, geração e anos disponíveis (meta_publicacao)",
    dependencies=[Depends(unknown_params_guard(META_PARAMS))],
)
def meta(request: Request, response: Response) -> MetaResponse:
    runtime: MetaRuntime = request.app.state.meta
    settings: Settings = request.app.state.settings

    snapshot = runtime.snapshot()
    if snapshot is None:
        raise ProblemError(
            ErrorCode.FONTE_INDISPONIVEL, "metadados de publicação indisponíveis"
        )

    anos = runtime.anos()
    publicado = snapshot.meta
    data = MetaPublicacaoData(
        active_run_id=publicado.active_run_id,
        generation=publicado.generation,
        published_at=publicado.published_at,
        anos_disponiveis=list(anos.anos),
        ano_mais_recente=publicado.ano_mais_recente,
        snapshot_idade_segundos=runtime.idade_segundos(snapshot),
    )
    body = MetaResponse(
        data=data,
        meta=build_meta(
            contract_version=settings.contract_version,
            ano_referencia=publicado.ano_mais_recente,
            etapa=None,
            universo=UNIVERSO_PUBLICACAO,
            tabela="meta_publicacao",
            avisos=anos.avisos,
        ),
    )
    # Veta o cache HTTP/LRU: o corpo depende do run publicado, não da
    # `DATA_VERSION` do deploy (ver `core/http_cache.py::_vetoed`).
    response.headers["Cache-Control"] = "no-store"
    return body
