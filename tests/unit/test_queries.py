"""Allowlist e parametrização das consultas (sem SQL do cliente)."""

from __future__ import annotations

import re

import pytest

from panorama_api.repositories import queries
from panorama_api.repositories.expected_schema import EXPECTED_COLUMNS


def _fq(table: str) -> str:
    return f"`panorama-escola-staging.panorama_serving.{table}`"


def test_busca_parametriza_o_termo_e_trata_curinga_como_texto():
    sql, params = queries.search_schools(
        _fq,
        q="50%_a\\b",
        co_entidade=None,
        co_municipio=None,
        tp_dependencia=None,
        apenas_ativas=False,
        limit=20,
        offset=0,
    )

    valor = next(value for name, _, value in params if name == "q")
    # STRPOS: substring literal — `%` e `_` não são wildcard; o termo é
    # normalizado (upper) pela regra do macro dbt `no_escola_busca`.
    assert valor == "50%_A\\B"
    assert "STRPOS(no_escola_busca, @q) > 0" in sql
    assert "LIKE" not in sql
    assert "50%" not in sql


def test_busca_normaliza_termo_com_acento_antes_do_parametro():
    sql, params = queries.search_schools(
        _fq,
        q="  João  ",
        co_entidade=None,
        co_municipio=None,
        tp_dependencia=None,
        apenas_ativas=False,
        limit=20,
        offset=0,
    )

    assert params == [("q", "STRING", "JOAO")]
    # Nada de LOWER/NORMALIZE no SQL: a coluna já vem normalizada do serving.
    assert "LOWER(" not in sql
    assert "NORMALIZE" not in sql
    assert "STRPOS(no_escola_busca, @q) > 0" in sql


def test_busca_nao_usa_no_entidade_na_clausula():
    sql, _ = queries.search_schools(
        _fq,
        q="joao",
        co_entidade=None,
        co_municipio=None,
        tp_dependencia=None,
        apenas_ativas=False,
        limit=20,
        offset=0,
    )

    where = sql.split("WHERE", 1)[1].split("ORDER BY", 1)[0]
    assert "no_entidade" not in where
    # `no_entidade` continua na projeção (campo de resposta) e na ordenação.
    assert "no_entidade" in sql.split("FROM", 1)[0]
    assert "ORDER BY (no_entidade IS NULL), no_entidade, co_entidade" in sql


def test_busca_nao_projeta_a_coluna_de_filtro():
    sql, _ = queries.search_schools(
        _fq,
        q="joao",
        co_entidade=None,
        co_municipio=None,
        tp_dependencia=None,
        apenas_ativas=False,
        limit=20,
        offset=0,
    )

    select = sql.split("SELECT", 1)[1].split("FROM", 1)[0]
    assert "no_escola_busca" not in select
    assert "no_escola_busca" in sql.split("WHERE", 1)[1]


def test_busca_nao_interpola_valor_do_cliente():
    tentativa = "x' OR 1=1 --"
    sql, _ = queries.search_schools(
        _fq,
        q=tentativa,
        co_entidade=None,
        co_municipio=None,
        tp_dependencia=None,
        apenas_ativas=False,
        limit=20,
        offset=0,
    )

    assert tentativa not in sql
    assert "OR 1=1" not in sql


def test_busca_tem_filtro_mg_e_ordenacao_fixa():
    sql, _ = queries.search_schools(
        _fq,
        q="modelo",
        co_entidade=None,
        co_municipio=None,
        tp_dependencia=None,
        apenas_ativas=False,
        limit=20,
        offset=0,
    )

    assert "sg_uf = 'MG'" in sql
    assert "ORDER BY (no_entidade IS NULL), no_entidade, co_entidade" in sql
    assert "LIMIT 21 OFFSET 0" in sql  # L+1 para has_more


def test_busca_nao_expoe_cnpj_completo_nem_geom():
    sql, _ = queries.search_schools(
        _fq,
        q="modelo",
        co_entidade=None,
        co_municipio=None,
        tp_dependencia=None,
        apenas_ativas=False,
        limit=20,
        offset=0,
    )

    assert "nu_cnpj_escola_privada" not in sql
    assert "cnpj_completo_mantenedora" not in sql
    assert "geom" not in sql


def test_historico_por_escola_ordenado_asc():
    sql, params = queries.school_history(
        _fq, co_entidade="31000001", ano_inicio=2020, ano_fim=2025
    )

    assert "FROM `panorama-escola-staging.panorama_serving.mart_escola`" in sql
    assert "WHERE co_entidade = @co_entidade AND is_mg = TRUE" in sql
    assert "nu_ano_censo >= @ano_inicio" in sql
    assert "nu_ano_censo <= @ano_fim" in sql
    assert "ORDER BY nu_ano_censo ASC" in sql
    assert "is_mg" not in sql.split("SELECT", 1)[1].split("FROM", 1)[0]
    assert [(name, type_) for name, type_, _ in params] == [
        ("co_entidade", "STRING"),
        ("ano_inicio", "INT64"),
        ("ano_fim", "INT64"),
    ]


def test_share_join_com_mantenedora_e_ordenacao_declarada():
    sql, params = queries.market_share(
        _fq,
        co_municipio="3106200",
        ano=2025,
        etapa="bas",
        entidade_tipo="mantenedora",
        limit=50,
        offset=0,
    )

    assert "LEFT JOIN `panorama-escola-staging.panorama_serving.dim_mantenedora` AS m" in sql
    assert "m.cnpj_raiz_mantenedora = s.id_entidade" in sql
    assert "m.no_grupo" in sql.split("FROM", 1)[0]
    assert "m.razao_social" in sql.split("FROM", 1)[0]
    assert "ORDER BY (s.mat_entidade IS NULL), s.mat_entidade DESC, s.id_entidade ASC" in sql
    assert "LIMIT 51 OFFSET 0" in sql
    assert [name for name, _, _ in params] == [
        "co_municipio",
        "ano",
        "etapa",
        "entidade_tipo",
    ]


def test_lookup_de_mantenedora_parametriza_a_raiz_com_zero_a_esquerda():
    sql, params = queries.dim_mantenedora(_fq, cnpj_raiz="00012345")

    assert "WHERE cnpj_raiz_mantenedora = @cnpj_raiz" in sql
    assert "LIMIT 1" in sql
    assert params == [("cnpj_raiz", "STRING", "00012345")]
    # Nenhum valor do cliente no texto do SQL (a raiz continua string).
    assert "00012345" not in sql
    # Projeção derivada do schema esperado: as 6 colunas publicadas.
    select = sql.split("FROM", 1)[0]
    for coluna in EXPECTED_COLUMNS["dim_mantenedora"]:
        assert coluna in select, coluna
    assert "razao_social" in select


def test_share_de_mantenedora_tem_entidade_tipo_literal_e_ordenacao_declarada():
    sql, params = queries.mantenedora_share(
        _fq,
        cnpj_raiz="00012345",
        ano=2025,
        etapa="bas",
        co_municipio=None,
        limit=50,
        offset=0,
    )

    # D3: o tipo de entidade é literal de código, não parâmetro.
    assert "s.entidade_tipo = 'mantenedora'" in sql
    assert "entidade_tipo" not in [name for name, _, _ in params]
    assert "LEFT JOIN `panorama-escola-staging.panorama_serving.dim_mantenedora` AS m" in sql
    assert "m.cnpj_raiz_mantenedora = s.id_entidade" in sql
    assert "m.razao_social" in sql.split("FROM", 1)[0]
    assert (
        "ORDER BY s.nu_ano_censo DESC, s.etapa ASC, (s.co_municipio IS NULL), "
        "s.co_municipio ASC, s.id_entidade ASC" in sql
    )
    assert "LIMIT 51 OFFSET 0" in sql
    assert [name for name, _, _ in params] == ["cnpj_raiz", "ano", "etapa"]


def test_share_de_mantenedora_exige_segundo_filtro():
    with pytest.raises(ValueError):
        queries.mantenedora_share(
            _fq,
            cnpj_raiz="00012345",
            ano=2025,
            etapa=None,
            co_municipio=None,
            limit=50,
            offset=0,
        )


@pytest.mark.parametrize(
    "builder",
    [
        lambda: queries.dim_mantenedora(_fq, cnpj_raiz="00012345"),
        lambda: queries.mantenedora_share(
            _fq,
            cnpj_raiz="00012345",
            ano=2025,
            etapa="bas",
            co_municipio=None,
            limit=50,
            offset=0,
        ),
    ],
)
def test_consultas_de_mantenedora_nao_agregam(builder):
    """D1/D6: dimensão não agrega e o share vem pronto da mart."""
    sql, _ = builder()

    for termo in ("COUNT(", "SUM(", "GROUP BY"):
        assert termo not in sql.upper()


@pytest.mark.parametrize(
    "builder",
    [
        lambda: queries.search_schools(
            _fq,
            q=None,
            co_entidade="31000001",
            co_municipio=None,
            tp_dependencia=None,
            apenas_ativas=False,
            limit=20,
            offset=0,
        ),
        lambda: queries.school_history(
            _fq, co_entidade="31000001", ano_inicio=None, ano_fim=None
        ),
        lambda: queries.school_indicators(_fq, co_entidade="31000001", ano=None),
        lambda: queries.school_etapa_razao(_fq, co_entidade="31000001", ano=2025),
        lambda: queries.school_competidores(_fq, co_entidade="31000001"),
        lambda: queries.school_enem(_fq, co_entidade="31000001"),
        lambda: queries.school_exists_min(_fq, co_entidade="31000001"),
        lambda: queries.school_location(_fq, co_entidade="31000001"),
        lambda: queries.municipio(_fq, co_municipio="3106200"),
        lambda: queries.market(_fq, co_municipio="3106200", ano=2025, etapa=None),
        lambda: queries.concentracao(_fq, co_municipio="3106200", ano=2025, etapa=None),
        lambda: queries.market_share(
            _fq,
            co_municipio="3106200",
            ano=2025,
            etapa="bas",
            entidade_tipo="escola",
            limit=50,
            offset=0,
        ),
    ],
)
def test_nenhuma_consulta_usa_count_total(builder):
    sql, _ = builder()

    # `has_more` vem de LIMIT L+1; COUNT(*) seria um scan extra no BigQuery.
    assert "COUNT(" not in sql.upper()


def test_colunas_selecionadas_existem_no_schema_esperado():
    selecionadas = {
        "dim_escola": queries.DIM_ESCOLA_SELECT,
        "fato_escola_etapa_ano": queries.FATO_ESCOLA_ETAPA_RAZAO_SELECT,
        "mart_escola": queries.MART_ESCOLA_SELECT,
        "mart_escola_indicadores": queries.MART_ESCOLA_INDICADORES_SELECT,
        "mart_competidores": queries.MART_COMPETIDORES_SELECT,
        "mart_escola_resultado": queries.MART_ESCOLA_RESULTADO_SELECT,
        "mart_mercado": queries.MART_MERCADO_SELECT,
        "mart_concentracao": queries.MART_CONCENTRACAO_SELECT,
        "dim_escola_geolocalizacao": queries.DIM_ESCOLA_GEO_SELECT,
    }
    for table, select in selecionadas.items():
        for coluna in select.split(", "):
            assert coluna in EXPECTED_COLUMNS[table], f"{table}.{coluna} não validada"


def test_information_schema_cobre_todas_as_tabelas_usadas():
    sql = queries.INFORMATION_SCHEMA_SQL.format(
        project="panorama-escola-staging",
        dataset="panorama_serving",
        tables=", ".join(f"'{name}'" for name in EXPECTED_COLUMNS),
    )

    assert "INFORMATION_SCHEMA.COLUMNS" in sql
    for table in EXPECTED_COLUMNS:
        assert f"'{table}'" in sql


def test_meta_publicacao_seleciona_as_cinco_colunas_sem_filtro():
    """View de publicação: 1 linha, sem `WHERE` e sem agregação (decisão D7)."""
    sql, params = queries.meta_publicacao(_fq)

    assert params == []
    assert "WHERE" not in sql
    assert "GROUP BY" not in sql and "SUM(" not in sql
    assert sql == (
        "SELECT active_run_id, generation, published_at, anos_disponiveis, "
        "ano_mais_recente\n"
        "FROM `panorama-escola-staging.panorama_serving.meta_publicacao`"
    )


def test_detalhe_da_escola_projeta_as_31_colunas_no_recorte_mg():
    """`GET /v1/schools/{co_entidade}`: 31 colunas e filtro `sg_uf = 'MG'` (D6/D7)."""
    sql, params = queries.school_detail(_fq, co_entidade="31000001")

    selecionadas = sql.split("FROM", 1)[0].removeprefix("SELECT").strip().split(", ")
    assert len(selecionadas) == 31
    assert set(selecionadas) == set(EXPECTED_COLUMNS["dim_escola"]) - {"no_escola_busca"}
    assert "no_escola_busca" not in selecionadas
    assert "FROM `panorama-escola-staging.panorama_serving.dim_escola`" in sql
    assert "WHERE co_entidade = @co_entidade AND sg_uf = 'MG'" in sql
    assert "LIMIT 1" in sql
    assert "GROUP BY" not in sql.upper() and "COUNT(" not in sql.upper()
    assert params == [("co_entidade", "STRING", "31000001")]


def test_lista_nao_projeta_as_seis_colunas_do_detalhe():
    """A projeção de `/v1/schools` segue com 25 colunas (contrato e custo)."""
    colunas = queries.DIM_ESCOLA_SELECT.split(", ")

    assert len(colunas) == 25
    assert queries.DIM_ESCOLA_DETAIL_ONLY.isdisjoint(colunas)
    assert "no_escola_busca" not in colunas  # coluna de filtro, não de resposta
    assert set(colunas) | queries.DIM_ESCOLA_DETAIL_ONLY == (
        set(EXPECTED_COLUMNS["dim_escola"]) - {"no_escola_busca"}
    )


def test_existencia_de_escola_projeta_apenas_co_entidade():
    """D5: a consulta de existência projeta 1 coluna, nunca a tabela inteira.

    A fonte é `mart_escola` (decisão autorizada no card `t_b721d810` após a
    medição: `dim_escola` custa 25,0 MB no filtro e estoura o orçamento de
    16 MiB do endpoint), mantendo a projeção mínima.
    """
    sql, params = queries.school_exists_min(_fq, co_entidade="31000001")

    assert sql.split("FROM", 1)[0].strip() == "SELECT co_entidade"
    assert "," not in sql.split("FROM", 1)[0]
    assert "FROM `panorama-escola-staging.panorama_serving.mart_escola`" in sql
    assert "WHERE co_entidade = @co_entidade AND is_mg = TRUE" in sql
    assert "LIMIT 1" in sql
    assert params == [("co_entidade", "STRING", "31000001")]


def test_geolocalizacao_seleciona_11_colunas_e_nenhum_coalesce():
    """D2/D3: 11 campos expostos; `address_hash`/`is_current` ficam de fora."""
    sql, params = queries.school_location(_fq, co_entidade="31000001")
    colunas = sql.split("FROM", 1)[0].removeprefix("SELECT ").split(", ")

    assert len(colunas) == 11
    assert "geom" in colunas
    assert "latitude" in colunas and "longitude" in colunas
    assert "address_hash" not in sql
    assert "is_current" not in sql
    assert "COALESCE" not in sql.upper()
    assert "JOIN" not in sql.upper()
    assert params == [("co_entidade", "STRING", "31000001")]


def test_contexto_municipio_pega_a_linha_mais_recente_sem_agregar():
    """`t_d070bbf0`: grão município × ano — `ORDER BY DESC LIMIT 1`, sem SUM."""
    sql, params = queries.contexto_municipio(_fq, co_municipio="3106200")

    assert params == [("co_municipio", "STRING", "3106200")]
    assert "FROM `panorama-escola-staging.panorama_serving.mart_contexto_municipio`" in sql
    assert "WHERE co_municipio = @co_municipio" in sql
    assert "ORDER BY nu_ano_referencia DESC" in sql
    assert "LIMIT 1" in sql
    assert "3106200" not in sql  # valor do cliente só como parâmetro
    for termo in ("SUM(", "GROUP BY", "COALESCE"):
        assert termo not in sql.upper()

    projetadas = (
        sql.split("FROM", 1)[0].strip().removeprefix("SELECT ").split(", ")
    )
    assert projetadas == list(EXPECTED_COLUMNS["mart_contexto_municipio"])


def test_razao_educacao_projeta_as_31_colunas_sem_agregacao():
    """`t_38ccca44`: projeção 1:1 de `dim_razao_educacao`, sem cálculo no SQL."""
    sql, params = queries.razao_educacao(_fq, edicao=None)

    assert params == []  # sem filtro, nenhum parâmetro
    assert "FROM `panorama-escola-staging.panorama_serving.dim_razao_educacao`" in sql
    assert "WHERE" not in sql.upper()
    assert "ORDER BY edicao DESC, classe_ordem ASC" in sql
    # Trava de lista plana (+1 para o serviço detectar estouro), não paginação.
    assert f"LIMIT {queries.RAZAO_EDUCACAO_ROW_CAP + 1}" in sql
    assert "OFFSET" not in sql.upper()
    for termo in ("SUM(", "GROUP BY", "COALESCE", "AVG(", "ROUND(", "CAST("):
        assert termo not in sql.upper()

    projetadas = (
        sql.split("FROM", 1)[0].strip().removeprefix("SELECT ").split(", ")
    )
    assert projetadas == list(EXPECTED_COLUMNS["dim_razao_educacao"])
    assert len(projetadas) == 31


def test_razao_educacao_parametriza_a_edicao_quando_filtra():
    """A edição entra como `@edicao` (STRING); nada do cliente vira SQL."""
    sql, params = queries.razao_educacao(_fq, edicao="2024-2025")

    assert params == [("edicao", "STRING", "2024-2025")]
    assert "WHERE edicao = @edicao" in sql
    assert "2024-2025" not in sql


# -- índice de redes (`V7-D R3`, consulta `09`) -------------------------------


def test_redes_indice_estadual_parametriza_so_ano_e_ordena_nulls_last():
    sql, params = queries.redes_indice(_fq, ano=2025)

    assert params == [("ano", "INT64", 2025)]
    assert "2025" not in sql
    assert "@mun" not in sql
    assert (
        "FROM `panorama-escola-staging.panorama_serving.mart_market_share`" in sql
    )
    assert "entidade_tipo = 'mantenedora'" in sql
    assert "etapa = 'bas'" in sql
    assert "nu_ano_censo = @ano" in sql
    assert "SUM(n_unidades) AS n_unid" in sql
    assert "COUNT(DISTINCT co_municipio) AS n_mun" in sql
    assert "SUM(mat_entidade) AS mat_rede" in sql
    assert "MAX(m.razao_social) AS razao_social" in sql
    assert (
        "LEFT JOIN `panorama-escola-staging.panorama_serving.dim_mantenedora` AS m"
        in sql
    )
    assert "m.cnpj_raiz_mantenedora = id_entidade" in sql
    assert "GROUP BY id_entidade" in sql
    assert "HAVING SUM(n_unidades) > 1" in sql
    assert "ORDER BY (mat_rede IS NULL), mat_rede DESC, id_entidade ASC" in sql
    assert "ORDER BY mat_rede DESC" not in sql


def test_redes_indice_municipal_parametriza_mun_e_filtra_antes_do_group_by():
    sql, params = queries.redes_indice(_fq, ano=2025, co_municipio="3106200")

    assert params == [("ano", "INT64", 2025), ("mun", "STRING", "3106200")]
    assert "2025" not in sql
    assert "3106200" not in sql
    assert "co_municipio = @mun" in sql
    assert sql.index("co_municipio = @mun") < sql.index("GROUP BY id_entidade")
    assert "HAVING SUM(n_unidades) > 1" in sql
    assert "ORDER BY (mat_rede IS NULL), mat_rede DESC, id_entidade ASC" in sql
    assert "MAX(m.razao_social) AS razao_social" in sql
    assert "LEFT JOIN `panorama-escola-staging.panorama_serving.dim_mantenedora` AS m" in sql


@pytest.mark.parametrize("co_municipio", [None, "3106200"])
def test_sql_do_indice_de_redes_so_usa_parametros_ano_mun(co_municipio):
    sql, params = queries.redes_indice(
        _fq, ano=2025, co_municipio=co_municipio
    )

    referenciados = set(re.findall(r"@([a-z_]+)", sql))
    assert referenciados <= {"ano", "mun"}
    nomes = {nome for nome, _, _ in params}
    assert nomes == referenciados
    for nome, tipo, valor in params:
        assert (nome, tipo) in {("ano", "INT64"), ("mun", "STRING")}
        assert str(valor) not in sql


def test_colunas_do_indice_de_redes_existem_no_schema_esperado():
    """Nenhuma coluna nova: `mart_market_share` do `mvp-5` já tem as 5 usadas."""
    usadas = ("id_entidade", "n_unidades", "co_municipio", "mat_entidade", "entidade_tipo")
    for coluna in usadas:
        assert coluna in EXPECTED_COLUMNS["mart_market_share"], coluna
    for coluna in ("nu_ano_censo", "etapa"):
        assert coluna in EXPECTED_COLUMNS["mart_market_share"], coluna


# -- rede (`V7-D R1`): série e unidades --------------------------------------


def test_rede_serie_municipal_parametriza_id_e_mun_e_filtra_generico():
    sql, params = queries.rede_serie(
        _fq, cnpj_raiz="03773834", co_municipio="3106200"
    )

    assert params == [
        ("id", "STRING", "03773834"),
        ("mun", "STRING", "3106200"),
    ]
    assert "03773834" not in sql
    assert "3106200" not in sql
    assert "cnpj_raiz_mantenedora = @id" in sql
    assert "co_municipio = @mun" in sql
    assert "AND NOT is_cnpj_generic" in sql
    assert "etapa = 'bas'" in sql
    assert "SUM(qt_mat_bas) AS mat_rede" in sql
    assert "COUNTIF(qt_mat_bas IS NOT NULL) AS n_unid_com_mat" in sql
    assert "COUNT(*) AS n_unid" in sql
    assert "COUNTIF(is_qt_mat_bas_missing) AS n_unid_missing" in sql
    assert "ORDER BY r.nu_ano_censo" in sql
    assert "mart_escola_indicadores`" in sql
    assert "mart_mercado`" in sql
    assert (
        "SELECT r.*, m.qt_mat_privada, m.n_escolas_privadas, g.razao_social" in sql
    )
    assert (
        "LEFT JOIN `panorama-escola-staging.panorama_serving.dim_mantenedora` AS g"
        in sql
    )
    assert "g.cnpj_raiz_mantenedora = @id" in sql


def test_rede_serie_estadual_parametriza_so_id_e_calcula_municipio_maior():
    sql, params = queries.rede_serie(_fq, cnpj_raiz="03773834")

    assert params == [("id", "STRING", "03773834")]
    assert "03773834" not in sql
    assert "@mun" not in sql
    assert "AND NOT is_cnpj_generic" in sql
    assert "etapa = 'bas'" in sql
    # O numerador do share estadual só conta município com denominador.
    assert (
        "SUM(IF(d.qt_mat_privada IS NOT NULL, rm.mat, NULL)) AS mat_rede_coberta"
        in sql
    )
    assert "COUNTIF(d.qt_mat_privada IS NULL AND d.n_escolas_privadas > 0)" in sql
    assert "COUNT(rm.co_municipio) AS n_mun" in sql
    assert "HAVING COUNT(rm.co_municipio) > 0" in sql
    # `municipio_maior` é o maior `mat_rede` do ano (NULLS LAST, desempate IBGE).
    assert "ROW_NUMBER() OVER (" in sql
    assert "PARTITION BY nu_ano_censo" in sql
    assert "ORDER BY (mat IS NULL), mat DESC, co_municipio ASC" in sql
    assert "municipio_maior_co_municipio" in sql
    assert "municipio_maior_no_municipio" in sql
    assert "municipio_maior_mat_rede" in sql
    assert "MAX(g.razao_social) AS razao_social" in sql
    assert (
        "LEFT JOIN `panorama-escola-staging.panorama_serving.dim_mantenedora` AS g"
        in sql
    )
    assert "g.cnpj_raiz_mantenedora = @id" in sql
    assert "SELECT nu_ano_censo, co_municipio, no_municipio, qt_mat_bas," in sql


def test_rede_unidades_municipal_parametriza_id_mun_ano_e_filtra_generico():
    sql, params = queries.rede_unidades(
        _fq, cnpj_raiz="03773834", co_municipio="3106200", ano=2025
    )

    assert params == [
        ("id", "STRING", "03773834"),
        ("mun", "STRING", "3106200"),
        ("ano", "INT64", 2025),
    ]
    assert "03773834" not in sql
    assert "3106200" not in sql
    assert "2025" not in sql
    assert (
        "FROM `panorama-escola-staging.panorama_serving.mart_escola_indicadores` AS i"
        in sql
    )
    assert (
        "LEFT JOIN `panorama-escola-staging.panorama_serving.mart_escola` AS e" in sql
    )
    assert "e.co_municipio = @mun" in sql
    assert "e.nu_ano_censo = @ano" in sql
    assert "i.cnpj_raiz_mantenedora = @id" in sql
    assert "i.co_municipio = @mun" in sql
    assert "i.nu_ano_censo = @ano" in sql
    assert "AND NOT i.is_cnpj_generic" in sql
    assert (
        "ORDER BY (i.qt_mat_bas IS NULL), i.qt_mat_bas DESC, i.co_entidade ASC"
        in sql
    )
    for coluna in (
        "of_creche",
        "of_pre",
        "of_fund_ai",
        "of_fund_af",
        "of_med",
        "of_prof",
        "of_esp",
        "is_oferta_desconhecida",
    ):
        assert f"e.{coluna}" in sql
    assert "COALESCE" not in sql.upper()


def test_rede_unidades_estadual_nao_filtra_municipio_e_traz_is_mg():
    sql, params = queries.rede_unidades(_fq, cnpj_raiz="03773834", ano=2025)

    assert params == [("id", "STRING", "03773834"), ("ano", "INT64", 2025)]
    assert "e.is_mg" in sql
    assert "@mun" not in sql
    assert "AND NOT i.is_cnpj_generic" in sql
    assert "i.co_municipio, i.no_municipio" in sql.split("FROM", 1)[0]
    assert (
        "ORDER BY (i.qt_mat_bas IS NULL), i.qt_mat_bas DESC, i.co_entidade ASC"
        in sql
    )


def test_rede_unidades_exige_ano():
    with pytest.raises(ValueError):
        queries.rede_unidades(_fq, cnpj_raiz="03773834")


@pytest.mark.parametrize(
    "builder",
    [
        lambda: queries.rede_serie(
            _fq, cnpj_raiz="03773834", co_municipio="3106200"
        ),
        lambda: queries.rede_serie(_fq, cnpj_raiz="03773834"),
        lambda: queries.rede_unidades(
            _fq, cnpj_raiz="03773834", co_municipio="3106200", ano=2025
        ),
        lambda: queries.rede_unidades(_fq, cnpj_raiz="03773834", ano=2025),
    ],
)
def test_sql_da_rede_so_usa_parametros_id_mun_ano(builder):
    sql, params = builder()

    referenciados = set(re.findall(r"@([a-z_]+)", sql))
    assert referenciados <= {"id", "mun", "ano"}
    nomes = {nome for nome, _, _ in params}
    assert nomes == referenciados
    for nome, tipo, valor in params:
        assert (nome, tipo) in {
            ("id", "STRING"),
            ("mun", "STRING"),
            ("ano", "INT64"),
        }
        assert str(valor) not in sql


def test_colunas_da_rede_existem_no_schema_esperado_sem_mudar_expected_schema():
    """C5 do plano: nenhuma coluna nova — `expected_schema.py` fica inalterado."""
    usadas = {
        "mart_escola_indicadores": (
            "nu_ano_censo",
            "co_municipio",
            "no_municipio",
            "qt_mat_bas",
            "is_qt_mat_bas_missing",
            "cnpj_raiz_mantenedora",
            "is_cnpj_generic",
            "co_entidade",
            "no_entidade",
            "crescimento_yoy_pct",
            "share_privado_pct",
            "is_abaixo_porte",
            "rank_mat_municipio",
        ),
        "mart_mercado": (
            "nu_ano_censo",
            "co_municipio",
            "etapa",
            "qt_mat_privada",
            "n_escolas_privadas",
        ),
        "mart_escola": (
            "co_entidade",
            "nu_ano_censo",
            "co_municipio",
            "is_mg",
            "of_creche",
            "of_pre",
            "of_fund_ai",
            "of_fund_af",
            "of_med",
            "of_prof",
            "of_esp",
            "is_oferta_desconhecida",
        ),
    }
    for table, colunas in usadas.items():
        for coluna in colunas:
            assert coluna in EXPECTED_COLUMNS[table], f"{table}.{coluna}"


def test_razao_por_etapa_filtra_escola_ano_e_so_as_cinco_etapas():
    sql, params = queries.school_etapa_razao(
        _fq, co_entidade="31004651", ano=2025
    )

    assert "fato_escola_etapa_ano" in sql
    assert "co_entidade = @co_entidade" in sql
    assert "nu_ano_censo = @ano" in sql
    assert params == [
        ("co_entidade", "STRING", "31004651"),
        ("ano", "INT64", 2025),
    ]
    # Etapas da razão aproximada são constantes de código (allowlist fixa); as
    # etapas sem razão (prof/eja/esp) e `bas` não entram.
    for etapa in ("creche", "pre", "fund_ai", "fund_af", "med"):
        assert f"'{etapa}'" in sql
    for fora in ("bas", "prof", "eja", "esp"):
        assert f"'{fora}'" not in sql
    assert sql.endswith("ORDER BY etapa ASC")


def test_razao_por_etapa_projeta_sem_aritmetica_nem_coalesce():
    sql, _ = queries.school_etapa_razao(_fq, co_entidade="31004651", ano=2025)
    select = sql.split("SELECT", 1)[1].split("FROM", 1)[0]

    for coluna in EXPECTED_COLUMNS["fato_escola_etapa_ano"]:
        assert coluna in select, coluna
    for proibido in ("COALESCE", "SUM(", "AVG(", "ROUND(", "COUNT("):
        assert proibido not in sql.upper(), proibido
    assert "razao_alunos_docente_aprox" in select
    for flag in (
        "is_razao_alunos_docente_missing",
        "is_razao_alunos_docente_nao_aplicavel",
        "is_razao_alunos_docente_inconsistente",
        "is_razao_alunos_docente_abaixo_porte",
    ):
        assert flag in select, flag


def test_razao_por_etapa_nao_interpola_valor_do_cliente():
    sql, params = queries.school_etapa_razao(
        _fq, co_entidade="31004651", ano=2025
    )

    assert "31004651" not in sql
    assert "2025" not in sql
    assert [name for name, _tipo, _valor in params] == ["co_entidade", "ano"]


def test_expected_schema_exige_razao_social_string_em_dim_mantenedora():
    """Card `t_37270563`: a API consulta `razao_social`, então o startup a exige."""
    assert EXPECTED_COLUMNS["dim_mantenedora"]["razao_social"] == "STRING"
    assert len(EXPECTED_COLUMNS["dim_mantenedora"]) == 6

