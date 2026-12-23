"""Implementação do repositório sobre BigQuery (views estáveis do contrato mvp-5)."""

from __future__ import annotations

import logging
import time
from typing import Any

from panorama_api.config import Settings
from panorama_api.core.errors import UpstreamUnavailable
from panorama_api.repositories import queries
from panorama_api.repositories.expected_schema import EXPECTED_COLUMNS
from panorama_api.repositories.queries import Params

logger = logging.getLogger(__name__)

#: Espera máxima da leitura da view de publicação (decisão D3). Vale só para
#: `get_meta_publicacao`: é o único ponto em que a API espera o BigQuery fora de
#: uma requisição de dados e prefere desistir a segurar o `/v1/meta`.
TIMEOUT_META_SEGUNDOS = 5.0

#: `INFORMATION_SCHEMA.COLUMNS` usa tipos do Standard SQL; normaliza para os do
#: contrato (`tables.get`): INT64→INTEGER, FLOAT64→FLOAT, BOOL→BOOLEAN.
_TYPE_ALIASES = {
    "INT64": "INTEGER",
    "FLOAT64": "FLOAT",
    "BOOL": "BOOLEAN",
}


def normalize_type(data_type: str) -> str:
    return _TYPE_ALIASES.get(data_type.upper(), data_type.upper())


def _log_query(endpoint: str, started: float, *, status: str) -> None:
    """Log estruturado da consulta: `bq_ms` é o que os alertas de p95 consomem."""
    logger.info(
        "bq_query",
        extra={
            "bq_ms": round((time.perf_counter() - started) * 1000, 1),
            "endpoint": endpoint,
            "status": status,
        },
    )


class BigQueryServingRepository:
    """Consultas parametrizadas de allowlist contra `${BQ_PROJECT}.${BQ_DATASET}`."""

    def __init__(self, settings: Settings, client: Any | None = None) -> None:
        self._settings = settings
        self._client = client

    # -- infraestrutura -------------------------------------------------
    def _bq(self) -> Any:
        if self._client is None:
            from google.cloud import bigquery  # import tardio: caro e desnecessário em teste

            self._client = bigquery.Client(
                project=self._settings.bq_project, location=self._settings.bq_location
            )
        return self._client

    def _fq(self, table: str) -> str:
        return f"`{self._settings.bq_project}.{self._settings.bq_dataset}.{table}`"

    def _run(
        self, sql: str, params: Params, *, endpoint: str, timeout_s: float | None = None
    ) -> list[dict[str, Any]]:
        from google.api_core import exceptions as gexc
        from google.cloud import bigquery

        started = time.perf_counter()
        job_config = bigquery.QueryJobConfig(
            maximum_bytes_billed=self._settings.max_bytes_billed,
            query_parameters=[
                bigquery.ScalarQueryParameter(name, type_, value)
                for name, type_, value in params
            ],
        )
        try:
            job = self._bq().query(
                sql, job_config=job_config, location=self._settings.bq_location
            )
            # `timeout_s` só é usado pelo snapshot de publicação (decisão D3):
            # a espera curta é do cliente, não um teto de bytes da consulta.
            result = job.result(timeout=timeout_s) if timeout_s is not None else job.result()
            rows = [dict(row.items()) for row in result]
        except (
            gexc.GoogleAPIError,
            TimeoutError,
            OSError,
        ) as exc:  # falha/timeout/teto de bytes: 503, sem SQL no corpo
            _log_query(endpoint, started, status="error")
            logger.warning("bigquery indisponível: %s", type(exc).__name__)
            raise UpstreamUnavailable("fonte de dados indisponível") from exc
        _log_query(endpoint, started, status="ok")
        return rows

    # -- leituras -------------------------------------------------------
    def search_schools(
        self,
        *,
        q: str | None,
        co_entidade: str | None,
        co_municipio: str | None,
        tp_dependencia: str | None,
        apenas_ativas: bool,
        limit: int,
        offset: int,
    ) -> list[dict[str, Any]]:
        sql, params = queries.search_schools(
            self._fq,
            q=q,
            co_entidade=co_entidade,
            co_municipio=co_municipio,
            tp_dependencia=tp_dependencia,
            apenas_ativas=apenas_ativas,
            limit=limit,
            offset=offset,
        )
        return self._run(sql, params, endpoint="schools")

    def get_school(self, co_entidade: str) -> dict[str, Any] | None:
        rows = self.search_schools(
            q=None,
            co_entidade=co_entidade,
            co_municipio=None,
            tp_dependencia=None,
            apenas_ativas=False,
            limit=1,
            offset=0,
        )
        return rows[0] if rows else None

    def get_school_detail(self, co_entidade: str) -> dict[str, Any] | None:
        """Detalhe da escola: as 31 colunas de `dim_escola`, `None` fora de MG."""
        sql, params = queries.school_detail(self._fq, co_entidade=co_entidade)
        rows = self._run(sql, params, endpoint="school_detail")
        return rows[0] if rows else None

    def list_escolas_recorte(
        self,
        *,
        ano: int,
        q: str | None,
        co_municipio: str | None,
        etapa: str | None,
        situacao: str | None,
        ordem: str,
        direcao: str,
        limit: int,
        offset: int,
    ) -> list[dict[str, Any]]:
        sql, params = queries.escolas_recorte(
            self._fq,
            ano=ano,
            q=q,
            co_municipio=co_municipio,
            etapa=etapa,
            situacao=situacao,
            ordem=ordem,
            direcao=direcao,
            limit=limit,
            offset=offset,
        )
        return self._run(sql, params, endpoint="escolas_recorte")

    def get_school_history(
        self, *, co_entidade: str, ano_inicio: int | None, ano_fim: int | None
    ) -> list[dict[str, Any]]:
        sql, params = queries.school_history(
            self._fq, co_entidade=co_entidade, ano_inicio=ano_inicio, ano_fim=ano_fim
        )
        return self._run(sql, params, endpoint="school_history")

    def get_school_indicators(
        self, *, co_entidade: str, ano: int | None
    ) -> list[dict[str, Any]]:
        sql, params = queries.school_indicators(self._fq, co_entidade=co_entidade, ano=ano)
        return self._run(sql, params, endpoint="school_indicators")

    def get_school_etapa_razao(
        self, *, co_entidade: str, ano: int
    ) -> list[dict[str, Any]]:
        """Razão alunos/docente aproximada por etapa (`fato_escola_etapa_ano`)."""
        sql, params = queries.school_etapa_razao(
            self._fq, co_entidade=co_entidade, ano=ano
        )
        return self._run(sql, params, endpoint="school_etapa_razao")

    def get_school_evolution(self, *, co_entidade: str) -> list[dict[str, Any]]:
        """Flags de mudança entre anos, projeção mínima (9 colunas, sem `JOIN`)."""
        sql, params = queries.school_evolution(self._fq, co_entidade=co_entidade)
        return self._run(sql, params, endpoint="school_evolution")

    def get_school_competidores(self, *, co_entidade: str) -> list[dict[str, Any]]:
        sql, params = queries.school_competidores(self._fq, co_entidade=co_entidade)
        return self._run(sql, params, endpoint="school_competidores")

    def get_school_enem(self, co_entidade: str) -> list[dict[str, Any]]:
        """Resultado do ENEM por escola (`mart_escola_resultado`, 18 colunas)."""
        sql, params = queries.school_enem(self._fq, co_entidade=co_entidade)
        return self._run(sql, params, endpoint="school_enem")

    def get_school_potencial(
        self, *, co_entidade: str, ano: int | None
    ) -> list[dict[str, Any]]:
        """Potencial do entorno (`mart_potencial_escola`, 16 colunas; ano opcional)."""
        sql, params = queries.school_potencial(
            self._fq, co_entidade=co_entidade, ano=ano
        )
        return self._run(sql, params, endpoint="school_potencial")

    def school_exists(self, co_entidade: str) -> bool:
        """Existência em MG com projeção mínima — não reusa `get_school`.

        `get_school()` projeta as 25 colunas de `dim_escola` (~152,4 MB); aqui só
        `co_entidade` é lida, o que mantém `/location` barato (D5).
        """
        sql, params = queries.school_exists_min(self._fq, co_entidade=co_entidade)
        return bool(self._run(sql, params, endpoint="school_exists"))

    def get_school_location(self, co_entidade: str) -> dict[str, Any] | None:
        sql, params = queries.school_location(self._fq, co_entidade=co_entidade)
        rows = self._run(sql, params, endpoint="school_location")
        return rows[0] if rows else None

    def get_municipio(self, co_municipio: str) -> dict[str, Any] | None:
        sql, params = queries.municipio(self._fq, co_municipio=co_municipio)
        rows = self._run(sql, params, endpoint="municipio")
        return rows[0] if rows else None

    def get_contexto_municipio(self, co_municipio: str) -> dict[str, Any] | None:
        sql, params = queries.contexto_municipio(
            self._fq, co_municipio=co_municipio
        )
        rows = self._run(sql, params, endpoint="contexto_municipio")
        return rows[0] if rows else None

    def get_razao_educacao(self, *, edicao: str | None) -> list[dict[str, Any]]:
        sql, params = queries.razao_educacao(self._fq, edicao=edicao)
        return self._run(sql, params, endpoint="razao_educacao")

    def get_market(
        self, *, co_municipio: str, ano: int, etapa: str | None
    ) -> list[dict[str, Any]]:
        sql, params = queries.market(
            self._fq, co_municipio=co_municipio, ano=ano, etapa=etapa
        )
        return self._run(sql, params, endpoint="market")

    def get_concentracao(
        self, *, co_municipio: str, ano: int, etapa: str | None
    ) -> list[dict[str, Any]]:
        sql, params = queries.concentracao(
            self._fq, co_municipio=co_municipio, ano=ano, etapa=etapa
        )
        return self._run(sql, params, endpoint="concentracao")

    def get_market_share(
        self,
        *,
        co_municipio: str,
        ano: int,
        etapa: str,
        entidade_tipo: str,
        limit: int,
        offset: int,
    ) -> list[dict[str, Any]]:
        sql, params = queries.market_share(
            self._fq,
            co_municipio=co_municipio,
            ano=ano,
            etapa=etapa,
            entidade_tipo=entidade_tipo,
            limit=limit,
            offset=offset,
        )
        return self._run(sql, params, endpoint="market_share")

    def get_indice_municipios(self, *, ano: int) -> list[dict[str, Any]]:
        sql, params = queries.indice_municipios(self._fq, ano=ano)
        return self._run(sql, params, endpoint="indice_municipios")

    def get_mantenedora(self, cnpj_raiz: str) -> dict[str, Any] | None:
        sql, params = queries.dim_mantenedora(self._fq, cnpj_raiz=cnpj_raiz)
        rows = self._run(sql, params, endpoint="mantenedora")
        return rows[0] if rows else None

    def get_mantenedora_share(
        self,
        *,
        cnpj_raiz: str,
        ano: int,
        etapa: str | None,
        co_municipio: str | None,
        limit: int,
        offset: int,
    ) -> list[dict[str, Any]]:
        sql, params = queries.mantenedora_share(
            self._fq,
            cnpj_raiz=cnpj_raiz,
            ano=ano,
            etapa=etapa,
            co_municipio=co_municipio,
            limit=limit,
            offset=offset,
        )
        return self._run(sql, params, endpoint="mantenedora_share")

    def get_rede_serie(
        self, *, cnpj_raiz: str, co_municipio: str | None = None
    ) -> list[dict[str, Any]]:
        sql, params = queries.rede_serie(
            self._fq, cnpj_raiz=cnpj_raiz, co_municipio=co_municipio
        )
        return self._run(sql, params, endpoint="rede_serie")

    def get_rede_unidades(
        self,
        *,
        cnpj_raiz: str,
        co_municipio: str | None = None,
        ano: int | None = None,
    ) -> list[dict[str, Any]]:
        sql, params = queries.rede_unidades(
            self._fq, cnpj_raiz=cnpj_raiz, co_municipio=co_municipio, ano=ano
        )
        return self._run(sql, params, endpoint="rede_unidades")

    def get_redes_indice(
        self, *, ano: int, co_municipio: str | None = None
    ) -> list[dict[str, Any]]:
        sql, params = queries.redes_indice(
            self._fq, ano=ano, co_municipio=co_municipio
        )
        return self._run(sql, params, endpoint="redes_indice")

    def get_meta_publicacao(self) -> dict[str, Any] | None:
        """View de publicação (1 linha). `NULL` de view vazia ⇒ `None`."""
        sql, params = queries.meta_publicacao(self._fq)
        rows = self._run(
            sql, params, endpoint="meta_publicacao", timeout_s=TIMEOUT_META_SEGUNDOS
        )
        return rows[0] if rows else None

    def get_table_columns(self) -> dict[str, dict[str, str]]:
        tables = ", ".join(f"'{name}'" for name in EXPECTED_COLUMNS)
        sql = queries.INFORMATION_SCHEMA_SQL.format(
            project=self._settings.bq_project,
            dataset=self._settings.bq_dataset,
            tables=tables,
        )
        columns: dict[str, dict[str, str]] = {}
        for row in self._run(sql, [], endpoint="table_columns"):
            columns.setdefault(row["table_name"], {})[row["column_name"]] = normalize_type(
                row["data_type"]
            )
        return columns
