"""Contrato do repositório de serving (implementado pelo BQ; substituído por fake nos testes)."""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable


@runtime_checkable
class ServingRepository(Protocol):
    """Leituras da v1. Devolve linhas cruas (`dict` coluna→valor, NULL = None)."""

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
    ) -> list[dict[str, Any]]: ...

    def get_school(self, co_entidade: str) -> dict[str, Any] | None: ...

    def get_school_detail(self, co_entidade: str) -> dict[str, Any] | None:
        """`dim_escola` da escola (31 colunas) ou `None` quando não há linha em MG."""
        ...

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
        """Recorte da busca web: `dim_escola` LEFT JOIN indicadores do ano."""
        ...

    def get_school_history(
        self, *, co_entidade: str, ano_inicio: int | None, ano_fim: int | None
    ) -> list[dict[str, Any]]: ...

    def get_school_indicators(
        self, *, co_entidade: str, ano: int | None
    ) -> list[dict[str, Any]]: ...

    def get_school_etapa_razao(
        self, *, co_entidade: str, ano: int
    ) -> list[dict[str, Any]]:
        """Razão alunos/docente aproximada por etapa (`fato_escola_etapa_ano`)."""
        ...

    def get_school_evolution(self, *, co_entidade: str) -> list[dict[str, Any]]:
        """Série de flags de mudança de atributo (`mart_escola`, projeção mínima)."""
        ...

    def get_school_competidores(self, *, co_entidade: str) -> list[dict[str, Any]]: ...

    def get_school_enem(self, co_entidade: str) -> list[dict[str, Any]]:
        """Linhas de `mart_escola_resultado` da escola (escola × ano, ano ASC)."""
        ...

    def get_school_potencial(
        self, *, co_entidade: str, ano: int | None
    ) -> list[dict[str, Any]]:
        """Linhas de `mart_potencial_escola` da escola (ano ASC; `ano` opcional)."""
        ...

    def school_exists(self, co_entidade: str) -> bool:
        """`True` quando a escola existe no recorte MG (projeção mínima, 1 coluna)."""
        ...

    def get_school_location(self, co_entidade: str) -> dict[str, Any] | None:
        """`dim_escola_geolocalizacao` da escola; `None` = sem geolocalização."""
        ...

    def get_municipio(self, co_municipio: str) -> dict[str, Any] | None: ...

    def get_contexto_municipio(self, co_municipio: str) -> dict[str, Any] | None:
        """Linha de `mart_contexto_municipio` (29 colunas); `None` quando ausente."""
        ...

    def get_razao_educacao(self, *, edicao: str | None) -> list[dict[str, Any]]:
        """Linhas de `dim_razao_educacao` (31 colunas), opcionalmente por edição."""
        ...

    def get_market(
        self, *, co_municipio: str, ano: int, etapa: str | None
    ) -> list[dict[str, Any]]: ...

    def get_concentracao(
        self, *, co_municipio: str, ano: int, etapa: str | None
    ) -> list[dict[str, Any]]: ...

    def get_market_share(
        self,
        *,
        co_municipio: str,
        ano: int,
        etapa: str,
        entidade_tipo: str,
        limit: int,
        offset: int,
    ) -> list[dict[str, Any]]: ...

    def get_indice_municipios(self, *, ano: int) -> list[dict[str, Any]]:
        """Índice de municípios (V4-4b): 1 linha por município de MG, etapa `bas`."""
        ...

    def get_mantenedora(self, cnpj_raiz: str) -> dict[str, Any] | None:
        """Linha de `dim_mantenedora` (6 colunas); `None` quando a raiz não existe."""
        ...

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
        """`mart_market_share` da mantenedora (`entidade_tipo='mantenedora'` fixo)."""
        ...

    def get_rede_serie(
        self, *, cnpj_raiz: str, co_municipio: str | None = None
    ) -> list[dict[str, Any]]:
        """Série anual da rede (`mart_escola_indicadores` ⟕ `mart_mercado`)."""
        ...

    def get_rede_unidades(
        self,
        *,
        cnpj_raiz: str,
        co_municipio: str | None = None,
        ano: int | None = None,
    ) -> list[dict[str, Any]]:
        """Unidades da rede no ano com oferta (`mart_escola` no LEFT JOIN)."""
        ...

    def get_redes_indice(
        self, *, ano: int, co_municipio: str | None = None
    ) -> list[dict[str, Any]]:
        """Índice de redes (`V7-D R3`): `mart_market_share` agregada por raiz."""
        ...

    def get_meta_publicacao(self) -> dict[str, Any] | None:
        """Linha única de `meta_publicacao` (run/geração/anos publicados)."""
        ...

    def get_table_columns(self) -> dict[str, dict[str, str]]:
        """{tabela: {coluna: tipo}} das views do contrato (validação de startup)."""
        ...
