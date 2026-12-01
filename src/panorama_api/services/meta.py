"""Leitor cacheado de `meta_publicacao` — versão publicada, geração e anos.

Fonte única de runtime do que está **publicado** (card `t_a47b53c7`, M2 + M4 +
A4). A API nunca lê `__publish_pointer`: a view `meta_publicacao` já entrega a
linha pronta (decisão D2), e é dela — não do ambiente nem da constante de
contrato — que saem `generation`, `active_run_id` e a lista de anos do seletor.

Regras (decisão D3):

* leitura **lazy** — o primeiro consumidor paga a consulta; o boot nunca espera
  o BigQuery (o risco de indisponibilidade no startup é não subir);
* cache in-process com TTL (`API_META_REFRESH_SECONDS`, default 300 s) contado
  **da última tentativa**, inclusive quando ela falhou: um BQ fora do ar não é
  martelado por requisição;
* refresh *single-flight* — um lock serializa as tentativas, então N threads
  concorrentes com o snapshot vencido geram **uma** consulta;
* falha do BigQuery nunca propaga: com snapshot na memória ele continua sendo
  servido (a idade é publicada em `snapshot_idade_segundos`); sem snapshot o
  consumidor recebe `None` e decide (`503 FONTE_INDISPONIVEL` em `/v1/meta`,
  `null` em `/health`).
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Final, Literal, Mapping

from panorama_api.config import Settings
from panorama_api.repositories.serving import ServingRepository

logger = logging.getLogger(__name__)

#: Aviso publicado em `meta.avisos` quando a lista de anos veio do ambiente
#: (`APP_ANOS_DISPONIVEIS`) e não do snapshot publicado (decisão D5).
AVISO_FALLBACK_ENV: Final = "ANOS_DE_FALLBACK_ENV"

OrigemAnos = Literal["snapshot", "env"]


@dataclass(frozen=True, slots=True)
class MetaPublicacao:
    """As 5 colunas de `meta_publicacao`, já tipadas."""

    active_run_id: str | None
    generation: int | None
    published_at: datetime | None
    anos_disponiveis: tuple[int, ...]
    ano_mais_recente: int | None


@dataclass(frozen=True, slots=True)
class Snapshot:
    """Snapshot em cache + instante (monotônico) em que foi lido."""

    meta: MetaPublicacao
    lido_em: float


@dataclass(frozen=True, slots=True)
class AnosResolvidos:
    """Lista de anos do seletor e de onde ela veio.

    `origem == "env"` significa fallback: o consumidor deve publicar
    :data:`AVISO_FALLBACK_ENV` em `meta.avisos` em vez de fingir que a lista é
    a publicada.
    """

    anos: tuple[int, ...]
    origem: OrigemAnos

    @property
    def avisos(self) -> list[str]:
        return [] if self.origem == "snapshot" else [AVISO_FALLBACK_ENV]


def _int(valor: Any) -> int | None:
    if valor is None:
        return None
    try:
        return int(valor)
    except (TypeError, ValueError):  # pragma: no cover - view fora do contrato
        return None


def _anos(valor: Any) -> tuple[int, ...]:
    """`anos_disponiveis` é `ARRAY<INT64>`; ordem publicada é preservada."""
    if valor is None:
        return ()
    if isinstance(valor, (str, bytes)):  # pragma: no cover - tipo fora do contrato
        return ()
    anos: list[int] = []
    for item in valor:
        ano = _int(item)
        if ano is not None:
            anos.append(ano)
    return tuple(anos)


def from_row(row: Mapping[str, Any]) -> MetaPublicacao:
    """Converte a linha crua do repositório (NULL = `None`)."""
    published_at = row.get("published_at")
    return MetaPublicacao(
        active_run_id=row.get("active_run_id"),
        generation=_int(row.get("generation")),
        published_at=published_at if isinstance(published_at, datetime) else None,
        anos_disponiveis=_anos(row.get("anos_disponiveis")),
        ano_mais_recente=_int(row.get("ano_mais_recente")),
    )


class MetaRuntime:
    """Cache TTL single-flight do snapshot de publicação.

    Não conhece FastAPI: é montado no `create_app` e guardado em
    `app.state.meta`. O relógio é injetável para o teste de expiração.
    """

    def __init__(
        self,
        repository: ServingRepository,
        settings: Settings,
        *,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._repository = repository
        self._settings = settings
        self._clock = clock
        self._ttl = float(settings.api_meta_refresh_seconds)
        self._lock = threading.Lock()
        self._snapshot: Snapshot | None = None
        #: Instante da última tentativa de refresh (sucesso ou falha).
        self._expira_em = float("-inf")

    # -- leitura --------------------------------------------------------
    def snapshot(self) -> Snapshot | None:
        """Snapshot vigente, renovando se o TTL venceu. Nunca levanta."""
        atual = self._snapshot
        if atual is not None and self._clock() < self._expira_em:
            return atual
        with self._lock:
            agora = self._clock()
            if agora < self._expira_em:
                # Outra thread acabou de tentar: nada a fazer (single-flight).
                return self._snapshot
            self._expira_em = agora + self._ttl
            try:
                row = self._repository.get_meta_publicacao()
            except Exception as exc:  # noqa: BLE001 - BQ fora nunca derruba a API
                logger.warning("meta_publicacao indisponível: %s", type(exc).__name__)
                return self._snapshot
            if row is None:
                # View vazia: nada publicado. Snapshot antigo, se houver, fica.
                return self._snapshot
            self._snapshot = Snapshot(meta=from_row(row), lido_em=agora)
            return self._snapshot

    def peek(self) -> Snapshot | None:
        """Snapshot em cache **sem** consultar o BigQuery (usado por `/health`)."""
        return self._snapshot

    def idade_segundos(self, snapshot: Snapshot) -> int:
        """Idade do snapshot em segundos inteiros (nunca negativa)."""
        return max(0, int(self._clock() - snapshot.lido_em))

    # -- anos do seletor -------------------------------------------------
    def anos(self) -> AnosResolvidos:
        """Anos publicados; cai para `APP_ANOS_DISPONIVEIS` (com aviso)."""
        snapshot = self.snapshot()
        if snapshot is not None and snapshot.meta.anos_disponiveis:
            return AnosResolvidos(anos=snapshot.meta.anos_disponiveis, origem="snapshot")
        return AnosResolvidos(anos=self._settings.anos_disponiveis, origem="env")


def anos_do_env(settings: Settings) -> AnosResolvidos:
    """Lista de anos sem snapshot disponível (consumidores sem `MetaRuntime`)."""
    return AnosResolvidos(anos=settings.anos_disponiveis, origem="env")


def resolver_anos(
    settings: Settings, anos: AnosResolvidos | Sequence[int] | None
) -> AnosResolvidos:
    """Normaliza o argumento dos serviços (`None` ⇒ ambiente)."""
    if anos is None:
        return anos_do_env(settings)
    if isinstance(anos, AnosResolvidos):
        return anos
    return AnosResolvidos(anos=tuple(anos), origem="env")


__all__ = [
    "AVISO_FALLBACK_ENV",
    "AnosResolvidos",
    "MetaPublicacao",
    "MetaRuntime",
    "Snapshot",
    "anos_do_env",
    "from_row",
    "resolver_anos",
]
