"""Casos de uso de mantenedora: dimensão (`A1`) e share da rede (`A2`).

`A1` — `GET /v1/mantenedoras/{cnpj_raiz}` devolve **só** as colunas de
`dim_mantenedora`. Nenhuma contagem/soma da rede é calculada aqui: KPI de rede
não pertence à dimensão (decisão D1 do card `t_b50f6af9`). A disponibilidade de
métrica é respondida por `/share`.
"""

from __future__ import annotations

from typing import Any, Mapping

from panorama_api.config import Settings
from panorama_api.contract import (
    UNIVERSO_ESCOLAS_ATIVAS_MG,
    UNIVERSO_ESCOLAS_MG,
    Etapa,
)
from panorama_api.core.errors import not_found
from panorama_api.repositories.serving import ServingRepository
from panorama_api.schemas.common import build_meta, page_from
from panorama_api.schemas.mantenedoras import (
    Mantenedora,
    MantenedoraResponse,
    MantenedoraShare,
    MantenedoraShareItem,
    MantenedoraShareResponse,
)
from panorama_api.services.mappers import flags_abaixo_porte
from panorama_api.services.markets import _share_item

TABELA_MANTENEDORA = "dim_mantenedora"
TABELA_SHARE = "mart_market_share"

#: `no_grupo` é rótulo do censo (`'Rede CNPJ <raiz>'`), nunca a razão social.
DEFINICAO_NO_GRUPO = (
    "Rótulo estável do censo ('Rede CNPJ <raiz>'). Não é a razão social da "
    "empresa nem o nome fantasia do grupo econômico."
)

#: Definição obrigatória do recorte de `/share` (D8).
DEFINICAO_ENTIDADE_TIPO = (
    "linhas agregadas por CNPJ raiz (mart_market_share.entidade_tipo='mantenedora')"
)


def _mantenedora(row: Mapping[str, Any]) -> Mantenedora:
    return Mantenedora(
        cnpj_raiz_mantenedora=row["cnpj_raiz_mantenedora"],
        no_grupo=row.get("no_grupo"),
        no_municipio_principal=row.get("no_municipio_principal"),
        cnpj_completo_amostra=row.get("cnpj_completo_amostra"),
        nu_ano_ultimo_registro=row.get("nu_ano_ultimo_registro"),
    )


def mantenedora(
    repository: ServingRepository, settings: Settings, *, cnpj_raiz: str
) -> MantenedoraResponse:
    """Lookup da dimensão: raiz ausente de `dim_mantenedora` → 404."""
    row = repository.get_mantenedora(cnpj_raiz)
    if row is None:
        raise not_found(f"mantenedora {cnpj_raiz} não encontrada em dim_mantenedora")

    meta = build_meta(
        contract_version=settings.contract_version,
        ano_referencia=row.get("nu_ano_ultimo_registro"),
        etapa="bas",
        universo=UNIVERSO_ESCOLAS_MG,
        tabela=TABELA_MANTENEDORA,
        definicoes={"no_grupo": DEFINICAO_NO_GRUPO},
    )
    return MantenedoraResponse(data=_mantenedora(row), meta=meta)


def mantenedora_share(
    repository: ServingRepository,
    settings: Settings,
    *,
    cnpj_raiz: str,
    ano: int,
    etapa: Etapa | None,
    co_municipio: str | None,
    limit: int,
    offset: int,
) -> MantenedoraShareResponse:
    """Share da rede: dimensão ausente → 404; sem linha no recorte → 200 `items: []`."""
    if repository.get_mantenedora(cnpj_raiz) is None:
        raise not_found(f"mantenedora {cnpj_raiz} não encontrada em dim_mantenedora")

    fetched = repository.get_mantenedora_share(
        cnpj_raiz=cnpj_raiz,
        ano=ano,
        etapa=etapa,
        co_municipio=co_municipio,
        limit=limit,
        offset=offset,
    )
    rows, page = page_from(fetched, limit=limit, offset=offset)

    meta = build_meta(
        contract_version=settings.contract_version,
        ano_referencia=ano,
        etapa=etapa,
        universo=UNIVERSO_ESCOLAS_ATIVAS_MG,
        tabela=TABELA_SHARE,
        avisos=flags_abaixo_porte(rows),
        definicoes={"entidade_tipo": DEFINICAO_ENTIDADE_TIPO},
    )
    data = MantenedoraShare(
        cnpj_raiz=cnpj_raiz,
        items=[_item(row) for row in rows],
    )
    return MantenedoraShareResponse(data=data, meta=meta, page=page)


def _item(row: Mapping[str, Any]) -> MantenedoraShareItem:
    """Item de share: mapeamento único de `ShareItem` + a geografia do grão."""
    base = _share_item(row, "mantenedora")
    return MantenedoraShareItem(
        **base.model_dump(),
        co_municipio=row["co_municipio"],
        nu_ano_censo=row["nu_ano_censo"],
        etapa=row["etapa"],
    )
