"""`GET /v1/schools/{co_entidade}/location` — 404 só fora de MG; NULL ≠ 0 (`A3`)."""

from __future__ import annotations

from tests.unit.conftest import location_row, school_row

CAMPOS_GEO = {
    "co_entidade",
    "endereco_origem",
    "ano_endereco_origem",
    "latitude",
    "longitude",
    "geom",
    "geocoder",
    "geocode_precision",
    "confidence_score",
    "geocoded_at",
    "needs_review",
}


def test_escola_geolocalizada_devolve_os_11_campos_e_geojson(client, repository):
    repository.schools = [school_row()]
    repository.locations = [location_row()]

    resposta = client.get("/v1/schools/31000001/location")

    assert resposta.status_code == 200
    body = resposta.json()
    assert set(body) == {"data", "meta"}
    data = body["data"]
    assert set(data) == CAMPOS_GEO | {"is_geolocalizada"}
    assert data["co_entidade"] == "31000001"
    assert data["ano_endereco_origem"] == 2024
    assert data["latitude"] == -19.9167
    assert data["longitude"] == -43.9345
    assert data["geocode_precision"] == "rua"
    assert data["needs_review"] == 0
    assert data["is_geolocalizada"] is True


def test_geom_e_geojson_point_em_ordem_lon_lat(client, repository):
    repository.schools = [school_row()]
    repository.locations = [location_row()]

    geom = client.get("/v1/schools/31000001/location").json()["data"]["geom"]

    assert geom == {"type": "Point", "coordinates": [-43.9345, -19.9167]}


def test_campos_de_auditoria_nao_sao_expostos(client, repository):
    repository.schools = [school_row()]
    repository.locations = [location_row()]

    data = client.get("/v1/schools/31000001/location").json()["data"]

    assert "address_hash" not in data
    assert "is_current" not in data


def test_escola_mg_sem_linha_em_geo_e_200_com_nulls(client, repository):
    repository.schools = [school_row()]
    repository.locations = []

    resposta = client.get("/v1/schools/31000001/location")

    assert resposta.status_code == 200
    data = resposta.json()["data"]
    assert data["latitude"] is None
    assert data["longitude"] is None
    assert data["geom"] is None
    assert data["is_geolocalizada"] is False
    assert data["geocode_precision"] is None
    assert data["needs_review"] is None
    # Ausência nunca vira zero (R2).
    assert data["latitude"] != 0
    assert data["longitude"] != 0


def test_escola_mg_com_linha_sem_coordenada_e_200_com_nulls(client, repository):
    repository.schools = [school_row()]
    repository.locations = [
        location_row(latitude=None, longitude=None, geocode_precision=None, needs_review=1)
    ]

    body = client.get("/v1/schools/31000001/location").json()
    data = body["data"]

    assert data["latitude"] is None
    assert data["longitude"] is None
    assert data["geom"] is None
    assert data["is_geolocalizada"] is False
    # `needs_review` é o inteiro cru do serving, sem tradução.
    assert data["needs_review"] == 1
    # `ano_endereco_origem` continua servido: diz de onde veio o endereço.
    assert data["ano_endereco_origem"] == 2024
    assert body["meta"]["ano_referencia"] == 2024


def test_precisao_municipal_nao_e_ausencia(client, repository):
    """`geocode_precision='city'` é 200 com a precisão declarada (risco do card)."""
    repository.schools = [school_row()]
    repository.locations = [location_row(geocode_precision="city", confidence_score=0.5)]

    data = client.get("/v1/schools/31000001/location").json()["data"]

    assert data["is_geolocalizada"] is True
    assert data["geocode_precision"] == "city"


def test_escola_inexistente_e_404(client, repository):
    repository.schools = []
    repository.locations = [location_row()]

    resposta = client.get("/v1/schools/31999999/location")

    assert resposta.status_code == 404
    assert resposta.json()["code"] == "NAO_ENCONTRADO"
    # Sem escola em MG a consulta de geo nem é feita (não há o que servir).
    assert "get_school_location" not in repository.methods_called()


def test_escola_fora_de_mg_e_404(client, repository):
    repository.schools = [school_row(sg_uf="SP", co_entidade="35000001")]
    repository.locations = [location_row(co_entidade="35000001")]

    resposta = client.get("/v1/schools/35000001/location")

    assert resposta.status_code == 404
    assert resposta.json()["code"] == "NAO_ENCONTRADO"


def test_meta_aponta_a_dimensao_geo_e_o_ano_do_endereco(client, repository):
    repository.schools = [school_row()]
    repository.locations = [location_row()]

    meta = client.get("/v1/schools/31000001/location").json()["meta"]

    assert meta["universo"] == "escolas_mg"
    assert meta["fonte"]["tabela"] == "dim_escola_geolocalizacao"
    assert meta["ano_referencia"] == 2024  # ano_endereco_origem, não censitário
    assert meta["etapa"] == "bas"
    assert "page" not in client.get("/v1/schools/31000001/location").json()


def test_query_string_fora_da_allowlist_e_400(client, repository):
    repository.schools = [school_row()]

    resposta = client.get("/v1/schools/31000001/location", params={"ano": 2024})

    assert resposta.status_code == 400
    assert resposta.json()["code"] == "PARAMETRO_INVALIDO"


def test_co_entidade_invalida_e_422(client, repository):
    resposta = client.get("/v1/schools/123/location")

    assert resposta.status_code == 422
    assert resposta.json()["code"] == "PARAMETRO_INVALIDO"
