"""`GET /v1/schools/{co_entidade}/potencial` — estimativa de gasto potencial.

Fonte única: `mart_potencial_escola` (contrato `mvp-8`, grão
`co_entidade × nu_ano_censo`). Pass-through puro das 14 colunas de resposta,
`ano` opcional (mesma validação de `/indicators`): sem `ano` a série inteira;
com `ano`, 1 item. `NULL` nunca vira `0`; o estado vem em
`status_estimativa` (6 valores do mart). Erros na semântica de `/indicators`:
404 `NAO_ENCONTRADO` (fora de MG ou fora do universo) e 404
`ANO_FORA_DO_CONTRATO` (`ano` sem linha mas com série).
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from panorama_api.core.errors import UpstreamUnavailable
from panorama_api.core.startup import SchemaValidationError
from panorama_api.main import create_app
from panorama_api.repositories import queries
from panorama_api.repositories.expected_schema import EXPECTED_COLUMNS
from panorama_api.schemas.potencial import STATUS_ESTIMATIVA
from panorama_api.services.potencial import (
    AVISO_POTENCIAL_RAIO_CENARIO,
    AVISO_POTENCIAL_RAIO_SEM_COORDENADA,
)
from tests.unit.conftest import FakeRepository, full_schema, potencial_row, school_row

URL = "/v1/schools/31000001/potencial"

#: As 14 colunas de resposta de `mart_potencial_escola` (decisão 4 do card).
_CAMPOS_ITEM = {
    "nu_ano_censo",
    "status_estimativa",
    "motivo_sem_raio",
    "ticket_implicito_min",
    "ticket_implicito_max",
    "ticket_implicito_anel_1_5",
    "ticket_implicito_anel_3",
    "ticket_implicito_anel_5",
    "razao_ticket_aneis",
    "flg_divergencia_ticket_anel",
    "qt_mat_bas",
    "is_qt_mat_bas_missing",
    "estimativa_gasto_escola_min_mensal",
    "estimativa_gasto_escola_max_mensal",
}

#: Row por status_estimativa, com os NULLs que o mart publica em cada estado.
_STATUS_ROWS: dict[str, dict[str, object]] = {
    "sem_coordenada": {
        "is_geocode_utilizavel": False,
        "motivo_sem_raio": "sem_coordenada",
        "ticket_implicito_min": None,
        "ticket_implicito_max": None,
        "ticket_implicito_anel_1_5": None,
        "ticket_implicito_anel_3": None,
        "ticket_implicito_anel_5": None,
        "razao_ticket_aneis": None,
        "flg_divergencia_ticket_anel": None,
        "estimativa_gasto_escola_min_mensal": None,
        "estimativa_gasto_escola_max_mensal": None,
    },
    "precisao_insuficiente": {
        "is_geocode_utilizavel": False,
        "motivo_sem_raio": "precisao_insuficiente",
        "ticket_implicito_min": None,
        "ticket_implicito_max": None,
        "ticket_implicito_anel_1_5": None,
        "ticket_implicito_anel_3": None,
        "ticket_implicito_anel_5": None,
        "razao_ticket_aneis": None,
        "flg_divergencia_ticket_anel": None,
        "estimativa_gasto_escola_min_mensal": None,
        "estimativa_gasto_escola_max_mensal": None,
    },
    "ticket_implicito_nulo": {
        "is_geocode_utilizavel": True,
        "motivo_sem_raio": None,
        "ticket_implicito_min": None,
        "ticket_implicito_max": None,
        "ticket_implicito_anel_1_5": None,
        "ticket_implicito_anel_3": None,
        "ticket_implicito_anel_5": None,
        "razao_ticket_aneis": None,
        "flg_divergencia_ticket_anel": None,
        "estimativa_gasto_escola_min_mensal": None,
        "estimativa_gasto_escola_max_mensal": None,
    },
    "matricula_nao_informada": {
        "is_geocode_utilizavel": True,
        "motivo_sem_raio": None,
        "qt_mat_bas": None,
        "is_qt_mat_bas_missing": True,
        "estimativa_gasto_escola_min_mensal": None,
        "estimativa_gasto_escola_max_mensal": None,
    },
    "sem_matricula": {
        "is_geocode_utilizavel": True,
        "motivo_sem_raio": None,
        "qt_mat_bas": 0,
        "is_qt_mat_bas_missing": False,
        "estimativa_gasto_escola_min_mensal": None,
        "estimativa_gasto_escola_max_mensal": None,
    },
    "ok": {},
}

#: Avisos esperados por status no recorte de 1 ano.
_AVISOS_POR_STATUS: dict[str, list[str]] = {
    "sem_coordenada": [AVISO_POTENCIAL_RAIO_SEM_COORDENADA],
    "precisao_insuficiente": [AVISO_POTENCIAL_RAIO_SEM_COORDENADA],
    "ticket_implicito_nulo": [],
    "matricula_nao_informada": [],
    "sem_matricula": [],
    "ok": [AVISO_POTENCIAL_RAIO_CENARIO],
}


# -- caminho felizes e envelope ------------------------------------------------


def test_serie_ordenada_por_ano_asc_com_data_items_e_envelope(client, repository):
    repository.potencial = [
        potencial_row(nu_ano_censo=2025),
        potencial_row(nu_ano_censo=2024, ticket_implicito_max=2400.0),
    ]

    response = client.get(URL)

    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"data", "meta"}
    assert set(body["data"]) == {"co_entidade", "items"}
    assert body["data"]["co_entidade"] == "31000001"
    assert [item["nu_ano_censo"] for item in body["data"]["items"]] == [2024, 2025]
    assert set(body["data"]["items"][0]) == _CAMPOS_ITEM
    assert len(_CAMPOS_ITEM) == 14


def test_uma_unica_consulta_no_caminho_200(client, repository):
    """Sem série/histórico paralelos: o caminho 200 faz uma consulta só."""
    repository.potencial = [potencial_row(nu_ano_censo=2025)]

    assert client.get(URL).status_code == 200

    assert repository.chamadas_de_dados() == [
        ("get_school_potencial", {"co_entidade": "31000001", "ano": None})
    ]


def test_com_ano_devolve_um_item_do_ano_pedido(client, repository):
    repository.potencial = [
        potencial_row(nu_ano_censo=2024),
        potencial_row(nu_ano_censo=2025),
    ]

    body = client.get(URL, params={"ano": 2024}).json()

    assert [item["nu_ano_censo"] for item in body["data"]["items"]] == [2024]
    assert body["meta"]["ano_referencia"] == 2024
    assert repository.calls[-1] == (
        "get_school_potencial",
        {"co_entidade": "31000001", "ano": 2024},
    )


def test_meta_tem_universo_etapa_fonte_e_ano_do_item_mais_recente(client, repository):
    repository.potencial = [
        potencial_row(nu_ano_censo=2024),
        potencial_row(nu_ano_censo=2025),
    ]

    meta = client.get(URL).json()["meta"]

    assert meta["contract"] == "serving-marts"
    assert meta["contract_version"] == "mvp-5"  # bump de versão é de outro card
    assert meta["ano_referencia"] == 2025  # item mais recente da série
    assert meta["etapa"] == "bas"
    assert meta["universo"] == "escolas_privadas_ativas_mg"
    assert meta["fonte"] == {
        "orgao": "INEP",
        "base": "Censo Escolar",
        "tabela": "mart_potencial_escola",
    }
    assert meta["cobertura"] is None
    assert meta["definicoes"] is None


def test_campos_sao_pass_through_sem_arredondar_nem_calcular(client, repository):
    repository.potencial = [potencial_row()]

    item = client.get(URL).json()["data"]["items"][0]

    assert item == {
        "nu_ano_censo": 2025,
        "status_estimativa": "ok",
        "motivo_sem_raio": None,
        "ticket_implicito_min": 2380.52,
        "ticket_implicito_max": 2591.13,
        "ticket_implicito_anel_1_5": 2380.52,
        "ticket_implicito_anel_3": 2419.65,
        "ticket_implicito_anel_5": 2591.13,
        "razao_ticket_aneis": 1.088475,
        "flg_divergencia_ticket_anel": False,
        "qt_mat_bas": 518,
        "is_qt_mat_bas_missing": False,
        "estimativa_gasto_escola_min_mensal": 1233109.36,
        "estimativa_gasto_escola_max_mensal": 1342205.34,
    }


def test_flag_de_divergencia_e_divulgacao_do_mart(client, repository):
    repository.potencial = [
        potencial_row(flg_divergencia_ticket_anel=True, razao_ticket_aneis=1.485)
    ]

    item = client.get(URL).json()["data"]["items"][0]

    assert item["flg_divergencia_ticket_anel"] is True
    assert item["razao_ticket_aneis"] == 1.485


# -- os 6 status_estimativa e os avisos --------------------------------------


def test_o_enum_do_contrato_tem_seis_status():
    assert set(STATUS_ESTIMATIVA) == set(_STATUS_ROWS)
    assert len(STATUS_ESTIMATIVA) == 6


@pytest.mark.parametrize("status", STATUS_ESTIMATIVA)
def test_cada_status_atravessa_o_pass_through_e_define_o_aviso(
    client, repository, status
):
    repository.potencial = [
        potencial_row(status_estimativa=status, **_STATUS_ROWS[status])
    ]

    body = client.get(URL).json()
    item = body["data"]["items"][0]

    assert item["status_estimativa"] == status
    assert set(item) == _CAMPOS_ITEM
    assert body["meta"]["avisos"] == _AVISOS_POR_STATUS[status]


@pytest.mark.parametrize("status", ("sem_coordenada", "precisao_insuficiente"))
def test_sem_coordenada_e_precisao_insuficiente_tem_tudo_nulo_e_motivo(
    client, repository, status
):
    repository.potencial = [
        potencial_row(status_estimativa=status, **_STATUS_ROWS[status])
    ]

    item = client.get(URL).json()["data"]["items"][0]

    assert item["motivo_sem_raio"] == status
    for campo in (
        "ticket_implicito_min",
        "ticket_implicito_max",
        "ticket_implicito_anel_1_5",
        "ticket_implicito_anel_3",
        "ticket_implicito_anel_5",
        "razao_ticket_aneis",
        "flg_divergencia_ticket_anel",
        "estimativa_gasto_escola_min_mensal",
        "estimativa_gasto_escola_max_mensal",
    ):
        assert item[campo] is None, campo


def test_serie_mista_acumula_os_avisos_sem_duplicar(client, repository):
    repository.potencial = [
        potencial_row(nu_ano_censo=2024, status_estimativa="sem_coordenada",
                      **_STATUS_ROWS["sem_coordenada"]),
        potencial_row(nu_ano_censo=2025, status_estimativa="ok"),
    ]

    meta = client.get(URL).json()["meta"]

    assert meta["avisos"] == [
        AVISO_POTENCIAL_RAIO_CENARIO,
        AVISO_POTENCIAL_RAIO_SEM_COORDENADA,
    ]


def test_aviso_de_sem_coordenada_so_da_condicao_observada_no_recorte(
    client, repository
):
    repository.potencial = [
        potencial_row(nu_ano_censo=2024, status_estimativa="precisao_insuficiente",
                      **_STATUS_ROWS["precisao_insuficiente"]),
        potencial_row(nu_ano_censo=2025, status_estimativa="ok"),
    ]

    # Só o ano de precisão insuficiente: não há `ok` no recorte pedido.
    meta = client.get(URL, params={"ano": 2024}).json()["meta"]

    assert meta["avisos"] == [AVISO_POTENCIAL_RAIO_SEM_COORDENADA]


# -- NULL ≠ 0 ----------------------------------------------------------------


def test_ticket_nulo_sai_null_nunca_zero(client, repository):
    repository.potencial = [
        potencial_row(
            status_estimativa="ticket_implicito_nulo",
            **_STATUS_ROWS["ticket_implicito_nulo"],
        )
    ]

    item = client.get(URL).json()["data"]["items"][0]

    for campo in (
        "ticket_implicito_min",
        "ticket_implicito_max",
        "ticket_implicito_anel_1_5",
        "ticket_implicito_anel_3",
        "ticket_implicito_anel_5",
        "razao_ticket_aneis",
        "flg_divergencia_ticket_anel",
        "estimativa_gasto_escola_min_mensal",
        "estimativa_gasto_escola_max_mensal",
    ):
        assert item[campo] is None, campo


def test_matricula_nao_informada_preserva_qt_nulo_e_estimativa_nula(
    client, repository
):
    repository.potencial = [
        potencial_row(
            status_estimativa="matricula_nao_informada",
            **_STATUS_ROWS["matricula_nao_informada"],
        )
    ]

    item = client.get(URL).json()["data"]["items"][0]

    assert item["qt_mat_bas"] is None  # nunca 0
    assert item["is_qt_mat_bas_missing"] is True
    assert item["ticket_implicito_min"] == 2380.52  # tem por aluno
    assert item["estimativa_gasto_escola_min_mensal"] is None
    assert item["estimativa_gasto_escola_max_mensal"] is None


def test_sem_matricula_preserva_zero_observado_e_estimativa_nula(
    client, repository
):
    repository.potencial = [
        potencial_row(
            status_estimativa="sem_matricula", **_STATUS_ROWS["sem_matricula"]
        )
    ]

    item = client.get(URL).json()["data"]["items"][0]

    assert item["qt_mat_bas"] == 0  # zero observado
    assert item["is_qt_mat_bas_missing"] is False
    assert item["ticket_implicito_min"] == 2380.52  # tem por aluno
    assert item["estimativa_gasto_escola_min_mensal"] is None
    assert item["estimativa_gasto_escola_max_mensal"] is None


# -- erros -------------------------------------------------------------------


def test_escola_inexistente_no_recorte_mg_e_404(client, repository):
    response = client.get(URL)

    assert response.status_code == 404
    body = response.json()
    assert body["code"] == "NAO_ENCONTRADO"
    assert body["type"] == "https://api.panorama/erros/nao-encontrado"
    assert "não encontrada no recorte MG" in body["detail"]
    assert "data" not in body


def test_escola_publica_fora_do_universo_e_404(client, repository):
    repository.schools = [school_row(tp_dependencia="3")]

    response = client.get(URL)

    assert response.status_code == 404
    body = response.json()
    assert body["code"] == "NAO_ENCONTRADO"
    assert "não pertence ao universo de potencial (privadas ativas MG)" in body["detail"]
    assert "data" not in body


def test_escola_inativa_fora_do_universo_e_404(client, repository):
    repository.schools = [
        school_row(tp_dependencia="4", tp_situacao_funcionamento="2")
    ]

    response = client.get(URL)

    assert response.status_code == 404
    assert response.json()["code"] == "NAO_ENCONTRADO"
    assert "não pertence ao universo de potencial" in response.json()["detail"]


def test_escola_privada_ativa_sem_linha_na_mart_e_404(client, repository):
    repository.schools = [school_row()]  # privada ativa em MG

    response = client.get(URL)

    assert response.status_code == 404
    assert response.json()["code"] == "NAO_ENCONTRADO"
    assert "não pertence ao universo de potencial" in response.json()["detail"]


def test_ano_sem_linha_mas_com_serie_e_404_ano_fora_do_contrato(client, repository):
    repository.schools = [school_row()]
    repository.potencial = [
        potencial_row(nu_ano_censo=2024),
        potencial_row(nu_ano_censo=2025),
    ]

    response = client.get(URL, params={"ano": 2020})

    assert response.status_code == 404
    body = response.json()
    assert body["code"] == "ANO_FORA_DO_CONTRATO"
    assert body["type"] == "https://api.panorama/erros/ano-fora-do-contrato"
    assert "em 2020" in body["detail"]
    assert "anos disponíveis: 2024, 2025" in body["detail"]
    assert "data" not in body
    # consulta do ano pedido + consulta da série (sem `ano`)
    consultas = [
        kwargs for nome, kwargs in repository.calls if nome == "get_school_potencial"
    ]
    assert consultas == [
        {"co_entidade": "31000001", "ano": 2020},
        {"co_entidade": "31000001", "ano": None},
    ]


def test_co_entidade_invalida_e_422(client):
    response = client.get("/v1/schools/abc/potencial")

    assert response.status_code == 422
    body = response.json()
    assert body["code"] == "PARAMETRO_INVALIDO"
    assert body["errors"][0]["loc"] == ["path", "co_entidade"]


def test_ano_invalido_e_422(client, repository):
    for ano in (1999, 2101, "abc"):
        response = client.get(URL, params={"ano": ano})

        assert response.status_code == 422, ano
        body = response.json()
        assert body["code"] == "PARAMETRO_INVALIDO"
        assert body["errors"][0]["loc"] == ["query", "ano"]


def test_parametro_fora_da_allowlist_e_400(client, repository):
    repository.potencial = [potencial_row()]

    for query in ({"limit": "10"}, {"uf": "SP"}, {"q": "escola"}, {"order": "ano"}):
        response = client.get(URL, params=query)

        assert response.status_code == 400, query
        assert response.json()["code"] == "PARAMETRO_INVALIDO"
    assert repository.chamadas_de_dados() == []  # rejeita antes de consultar


def test_fonte_indisponivel_e_503(client, repository):
    repository.errors["get_school_potencial"] = UpstreamUnavailable("timeout")

    response = client.get(URL)

    assert response.status_code == 503
    body = response.json()
    assert body["code"] == "FONTE_INDISPONIVEL"
    assert "timeout" not in body["detail"]
    assert "data" not in body


def test_resposta_e_cacheavel(client, repository):
    repository.potencial = [potencial_row()]

    response = client.get(URL)

    assert response.status_code == 200
    assert response.headers["cache-control"].startswith("public, max-age=86400")
    assert "etag" in {name.lower() for name in response.headers}


# -- contrato da consulta ----------------------------------------------------


def _fq(table: str) -> str:
    return f"`proj.dset.{table}`"


def test_consulta_sem_ano_filtra_so_a_escola_e_ordena_por_ano():
    sql, params = queries.school_potencial(_fq, co_entidade="31000001", ano=None)

    assert "FROM `proj.dset.mart_potencial_escola`" in sql
    assert "WHERE co_entidade = @co_entidade\n" in sql
    assert "nu_ano_censo = @ano" not in sql
    assert "ORDER BY nu_ano_censo ASC" in sql
    assert [(name, tipo) for name, tipo, _ in params] == [("co_entidade", "STRING")]
    assert "31000001" not in sql  # valor nunca interpolado


def test_consulta_com_ano_parametriza_o_ano_como_int64():
    sql, params = queries.school_potencial(_fq, co_entidade="31000001", ano=2025)

    assert "WHERE co_entidade = @co_entidade AND nu_ano_censo = @ano" in sql
    assert "ORDER BY nu_ano_censo ASC" in sql
    assert params == [
        ("co_entidade", "STRING", "31000001"),
        ("ano", "INT64", 2025),
    ]


def test_consulta_e_pass_through_sem_coalesce_sem_join_sem_calculo():
    for ano in (None, 2025):
        sql, _ = queries.school_potencial(_fq, co_entidade="31000001", ano=ano)

        for proibido in (
            "COALESCE",
            "JOIN",
            "GROUP BY",
            "COUNT(",
            "SUM(",
            "AVG(",
            "MIN(",
            "MAX(",
            "ROUND(",
            "CASE WHEN",
            "*",
        ):
            assert proibido not in sql.upper(), (ano, proibido)


def test_projecao_e_derivada_do_schema_esperado_com_15_colunas():
    sql, _ = queries.school_potencial(_fq, co_entidade="31000001", ano=None)

    selecionadas = sql.split("FROM", 1)[0].removeprefix("SELECT").strip().split(", ")
    assert len(selecionadas) == 15
    assert set(selecionadas) == set(EXPECTED_COLUMNS["mart_potencial_escola"]) - {
        "is_geocode_utilizavel"
    }
    assert "is_geocode_utilizavel" not in selecionadas


# -- expected_schema fail-closed e dry-run ----------------------------------


def test_expected_schema_tem_as_16_colunas_do_mart_potencial():
    colunas = EXPECTED_COLUMNS["mart_potencial_escola"]

    assert len(colunas) == 16
    assert colunas["co_entidade"] == "STRING"
    assert colunas["nu_ano_censo"] == "INTEGER"
    assert colunas["is_geocode_utilizavel"] == "BOOLEAN"
    assert colunas["motivo_sem_raio"] == "STRING"
    for campo in (
        "ticket_implicito_min",
        "ticket_implicito_max",
        "ticket_implicito_anel_1_5",
        "ticket_implicito_anel_3",
        "ticket_implicito_anel_5",
        "razao_ticket_aneis",
        "estimativa_gasto_escola_min_mensal",
        "estimativa_gasto_escola_max_mensal",
    ):
        assert colunas[campo] == "FLOAT", campo
    assert colunas["flg_divergencia_ticket_anel"] == "BOOLEAN"
    assert colunas["qt_mat_bas"] == "INTEGER"
    assert colunas["is_qt_mat_bas_missing"] == "BOOLEAN"
    assert colunas["status_estimativa"] == "STRING"


def test_startup_falha_fechado_sem_a_tabela_potencial(settings):
    schema = full_schema()
    del schema["mart_potencial_escola"]
    app = create_app(settings=settings, repository=FakeRepository(schema=schema))

    with pytest.raises(SchemaValidationError) as excinfo:
        with TestClient(app):
            pass

    assert "mart_potencial_escola" in str(excinfo.value)


def test_startup_falha_fechado_com_coluna_ausente_do_potencial(settings):
    schema = full_schema()
    del schema["mart_potencial_escola"]["status_estimativa"]
    app = create_app(settings=settings, repository=FakeRepository(schema=schema))

    with pytest.raises(SchemaValidationError) as excinfo:
        with TestClient(app):
            pass

    assert "mart_potencial_escola.status_estimativa: coluna ausente" in str(
        excinfo.value
    )


def test_startup_falha_fechado_com_tipo_divergente_no_potencial(settings):
    schema = full_schema()
    schema["mart_potencial_escola"]["ticket_implicito_min"] = "STRING"
    app = create_app(settings=settings, repository=FakeRepository(schema=schema))

    with pytest.raises(SchemaValidationError) as excinfo:
        with TestClient(app):
            pass

    mensagem = str(excinfo.value)
    assert "mart_potencial_escola.ticket_implicito_min" in mensagem
    assert "STRING" in mensagem


def test_dry_run_mede_os_dois_caminhos_e_aplica_os_dois_orcamentos():
    from scripts.dry_run_templates import (
        ORCAMENTOS,
        ORCAMENTO_POTENCIAL,
        ORCAMENTO_POTENCIAL_MAX_BYTES,
        ORCAMENTO_POTENCIAL_SERIE,
        ORCAMENTO_POTENCIAL_SERIE_MAX_BYTES,
        production_queries,
    )

    consultas = production_queries("p", "d")

    assert "school_potencial" in consultas
    assert "school_potencial_serie" in consultas
    sql_ano, params_ano = consultas["school_potencial"]
    sql_serie, params_serie = consultas["school_potencial_serie"]
    assert "mart_potencial_escola" in sql_ano
    assert "nu_ano_censo = @ano" in sql_ano
    assert "nu_ano_censo = @ano" not in sql_serie
    assert [name for name, _, _ in params_ano] == ["co_entidade", "ano"]
    assert [name for name, _, _ in params_serie] == ["co_entidade"]

    assert ORCAMENTO_POTENCIAL == ("school_potencial",)
    assert ORCAMENTO_POTENCIAL_MAX_BYTES == 1048576  # 1 MiB
    assert ORCAMENTO_POTENCIAL_SERIE == ("school_potencial_serie",)
    assert ORCAMENTO_POTENCIAL_SERIE_MAX_BYTES == 8388608  # 8 MiB
    orcamentos = {consultas_: teto for consultas_, teto, _ in ORCAMENTOS}
    assert orcamentos[ORCAMENTO_POTENCIAL] == ORCAMENTO_POTENCIAL_MAX_BYTES
    assert (
        orcamentos[ORCAMENTO_POTENCIAL_SERIE]
        == ORCAMENTO_POTENCIAL_SERIE_MAX_BYTES
    )


def test_schema_openapi_expoe_a_rota_e_as_14_colunas(client):
    schema = client.get("/openapi.json").json()
    props = schema["components"]["schemas"]["PotencialItem"]["properties"]

    assert set(props) == _CAMPOS_ITEM
    operacao = schema["paths"]["/v1/schools/{co_entidade}/potencial"]["get"]
    texto = f"{operacao['summary']} {operacao['description']}"
    assert "sem cálculo" in texto
    assert "COALESCE" in texto
    assert "NULL" in texto
