"""`GET /v1/schools/{co_entidade}/evolution` — flags tri-estado (`A5`).

`null` ≠ `false`: as 6 flags vêm prontas do `mart_escola` e a API não pode
converter ausência (sem baseline / oferta desconhecida) em "não mudou".
"""

from __future__ import annotations

from panorama_api.repositories import queries
from panorama_api.repositories.expected_schema import FLAGS_MUDANCA
from tests.unit.conftest import null_row, school_row

FLAGS = (
    "flg_nome_mudou",
    "flg_mantenedora_mudou",
    "flg_situacao_mudou",
    "flg_categoria_mudou",
    "flg_municipio_mudou",
    "flg_oferta_mudou",
)


def evolution_row(**overrides) -> dict:
    """Linha de `mart_escola` com todas as colunas (flags NULL por padrão)."""
    row = null_row(
        "mart_escola",
        co_entidade="31000001",
        nu_ano_censo=2025,
        is_mg=True,
        n_etapas_metodologia_incomparavel=0,
    )
    row.update(overrides)
    return row


def _sem_flags(**valores) -> dict:
    """Todas as 6 flags com o mesmo valor (ou `None`)."""
    return {flag: valores.get("valor") for flag in FLAGS}


def test_serie_devolve_um_item_por_ano_em_ordem_ascendente(client, repository):
    repository.evolution = [
        evolution_row(nu_ano_censo=2023),
        evolution_row(nu_ano_censo=2022),
        evolution_row(nu_ano_censo=2024),
    ]

    resposta = client.get("/v1/schools/31000001/evolution")

    assert resposta.status_code == 200
    body = resposta.json()
    assert set(body) == {"data", "meta"}
    assert body["data"]["co_entidade"] == "31000001"
    anos = [item["nu_ano_censo"] for item in body["data"]["items"]]
    assert anos == [2022, 2023, 2024]
    assert set(body["data"]["items"][0]) == {"nu_ano_censo", *FLAGS}


def test_tri_estado_preservado_null_nao_vira_false(client, repository):
    """Primeiro ano: `NULL` em todas as flags chega ao JSON como `null`."""
    repository.evolution = [
        evolution_row(nu_ano_censo=2020, **_sem_flags()),
    ]

    item = client.get("/v1/schools/31000001/evolution").json()["data"]["items"][0]

    for flag in FLAGS:
        assert item[flag] is None, f"{flag} virou {item[flag]!r} em vez de null"
        assert item[flag] is not False


def test_false_e_igual_e_true_e_mudou(client, repository):
    repository.evolution = [
        evolution_row(nu_ano_censo=2021, **_sem_flags(valor=False)),
        evolution_row(
            nu_ano_censo=2022,
            **_sem_flags(valor=True),
        ),
    ]

    items = client.get("/v1/schools/31000001/evolution").json()["data"]["items"]

    for flag in FLAGS:
        assert items[0][flag] is False
        assert items[1][flag] is True


def test_flags_sao_independentes_e_o_null_de_uma_nao_afeta_as_outras(
    client, repository
):
    """Oferta desconhecida (`flg_oferta_mudou=null`) não contamina as demais."""
    repository.evolution = [
        evolution_row(
            nu_ano_censo=2025,
            flg_nome_mudou=False,
            flg_mantenedora_mudou=True,
            flg_situacao_mudou=False,
            flg_categoria_mudou=None,
            flg_municipio_mudou=False,
            flg_oferta_mudou=None,
        ),
    ]

    item = client.get("/v1/schools/31000001/evolution").json()["data"]["items"][0]

    assert item["flg_nome_mudou"] is False
    assert item["flg_mantenedora_mudou"] is True
    assert item["flg_situacao_mudou"] is False
    assert item["flg_categoria_mudou"] is None
    assert item["flg_municipio_mudou"] is False
    assert item["flg_oferta_mudou"] is None


def test_meta_aponta_o_mart_o_universo_e_o_ano_do_ultimo_item(client, repository):
    repository.evolution = [
        evolution_row(nu_ano_censo=2020),
        evolution_row(nu_ano_censo=2021),
        evolution_row(nu_ano_censo=2022),
    ]

    body = client.get("/v1/schools/31000001/evolution").json()
    meta = body["meta"]

    assert meta["fonte"]["tabela"] == "mart_escola"
    assert meta["universo"] == "escolas_mg"
    assert meta["ano_referencia"] == 2022
    assert meta["etapa"] == "bas"
    assert "page" not in body


def test_meta_traz_a_definicao_de_flg_oferta_mudou(client, repository):
    repository.evolution = [evolution_row(nu_ano_censo=2025)]

    definicoes = client.get("/v1/schools/31000001/evolution").json()["meta"]["definicoes"]

    assert "flg_oferta_mudou" in definicoes
    definicao = definicoes["flg_oferta_mudou"]
    assert "2024→2025" in definicao
    assert "PROF" in definicao and "EJA" in definicao
    assert "NULL" in definicao and "false" in definicao


def test_aviso_de_metodologia_por_ano(client, repository):
    repository.evolution = [
        evolution_row(nu_ano_censo=2024, n_etapas_metodologia_incomparavel=0),
        evolution_row(nu_ano_censo=2025, n_etapas_metodologia_incomparavel=2),
    ]

    avisos = client.get("/v1/schools/31000001/evolution").json()["meta"]["avisos"]

    assert avisos == ["METODOLOGIA_INCOMPARAVEL_2025"]


def test_escola_inexistente_e_404(client, repository):
    repository.schools = []
    repository.evolution = []

    resposta = client.get("/v1/schools/31999999/evolution")

    assert resposta.status_code == 404
    assert resposta.json()["code"] == "NAO_ENCONTRADO"
    assert "não encontrada" in resposta.json()["detail"]


def test_escola_em_mg_sem_serie_e_404_com_o_recorte_no_detalhe(client, repository):
    repository.schools = [school_row()]
    repository.evolution = []

    resposta = client.get("/v1/schools/31000001/evolution")

    assert resposta.status_code == 404
    body = resposta.json()
    assert body["code"] == "NAO_ENCONTRADO"
    assert "série" in body["detail"]
    assert "mart_escola" in body["detail"]
    # Nunca 200 com lista vazia.
    assert "data" not in body


def test_escola_fora_de_mg_e_404(client, repository):
    repository.schools = [school_row(sg_uf="SP", co_entidade="35000001")]
    repository.evolution = [evolution_row(co_entidade="35000001", is_mg=False)]

    resposta = client.get("/v1/schools/35000001/evolution")

    assert resposta.status_code == 404
    assert resposta.json()["code"] == "NAO_ENCONTRADO"


def test_query_string_fora_da_allowlist_e_400(client, repository):
    repository.evolution = [evolution_row()]

    resposta = client.get("/v1/schools/31000001/evolution", params={"ano": 2024})

    assert resposta.status_code == 400
    assert resposta.json()["code"] == "PARAMETRO_INVALIDO"


def test_co_entidade_invalida_e_422(client, repository):
    resposta = client.get("/v1/schools/123/evolution")

    assert resposta.status_code == 422
    assert resposta.json()["code"] == "PARAMETRO_INVALIDO"


# -- SQL: projeção mínima e filtro por co_entidade --------------------------


def _fq(table: str) -> str:
    return f"`panorama-escola-staging.panorama_serving.{table}`"


def test_sql_projeta_apenas_as_nove_colunas_sem_estrela():
    sql, params = queries.school_evolution(_fq, co_entidade="31000001")
    projecao = sql.split("FROM", 1)[0].removeprefix("SELECT ").strip().split(", ")

    assert len(projecao) == 9
    assert projecao == [
        "co_entidade",
        "nu_ano_censo",
        "n_etapas_metodologia_incomparavel",
        *FLAGS_MUDANCA,
    ]
    assert "*" not in projecao
    assert params == [("co_entidade", "STRING", "31000001")]


def test_sql_nao_reusa_a_projecao_do_historico_nem_converte_null_em_false():
    sql, _ = queries.school_evolution(_fq, co_entidade="31000001")

    assert queries.MART_ESCOLA_SELECT not in sql
    assert "COALESCE" not in sql.upper()
    assert "SELECT *" not in sql.upper()
    assert "FROM `panorama-escola-staging.panorama_serving.mart_escola`" in sql
    assert "WHERE co_entidade = @co_entidade AND is_mg = TRUE" in sql
    assert sql.rstrip().endswith("ORDER BY nu_ano_censo ASC")


def test_flags_fazem_parte_do_schema_esperado_do_mart():
    from panorama_api.repositories.expected_schema import EXPECTED_COLUMNS

    for flag in FLAGS_MUDANCA:
        assert EXPECTED_COLUMNS["mart_escola"][flag] == "BOOLEAN"
