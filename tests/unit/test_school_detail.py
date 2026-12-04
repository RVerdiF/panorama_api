"""`GET /v1/schools/{co_entidade}` — detalhe `dim_escola` (card `t_eed1c14b`)."""

from __future__ import annotations

from tests.unit.conftest import history_row, school_row

URL = "/v1/schools/31000001"

#: Campos de `School` (lista) — o detalhe é este conjunto + os 6 novos.
CAMPOS_DA_LISTA = {
    "co_entidade",
    "no_entidade",
    "co_municipio",
    "no_municipio",
    "sg_uf",
    "tp_dependencia",
    "tp_categoria_escola_privada",
    "tp_localizacao",
    "tp_situacao_funcionamento",
    "cnpj_raiz_mantenedora",
    "is_cnpj_generic",
    "oferta",
    "is_oferta_desconhecida",
    "nu_ano_ultimo_registro",
    "n_anos_serie",
    "ano_primeiro_registro",
    "ano_ultimo_registro",
}

#: As 6 colunas de `dim_escola` que a v1 não servia antes deste card.
CAMPOS_NOVOS = {
    "co_uf",
    "co_distrito",
    "tp_localizacao_diferenciada",
    "nu_cnpj_escola_privada",
    "cnpj_completo_mantenedora",
    "is_cnpj_mantenedora_missing",
}


def _detalhe_completo(**overrides):
    valores = {
        "co_uf": "31",
        "co_distrito": "310620005",
        "tp_localizacao_diferenciada": "0",
        "nu_cnpj_escola_privada": "16518821000740",
        "cnpj_completo_mantenedora": "16518821000154",
        "is_cnpj_mantenedora_missing": False,
    }
    valores.update(overrides)
    return school_row(**valores)


def test_detalhe_200_traz_os_seis_campos_novos(client, repository):
    repository.schools = [_detalhe_completo()]

    resposta = client.get(URL)

    assert resposta.status_code == 200
    body = resposta.json()
    assert set(body) == {"data", "meta"}
    data = body["data"]
    assert set(data) == CAMPOS_DA_LISTA | CAMPOS_NOVOS
    assert data["co_uf"] == "31"
    assert data["co_distrito"] == "310620005"
    assert data["tp_localizacao_diferenciada"] == "0"
    assert data["nu_cnpj_escola_privada"] == "16518821000740"
    assert data["cnpj_completo_mantenedora"] == "16518821000154"
    assert data["is_cnpj_mantenedora_missing"] is False


def test_meta_do_detalhe_aponta_dim_escola_e_ano_do_ultimo_registro(client, repository):
    repository.schools = [_detalhe_completo(nu_ano_ultimo_registro=2024)]

    meta = client.get(URL).json()["meta"]

    assert meta["ano_referencia"] == 2024
    assert meta["etapa"] == "bas"
    assert meta["universo"] == "escolas_mg"
    assert meta["fonte"]["tabela"] == "dim_escola"
    # `dim_escola` não tem `n_etapas_metodologia_incomparavel`: nenhum aviso.
    assert meta["avisos"] == []
    assert "page" not in meta


def test_escola_inexistente_e_404_sem_consultar_a_lista(client, repository):
    resposta = client.get(URL)

    assert resposta.status_code == 404
    body = resposta.json()
    assert body["code"] == "NAO_ENCONTRADO"
    assert body["instance"] == "/v1/schools/31000001"
    assert "data" not in body
    assert repository.methods_called().count("get_school_detail") == 1
    assert "search_schools" not in repository.methods_called()


def test_escola_fora_de_mg_e_404(client, repository):
    repository.schools = [school_row(sg_uf="SP", co_uf="35")]

    resposta = client.get(URL)

    assert resposta.status_code == 404
    assert resposta.json()["code"] == "NAO_ENCONTRADO"


def test_cnpj_nulo_vem_com_a_flag_real(client, repository):
    """R2: CNPJ `null` é 'não informado'; a flag diz se a mantenedora é ausente."""
    repository.schools = [
        _detalhe_completo(
            cnpj_completo_mantenedora=None,
            nu_cnpj_escola_privada=None,
            is_cnpj_mantenedora_missing=True,
            cnpj_raiz_mantenedora=None,
        )
    ]

    data = client.get(URL).json()["data"]

    assert data["cnpj_completo_mantenedora"] is None
    assert data["is_cnpj_mantenedora_missing"] is True
    assert data["nu_cnpj_escola_privada"] is None


def test_oferta_tri_estado_preservada_no_detalhe(client, repository):
    repository.schools = [
        _detalhe_completo(is_oferta_desconhecida=True, of_med=None, of_esp=0)
    ]

    oferta = client.get(URL).json()["data"]

    assert oferta["oferta"]["med"] is None
    assert oferta["oferta"]["esp"] is False
    assert oferta["oferta"]["bas"] is True
    assert oferta["is_oferta_desconhecida"] is True


def test_string_vazia_do_serving_vira_null(client, repository):
    """Medido no serving: `tp_localizacao_diferenciada = ''` em escolas de MG."""
    repository.schools = [
        _detalhe_completo(tp_localizacao_diferenciada="", co_distrito="", co_uf="")
    ]

    data = client.get(URL).json()["data"]

    assert data["tp_localizacao_diferenciada"] is None
    assert data["co_distrito"] is None
    assert data["co_uf"] is None


def test_history_continua_respondendo_e_nao_e_sombreada(client, repository):
    """Sem sombreamento: `/schools/{id}` não captura `/schools/{id}/history`."""
    repository.schools = [_detalhe_completo()]
    repository.history = [history_row(nu_ano_censo=2024), history_row(nu_ano_censo=2025)]

    resposta = client.get(f"{URL}/history")

    assert resposta.status_code == 200
    body = resposta.json()
    assert set(body) == {"data", "meta"}
    assert body["data"]["co_entidade"] == "31000001"
    assert [item["nu_ano_censo"] for item in body["data"]["items"]] == [2024, 2025]
    assert "get_school_detail" not in repository.methods_called()


def test_lista_mantem_o_contrato_atual(client, repository):
    """`/v1/schools` não ganha os 6 campos: contrato da lista inalterado."""
    repository.schools = [_detalhe_completo()]

    school = client.get("/v1/schools", params={"co_entidade": "31000001"}).json()["data"][0]

    assert set(school) == CAMPOS_DA_LISTA
    assert not CAMPOS_NOVOS & set(school)


def test_query_string_fora_da_allowlist_e_400(client, repository):
    repository.schools = [_detalhe_completo()]

    resposta = client.get(URL, params={"ano": 2025})

    assert resposta.status_code == 400
    body = resposta.json()
    assert body["code"] == "PARAMETRO_INVALIDO"
    assert body["errors"][0]["loc"] == ["query", "ano"]
    assert repository.methods_called() == ["get_table_columns"]


def test_co_entidade_invalida_e_422(client):
    resposta = client.get("/v1/schools/123")

    assert resposta.status_code == 422
    assert resposta.json()["errors"][0]["loc"] == ["path", "co_entidade"]


def test_openapi_expoe_school_detail_com_os_campos_esperados(client):
    schema = client.get("/openapi.json").json()

    operacao = schema["paths"]["/v1/schools/{co_entidade}"]["get"]
    assert operacao["summary"] == "Detalhe corrente da escola (dim_escola)"
    props = schema["components"]["schemas"]["SchoolDetail"]["properties"]
    assert set(props) == CAMPOS_DA_LISTA | CAMPOS_NOVOS
