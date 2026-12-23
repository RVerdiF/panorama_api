"""Caso de uso do potencial do entorno (`GET /v1/schools/{co_entidade}/potencial`).

Fonte única: `mart_potencial_escola` (contrato `mvp-8`, grão
`co_entidade × nu_ano_censo`), uma consulta pass-through — sem cálculo, sem
`COALESCE`, sem arredondar. `NULL` sai `null` (ausência de estimativa nunca é
`0`): o estado vem discriminado em `status_estimativa`.
"""

from __future__ import annotations

from typing import Any, Final, Mapping

from panorama_api.config import Settings
from panorama_api.contract import UNIVERSO_ESCOLAS_PRIVADAS_ATIVAS_MG
from panorama_api.core.errors import ano_fora_do_contrato, not_found
from panorama_api.repositories.serving import ServingRepository
from panorama_api.schemas.common import build_meta
from panorama_api.schemas.potencial import Potencial, PotencialItem, PotencialResponse

TABELA_POTENCIAL = "mart_potencial_escola"

#: Códigos de aviso proprietários desta rota (`meta.avisos`). O texto literal
#: exibido ao usuário fica no front (`[POTENCIAL-3]`, board `panorama-frontend`)
#: — a API só declara o código de condição observada, como nas demais rotas.
AVISO_POTENCIAL_RAIO_CENARIO: Final = "POTENCIAL_RAIO_CENARIO"
AVISO_POTENCIAL_RAIO_SEM_COORDENADA: Final = "POTENCIAL_RAIO_SEM_COORDENADA"

#: Estados 1/2 da precedência do mart (sem coordenada utilizável).
_STATUS_SEM_RAIO: Final = frozenset({"sem_coordenada", "precisao_insuficiente"})


def _aviso_potencial(rows: list[Mapping[str, Any]]) -> list[str]:
    """Códigos de aviso observados no recorte devolvido.

    `POTENCIAL_RAIO_CENARIO` quando alguma linha tem `status_estimativa = "ok"`
    (a leitura depende do raio — cenário de distância, não área de captação);
    `POTENCIAL_RAIO_SEM_COORDENADA` quando alguma linha está sem coordenada
    utilizável (status 1/2: `sem_coordenada` ou `precisao_insuficiente`).
    Ordem fixa e sem duplicatas; nenhum aviso nasce de condição não observada.
    """
    status = {row.get("status_estimativa") for row in rows}
    avisos: list[str] = []
    if "ok" in status:
        avisos.append(AVISO_POTENCIAL_RAIO_CENARIO)
    if status & _STATUS_SEM_RAIO:
        avisos.append(AVISO_POTENCIAL_RAIO_SEM_COORDENADA)
    return avisos


def _potencial_item(row: Mapping[str, Any]) -> PotencialItem:
    """Pass-through 1:1 das 14 colunas de resposta de `mart_potencial_escola`.

    Nenhum cálculo e nenhum default: `NULL` continua `None` (`row.get`) e os
    floats saem com a precisão publicada — sem `COALESCE`, sem arredondar.
    """
    return PotencialItem(
        nu_ano_censo=row["nu_ano_censo"],
        status_estimativa=row["status_estimativa"],
        motivo_sem_raio=row.get("motivo_sem_raio"),
        ticket_implicito_min=row.get("ticket_implicito_min"),
        ticket_implicito_max=row.get("ticket_implicito_max"),
        ticket_implicito_anel_1_5=row.get("ticket_implicito_anel_1_5"),
        ticket_implicito_anel_3=row.get("ticket_implicito_anel_3"),
        ticket_implicito_anel_5=row.get("ticket_implicito_anel_5"),
        razao_ticket_aneis=row.get("razao_ticket_aneis"),
        flg_divergencia_ticket_anel=row.get("flg_divergencia_ticket_anel"),
        qt_mat_bas=row.get("qt_mat_bas"),
        is_qt_mat_bas_missing=row.get("is_qt_mat_bas_missing"),
        estimativa_gasto_escola_min_mensal=row.get(
            "estimativa_gasto_escola_min_mensal"
        ),
        estimativa_gasto_escola_max_mensal=row.get(
            "estimativa_gasto_escola_max_mensal"
        ),
    )


def school_potencial(
    repository: ServingRepository,
    settings: Settings,
    *,
    co_entidade: str,
    ano: int | None,
) -> PotencialResponse:
    """Estimativa de gasto potencial da escola (série anual ou um ano).

    Erros na semântica de `/indicators`: escola fora do recorte MG → 404
    `NAO_ENCONTRADO`; escola em MG fora do universo do mart (pública/inativa)
    → 404 `NAO_ENCONTRADO`; `ano` sem linha mas com série → 404
    `ANO_FORA_DO_CONTRATO` com os anos disponíveis. Nunca `200` com lista
    vazia e nunca `0` no lugar de ausência.
    """
    rows = repository.get_school_potencial(co_entidade=co_entidade, ano=ano)
    if not rows:
        school = repository.get_school(co_entidade)
        if school is None:
            raise not_found(f"escola {co_entidade} não encontrada no recorte MG")
        if ano is not None:
            disponiveis = repository.get_school_potencial(
                co_entidade=co_entidade, ano=None
            )
            if disponiveis:
                anos = sorted(row["nu_ano_censo"] for row in disponiveis)
                raise ano_fora_do_contrato(
                    f"escola {co_entidade} não tem estimativa de gasto potencial "
                    f"em {ano}; anos disponíveis: {', '.join(str(a) for a in anos)}"
                )
        # Escola existe em MG mas fora do universo do mart (pública/inativa).
        raise not_found(
            f"escola {co_entidade} não pertence ao universo de potencial "
            "(privadas ativas MG)"
        )

    mais_recente = rows[-1]  # ORDER BY nu_ano_censo ASC
    meta = build_meta(
        contract_version=settings.contract_version,
        ano_referencia=mais_recente["nu_ano_censo"],
        etapa="bas",
        universo=UNIVERSO_ESCOLAS_PRIVADAS_ATIVAS_MG,
        tabela=TABELA_POTENCIAL,
        avisos=_aviso_potencial(rows),
    )
    data = Potencial(
        co_entidade=mais_recente["co_entidade"],
        items=[_potencial_item(row) for row in rows],
    )
    return PotencialResponse(data=data, meta=meta)
