"""`GET /v1/mantenedoras/{cnpj_raiz}/resumo` (`V7-D R1`): serviço e rota.

Testes herméticos (repositório fake): regras 3.3 de `rede.md` (porte mínimo,
NULL ≠ 0, share e variação calculados no serviço, `n_mun_denominador_nulo`),
o contrato da rota (404/422/400, 304/ETag, `meta`) e os dois recortes.
O SQL gerado é coberto em `test_queries.py`.
"""

from __future__ import annotations

import pytest

from panorama_api.config import Settings
from panorama_api.services import mantenedoras as service
from tests.unit.conftest import FakeRepository

RAIZ = "03773834"
MUNICIPIO = "3106200"

#: Série real do SESI em Belo Horizonte (`rede-evidencia/resultados/19_*.csv`).
SERIE_MUNICIPAL_BH = [
    (2020, 4133, 5, 5, 0, 167658.0, 834),
    (2021, 4274, 5, 5, 0, 153521.0, 758),
    (2022, 4342, 6, 6, 0, 178466.0, 968),
    (2023, 4959, 6, 6, 0, 183316.0, 787),
    (2024, 4904, 6, 6, 0, 183028.0, 814),
    (2025, 4984, 7, 7, 0, 172322.0, 819),
]


def _settings(**overrides) -> Settings:
    base = dict(
        bq_project="panorama-escola-staging",
        bq_dataset="panorama_serving",
        bq_location="us-central1",
        max_bytes_billed=256 * 1024 * 1024,
        validate_schema_on_startup=True,
        contract_version="mvp-5",
    )
    base.update(overrides)
    return Settings(**base)


def serie_municipal_row(**overrides):
    """Linha agregada de `queries.rede_serie` no recorte municipal."""
    row = {
        "nu_ano_censo": 2025,
        "mat_rede": 4984,
        "n_unid": 7,
        "n_unid_com_mat": 7,
        "n_unid_missing": 0,
        "qt_mat_privada": 172322.0,
        "n_escolas_privadas": 819,
    }
    row.update(overrides)
    return row


def serie_estadual_row(**overrides):
    """Linha agregada de `queries.rede_serie` no recorte estadual (MG)."""
    row = {
        "nu_ano_censo": 2025,
        "mat_rede": 23217,
        "mat_rede_coberta": 23217,
        "n_unid": 42,
        "n_unid_com_mat": 42,
        "n_unid_missing": 0,
        "n_mun": 31,
        "qt_mat_privada_mg": 731981.0,
        "n_mun_denominador_nulo": 3,
        "municipio_maior_co_municipio": MUNICIPIO,
        "municipio_maior_no_municipio": "Belo Horizonte",
        "municipio_maior_mat_rede": 4984,
    }
    row.update(overrides)
    return row


def unidade_row(**overrides):
    """Linha de unidade (`mart_escola_indicadores` ⟕ `mart_escola`)."""
    row = {
        "co_entidade": "31005347",
        "no_entidade": "ESCOLA SESI MARIZA ARAUJO",
        "co_municipio": MUNICIPIO,
        "no_municipio": "Belo Horizonte",
        "qt_mat_bas": 1383,
        "is_qt_mat_bas_missing": False,
        "crescimento_yoy_pct": 17.10414902624894,
        "share_privado_pct": 0.8025672868235049,
        "is_abaixo_porte": False,
        "rank_mat_municipio": 15,
        "of_creche": 0,
        "of_pre": 0,
        "of_fund_ai": 1,
        "of_fund_af": 1,
        "of_med": 1,
        "of_prof": 0,
        "of_esp": 1,
        "is_oferta_desconhecida": False,
    }
    row.update(overrides)
    return row


def _resumo(repository: FakeRepository, **kwargs):
    return service.resumo(repository, _settings(), **kwargs)


# -- regras 3.3 (serviço) ---------------------------------------------------


def test_serie_municipal_paridade_com_os_numeros_reais_e_share_calculado():
    """SESI/BH 2020–2025: `mat_rede`, `n_unid`, share pela regra 3.3 e variação."""
    repository = FakeRepository(
        rede_serie=[
            serie_municipal_row(
                nu_ano_censo=ano,
                mat_rede=mat,
                n_unid=n_unid,
                n_unid_com_mat=n_unid_com_mat,
                n_unid_missing=n_unid_missing,
                qt_mat_privada=qt,
                n_escolas_privadas=n_escolas,
            )
            for ano, mat, n_unid, n_unid_com_mat, n_unid_missing, qt, n_escolas in (
                SERIE_MUNICIPAL_BH
            )
        ]
    )

    body = _resumo(repository, cnpj_raiz=RAIZ, co_municipio=MUNICIPIO)

    serie = body.data.serie
    assert [item.nu_ano_censo for item in serie] == [
        2020,
        2021,
        2022,
        2023,
        2024,
        2025,
    ]
    assert [item.mat_rede for item in serie] == [
        4133.0,
        4274.0,
        4342.0,
        4959.0,
        4904.0,
        4984.0,
    ]
    assert [item.n_unid for item in serie] == [5, 5, 6, 6, 6, 7]
    assert serie[-1].n_unid_com_mat == 7
    assert serie[-1].n_unid_missing == 0
    assert serie[-1].qt_mat_privada == 172322.0
    assert serie[-1].n_escolas_privadas == 819
    # Share = mat_rede / qt_mat_privada (2025: 4984 / 172322 = 2,892259839…%).
    assert serie[-1].share_privado_pct == pytest.approx(2.892259839, abs=1e-9)
    assert serie[-1].share_privado_pct == pytest.approx(100 * 4984 / 172322)
    # 1º ano da série não tem ano anterior → variação null (nunca 0).
    assert serie[0].variacao_pct is None
    # 2025 vs 2024 (4904): 100 × (4984 − 4904) ÷ 4904.
    assert serie[-1].variacao_pct == pytest.approx(100 * (4984 - 4904) / 4904)


@pytest.mark.parametrize(
    ("mat_rede", "qt_mat_privada", "esperado"),
    [
        (9, 200.0, None),  # abaixo do porte mínimo (9 < 10) → NULL
        (10, 200.0, 5.0),  # no porte (10) → valor
        (100, 0.0, None),  # denominador 0 → NULL
        (100, None, None),  # denominador NULL → NULL
        (None, 200.0, None),  # numerador NULL → NULL
    ],
)
def test_share_respeita_porte_e_denominador(mat_rede, qt_mat_privada, esperado):
    repository = FakeRepository(
        rede_serie=[
            serie_municipal_row(mat_rede=mat_rede, qt_mat_privada=qt_mat_privada)
        ]
    )

    item = _resumo(repository, cnpj_raiz=RAIZ, co_municipio=MUNICIPIO).data.serie[0]

    if esperado is None:
        assert item.share_privado_pct is None
    else:
        assert item.share_privado_pct == esperado


def test_todas_as_matriculas_nulas_mat_rede_e_null_nunca_zero():
    """`SUM(qt_mat_bas)` de todas NULL é NULL no BQ; o serviço não inventa 0."""
    repository = FakeRepository(
        rede_serie=[
            serie_municipal_row(
                mat_rede=None,
                n_unid=2,
                n_unid_com_mat=0,
                n_unid_missing=2,
            )
        ]
    )

    body = _resumo(repository, cnpj_raiz=RAIZ, co_municipio=MUNICIPIO)
    item = body.data.serie[0]

    assert item.mat_rede is None
    assert item.share_privado_pct is None
    assert item.variacao_pct is None
    assert item.n_unid == 2
    assert item.n_unid_com_mat == 0
    assert item.n_unid_missing == 2
    # Serializa como `null`, nunca como 0.
    assert body.model_dump()["data"]["serie"][0]["mat_rede"] is None


def test_variacao_com_base_zero_ou_ausente_e_null():
    repository = FakeRepository(
        rede_serie=[
            serie_municipal_row(nu_ano_censo=2021, mat_rede=0),
            serie_municipal_row(nu_ano_censo=2022, mat_rede=100),
            # 2023 ausente de propósito (série com buraco)
            serie_municipal_row(nu_ano_censo=2024, mat_rede=110),
            serie_municipal_row(nu_ano_censo=2025, mat_rede=120),
        ]
    )

    serie = _resumo(
        repository, cnpj_raiz=RAIZ, co_municipio=MUNICIPIO
    ).data.serie
    por_ano = {item.nu_ano_censo: item for item in serie}

    assert por_ano[2021].variacao_pct is None  # sem 2020
    assert por_ano[2022].variacao_pct is None  # base 0 → NULL
    assert por_ano[2024].variacao_pct is None  # base 2023 ausente → NULL
    assert por_ano[2025].variacao_pct == pytest.approx(100 * (120 - 110) / 110)


def test_variacao_do_ano_abaixo_do_porte_e_null():
    repository = FakeRepository(
        rede_serie=[
            serie_municipal_row(nu_ano_censo=2024, mat_rede=110),
            serie_municipal_row(nu_ano_censo=2025, mat_rede=9),
        ]
    )

    serie = _resumo(
        repository, cnpj_raiz=RAIZ, co_municipio=MUNICIPIO
    ).data.serie

    assert serie[-1].mat_rede == 9.0
    assert serie[-1].variacao_pct is None  # 9 < porte (10) → NULL


def test_n_unid_missing_e_reportado_na_serie():
    repository = FakeRepository(
        rede_serie=[
            serie_municipal_row(
                n_unid=7, n_unid_com_mat=5, n_unid_missing=2, mat_rede=4000
            )
        ]
    )

    item = _resumo(repository, cnpj_raiz=RAIZ, co_municipio=MUNICIPIO).data.serie[0]

    assert (item.n_unid, item.n_unid_com_mat, item.n_unid_missing) == (7, 5, 2)


def test_estadual_exclui_municipio_sem_denominador_do_numerador():
    """`n_mun_denominador_nulo > 0`: numerador coberto ≠ matrícula total da rede."""
    repository = FakeRepository(
        rede_serie=[
            serie_estadual_row(
                mat_rede=23217,
                mat_rede_coberta=20000,
                qt_mat_privada_mg=731981.0,
                n_mun=31,
                n_mun_denominador_nulo=3,
            )
        ]
    )

    item = _resumo(repository, cnpj_raiz=RAIZ).data.serie[0]

    assert item.n_mun_denominador_nulo == 3
    assert item.mat_rede == 23217.0  # matrícula total da rede (composição)
    assert item.mat_rede_coberta == 20000.0  # só municípios com denominador
    assert item.share_privado_pct == pytest.approx(100 * 20000 / 731981.0)
    # O numerador NÃO é o `mat_rede` total: o município sem denominador sai.
    assert item.share_privado_pct != pytest.approx(100 * 23217 / 731981.0)


def test_estadual_paridade_real_mg_2025():
    repository = FakeRepository(rede_serie=[serie_estadual_row()])

    item = _resumo(repository, cnpj_raiz=RAIZ).data.serie[0]

    assert (item.n_unid, item.n_mun, item.n_mun_denominador_nulo) == (42, 31, 3)
    assert item.share_privado_pct == pytest.approx(100 * 23217 / 731981.0)


def test_estadual_municipio_maior_e_nulo_quando_ausente():
    com_maior = FakeRepository(rede_serie=[serie_estadual_row()])
    item = _resumo(com_maior, cnpj_raiz=RAIZ).data.serie[0]

    assert item.municipio_maior is not None
    assert item.municipio_maior.co_municipio == MUNICIPIO
    assert item.municipio_maior.no_municipio == "Belo Horizonte"
    assert item.municipio_maior.mat_rede == 4984.0

    sem_maior = FakeRepository(
        rede_serie=[
            serie_estadual_row(
                municipio_maior_co_municipio=None,
                municipio_maior_no_municipio=None,
                municipio_maior_mat_rede=None,
            )
        ]
    )
    assert _resumo(sem_maior, cnpj_raiz=RAIZ).data.serie[0].municipio_maior is None


def test_municipio_maior_mantem_matricula_nula_sem_virar_zero():
    repository = FakeRepository(
        rede_serie=[
            serie_estadual_row(
                mat_rede=None,
                mat_rede_coberta=None,
                municipio_maior_mat_rede=None,
            )
        ]
    )

    maior = _resumo(repository, cnpj_raiz=RAIZ).data.serie[0].municipio_maior

    assert maior is not None
    assert maior.co_municipio == MUNICIPIO
    assert maior.mat_rede is None


def test_unidades_oferta_tri_estado_e_flag_null_nunca_vira_false():
    repository = FakeRepository(
        rede_serie=[serie_estadual_row()],
        rede_unidades=[
            unidade_row(
                of_med=None,
                of_prof=0,
                of_esp=1,
                is_oferta_desconhecida=None,
                is_qt_mat_bas_missing=None,
            )
        ],
    )

    unidade = _resumo(
        repository, cnpj_raiz=RAIZ, ano=2025
    ).data.unidades[0]

    assert unidade.of_med is None
    assert unidade.of_prof is False
    assert unidade.of_esp is True
    # NULL da mart continua null — nunca false.
    assert unidade.is_oferta_desconhecida is None
    assert unidade.is_qt_mat_bas_missing is None
    # Métricas da unidade são as publicadas (não recalculadas).
    assert unidade.share_privado_pct == 0.8025672868235049
    assert unidade.crescimento_yoy_pct == 17.10414902624894


def test_unidades_vem_na_ordem_da_mart_com_nulos_por_ultimo():
    repository = FakeRepository(
        rede_serie=[serie_estadual_row()],
        rede_unidades=[
            unidade_row(co_entidade="31000003", qt_mat_bas=None),
            unidade_row(co_entidade="31000002", qt_mat_bas=500),
            unidade_row(co_entidade="31000001", qt_mat_bas=1383),
            unidade_row(co_entidade="31000004", qt_mat_bas=None),
        ],
    )

    unidades = _resumo(repository, cnpj_raiz=RAIZ, ano=2025).data.unidades

    assert [item.co_entidade for item in unidades] == [
        "31000001",
        "31000002",
        "31000003",
        "31000004",
    ]


# -- rota (TestClient + fake) ------------------------------------------------


def test_rota_resumo_estadual_200_com_meta_etag_e_304(client, repository):
    repository.rede_serie = [serie_estadual_row()]
    repository.rede_unidades = [unidade_row()]

    resposta = client.get(f"/v1/mantenedoras/{RAIZ}/resumo")

    assert resposta.status_code == 200
    body = resposta.json()
    assert set(body["data"]) == {
        "cnpj_raiz_mantenedora",
        "razao_social",
        "co_municipio",
        "ano_referencia",
        "serie",
        "unidades",
    }
    assert body["data"]["cnpj_raiz_mantenedora"] == RAIZ
    assert body["data"]["razao_social"] is None  # fixture sem nome na RFB
    assert body["data"]["co_municipio"] is None  # recorte estadual
    assert body["data"]["ano_referencia"] == 2025  # maior de APP_ANOS_DISPONIVEIS
    assert body["meta"]["contract_version"] == "mvp-5"
    assert body["meta"]["universo"] == "privadas_ativas_mg"
    assert body["meta"]["etapa"] == "bas"
    assert body["meta"]["ano_referencia"] == 2025
    assert body["meta"]["fonte"]["tabela"] == "mart_escola_indicadores"
    assert set(body["meta"]["definicoes"]) == {"share_rede", "variacao_anual"}
    assert "participação" in body["meta"]["definicoes"]["share_rede"]
    assert "porte mínimo" in body["meta"]["definicoes"]["variacao_anual"]
    assert "page" not in body  # não é endpoint de lista

    item = body["data"]["serie"][0]
    assert set(item) == {
        "nu_ano_censo",
        "mat_rede",
        "n_unid",
        "n_unid_com_mat",
        "n_unid_missing",
        "share_privado_pct",
        "variacao_pct",
        "mat_rede_coberta",
        "n_mun",
        "qt_mat_privada_mg",
        "n_mun_denominador_nulo",
        "municipio_maior",
    }
    assert item["municipio_maior"] == {
        "co_municipio": MUNICIPIO,
        "no_municipio": "Belo Horizonte",
        "mat_rede": 4984.0,
    }

    unidade = body["data"]["unidades"][0]
    assert set(unidade) == {
        "co_entidade",
        "no_entidade",
        "co_municipio",
        "no_municipio",
        "qt_mat_bas",
        "is_qt_mat_bas_missing",
        "crescimento_yoy_pct",
        "share_privado_pct",
        "is_abaixo_porte",
        "rank_mat_municipio",
        "of_creche",
        "of_pre",
        "of_fund_ai",
        "of_fund_af",
        "of_med",
        "of_prof",
        "of_esp",
        "is_oferta_desconhecida",
    }
    assert unidade["of_creche"] is False
    assert unidade["of_fund_ai"] is True
    assert unidade["is_oferta_desconhecida"] is False

    etag = resposta.headers["etag"]
    assert etag

    revalidada = client.get(
        f"/v1/mantenedoras/{RAIZ}/resumo", headers={"If-None-Match": etag}
    )
    assert revalidada.status_code == 304
    assert revalidada.content == b""


def test_rota_resumo_municipal_tem_so_os_campos_do_recorte(client, repository):
    repository.rede_serie = [
        serie_municipal_row(cnpj_raiz_mantenedora=RAIZ, co_municipio=MUNICIPIO)
    ]
    repository.rede_unidades = [
        unidade_row(cnpj_raiz_mantenedora=RAIZ, co_municipio=MUNICIPIO)
    ]

    resposta = client.get(
        f"/v1/mantenedoras/{RAIZ}/resumo", params={"co_municipio": MUNICIPIO}
    )

    assert resposta.status_code == 200
    body = resposta.json()
    assert body["data"]["co_municipio"] == MUNICIPIO
    item = body["data"]["serie"][0]
    assert set(item) == {
        "nu_ano_censo",
        "mat_rede",
        "n_unid",
        "n_unid_com_mat",
        "n_unid_missing",
        "share_privado_pct",
        "variacao_pct",
        "qt_mat_privada",
        "n_escolas_privadas",
    }
    assert item["qt_mat_privada"] == 172322.0
    assert item["n_escolas_privadas"] == 819
    assert "município" in body["meta"]["definicoes"]["share_rede"]
    assert repository.calls[-1][0] == "get_rede_unidades"
    assert repository.calls[-1][1]["co_municipio"] == MUNICIPIO
    assert repository.calls[-1][1]["ano"] == 2025


def test_rota_resumo_usa_a_serie_completa_e_projeta_mat_rede_nula_como_null(
    client, repository
):
    repository.rede_serie = [
        serie_municipal_row(
            cnpj_raiz_mantenedora=RAIZ,
            co_municipio=MUNICIPIO,
            nu_ano_censo=2024,
            mat_rede=None,
            n_unid=1,
            n_unid_com_mat=0,
            n_unid_missing=1,
        )
    ]

    body = client.get(
        f"/v1/mantenedoras/{RAIZ}/resumo", params={"co_municipio": MUNICIPIO}
    ).json()

    item = body["data"]["serie"][0]
    assert item["mat_rede"] is None
    assert item["share_privado_pct"] is None
    assert item["n_unid_missing"] == 1
    assert body["data"]["unidades"] == []


@pytest.mark.parametrize("valor", ["abc", "1234567", "123456789", "0001234a"])
def test_rota_resumo_cnpj_raiz_fora_do_formato_e_422(client, repository, valor):
    resposta = client.get(f"/v1/mantenedoras/{valor}/resumo")

    assert resposta.status_code == 422
    assert resposta.json()["code"] == "PARAMETRO_INVALIDO"
    assert resposta.json()["errors"][0]["loc"] == ["path", "cnpj_raiz"]
    assert repository.chamadas_de_dados() == []


def test_rota_resumo_co_municipio_fora_de_mg_e_422(client, repository):
    resposta = client.get(
        f"/v1/mantenedoras/{RAIZ}/resumo", params={"co_municipio": "3506200"}
    )

    assert resposta.status_code == 422
    assert resposta.json()["code"] == "PARAMETRO_INVALIDO"
    assert resposta.json()["errors"][0]["loc"] == ["query", "co_municipio"]
    assert repository.chamadas_de_dados() == []


def test_rota_resumo_parametro_desconhecido_e_400(client, repository):
    resposta = client.get(f"/v1/mantenedoras/{RAIZ}/resumo", params={"foo": "1"})

    assert resposta.status_code == 400
    assert resposta.json()["code"] == "PARAMETRO_INVALIDO"
    assert "foo" in resposta.json()["detail"]
    assert repository.chamadas_de_dados() == []


def test_rota_resumo_ano_fora_do_contrato_e_404_sem_consulta(client, repository):
    """Ano válido no formato mas fora de `APP_ANOS_DISPONIVEIS` → 404, 0 consultas."""
    resposta = client.get(
        f"/v1/mantenedoras/{RAIZ}/resumo", params={"ano": 2019}
    )

    assert resposta.status_code == 404
    assert resposta.json()["code"] == "ANO_FORA_DO_CONTRATO"
    assert repository.chamadas_de_dados() == []


def test_rota_resumo_ano_fora_do_intervalo_do_contrato_e_422(client, repository):
    resposta = client.get(
        f"/v1/mantenedoras/{RAIZ}/resumo", params={"ano": 1999}
    )

    assert resposta.status_code == 422
    assert resposta.json()["code"] == "PARAMETRO_INVALIDO"
    assert repository.chamadas_de_dados() == []


@pytest.mark.parametrize("cnpj", ["99999999", "00000000"])
def test_rota_resumo_raiz_generica_ou_sem_serie_e_404_uma_chamada(
    client, repository, cnpj
):
    """Sem linha na série (inclui a raiz genérica): 404 com 1 consulta (a série)."""
    repository.rede_serie = []
    repository.rede_unidades = [unidade_row()]

    resposta = client.get(f"/v1/mantenedoras/{cnpj}/resumo")

    assert resposta.status_code == 404
    assert resposta.json()["code"] == "NAO_ENCONTRADO"
    assert repository.chamadas_de_dados() == [
        ("get_rede_serie", {"cnpj_raiz": cnpj, "co_municipio": None})
    ]


def test_rota_resumo_municipal_sem_unidade_no_municipio_e_404_uma_chamada(
    client, repository
):
    """Raiz existe em MG mas nunca teve unidade no município pedido → 404."""
    repository.rede_serie = [
        serie_municipal_row(cnpj_raiz_mantenedora=RAIZ, co_municipio="3100104")
    ]
    repository.rede_unidades = [unidade_row()]

    resposta = client.get(
        f"/v1/mantenedoras/{RAIZ}/resumo", params={"co_municipio": MUNICIPIO}
    )

    assert resposta.status_code == 404
    assert resposta.json()["code"] == "NAO_ENCONTRADO"
    assert [nome for nome, _ in repository.chamadas_de_dados()] == ["get_rede_serie"]


def test_rota_resumo_ano_sem_linha_e_200_com_serie_completa_e_unidades_vazias(
    client, repository
):
    """Ano sem unidade: 200, `unidades: []` e a série inteira (2 consultas)."""
    repository.rede_serie = [
        serie_estadual_row(nu_ano_censo=2024, mat_rede=21639),
        serie_estadual_row(nu_ano_censo=2025, mat_rede=23217),
    ]
    repository.rede_unidades = []

    resposta = client.get(
        f"/v1/mantenedoras/{RAIZ}/resumo", params={"ano": 2021}
    )

    assert resposta.status_code == 200
    body = resposta.json()
    assert body["data"]["ano_referencia"] == 2021
    assert [item["nu_ano_censo"] for item in body["data"]["serie"]] == [2024, 2025]
    assert body["data"]["unidades"] == []
    assert [nome for nome, _ in repository.chamadas_de_dados()] == [
        "get_rede_serie",
        "get_rede_unidades",
    ]
    assert repository.calls[-1][1]["ano"] == 2021


def test_rota_resumo_ano_explicito_vai_para_as_duas_consultas(client, repository):
    repository.rede_serie = [serie_estadual_row(nu_ano_censo=2024)]
    repository.rede_unidades = [
        unidade_row(nu_ano_censo=2023),
        unidade_row(nu_ano_censo=2024, co_entidade="31005347"),
    ]

    body = client.get(
        f"/v1/mantenedoras/{RAIZ}/resumo", params={"ano": 2024}
    ).json()

    assert body["data"]["ano_referencia"] == 2024
    assert body["meta"]["ano_referencia"] == 2024
    assert [item["co_entidade"] for item in body["data"]["unidades"]] == ["31005347"]
    assert repository.calls[-1][1]["ano"] == 2024


def test_rota_resumo_nao_consulta_a1_nem_a2(client, repository):
    """A tela/resumo não lê `dim_mantenedora` nem `mart_market_share`."""
    repository.mantenedoras = [{"cnpj_raiz_mantenedora": RAIZ}]
    repository.share = []
    repository.rede_serie = [serie_estadual_row()]
    repository.rede_unidades = [unidade_row()]

    resposta = client.get(f"/v1/mantenedoras/{RAIZ}/resumo")

    assert resposta.status_code == 200
    nomes = [nome for nome, _ in repository.chamadas_de_dados()]
    assert nomes == ["get_rede_serie", "get_rede_unidades"]
    assert "get_mantenedora" not in nomes
    assert "get_mantenedora_share" not in nomes


def test_rota_resumo_ano_ausente_usa_o_maior_ano_de_settings(client, repository):
    settings = Settings(
        bq_project="panorama-escola-staging",
        bq_dataset="panorama_serving",
        bq_location="us-central1",
        max_bytes_billed=256 * 1024 * 1024,
        validate_schema_on_startup=True,
        contract_version="mvp-5",
        app_anos_disponiveis="2022,2024",
    )
    from fastapi.testclient import TestClient

    from panorama_api.main import create_app

    app = create_app(settings=settings, repository=repository)
    repository.rede_serie = [serie_estadual_row(nu_ano_censo=2024)]
    repository.rede_unidades = [unidade_row()]

    with TestClient(app) as local_client:
        body = local_client.get(f"/v1/mantenedoras/{RAIZ}/resumo").json()

    assert body["data"]["ano_referencia"] == 2024
    assert repository.calls[-1][1]["ano"] == 2024


# -- índice de redes (`V7-D R3`): serviço ---------------------------------------


def test_indice_redes_ano_ausente_usa_o_maior_e_preserva_null_como_null():
    repo = FakeRepository()
    repo.redes_indice = [
        {
            "id_entidade": "03773834",
            "co_municipio": "3106200",
            "n_unidades": 42,
            "mat_entidade": 23217.0,
        },
        {
            "id_entidade": "10000273",
            "co_municipio": "3100104",
            "n_unidades": 2,
            "mat_entidade": None,
        },
    ]

    resultado = service.indice_redes(repo, _settings())

    assert resultado.ano == 2025
    assert resultado.co_municipio is None
    assert [linha.id_entidade for linha in resultado.linhas] == [
        "03773834",
        "10000273",
    ]
    # NULL continua None (o template mostra "sem dado"), nunca 0.
    assert resultado.linhas[1].mat_rede is None
    assert resultado.linhas[1].n_unid == 2
    assert resultado.linhas[0].mat_rede == 23217.0
    # Uma consulta, a do índice, com o ano do contrato e o recorte estadual.
    assert repo.chamadas_de_dados() == [
        ("get_redes_indice", {"ano": 2025, "co_municipio": None})
    ]


def test_indice_redes_repassa_ano_e_co_municipio():
    repo = FakeRepository()
    repo.redes_indice = [
        {
            "id_entidade": "03773834",
            "co_municipio": "3106200",
            "n_unidades": 7,
            "mat_entidade": 4984.0,
        }
    ]

    resultado = service.indice_redes(
        repo, _settings(), ano=2024, co_municipio="3106200"
    )

    assert resultado.ano == 2024
    assert resultado.co_municipio == "3106200"
    assert [linha.id_entidade for linha in resultado.linhas] == ["03773834"]
    assert repo.chamadas_de_dados() == [
        ("get_redes_indice", {"ano": 2024, "co_municipio": "3106200"})
    ]


def test_indice_redes_ano_fora_do_contrato_e_404_sem_consulta():
    from panorama_api.core.errors import ErrorCode, ProblemError

    repo = FakeRepository()

    with pytest.raises(ProblemError) as excinfo:
        service.indice_redes(repo, _settings(), ano=2019)

    assert excinfo.value.code is ErrorCode.ANO_FORA_DO_CONTRATO
    assert repo.chamadas_de_dados() == []


def test_indice_redes_lista_vazia_e_zero_redes_sem_erro():
    repo = FakeRepository()

    resultado = service.indice_redes(repo, _settings())

    assert resultado.linhas == []
    assert resultado.ano == 2025


def test_indice_redes_expoe_razao_social_ou_none():
    """Índice carrega a razão social da mantenedora (RFB) ou `None` (fallback web)."""
    repo = FakeRepository()
    repo.redes_indice = [
        {
            "id_entidade": "03773834",
            "co_municipio": "3106200",
            "n_unidades": 42,
            "mat_entidade": 23217.0,
            "razao_social": "SESI / DRMG",
        },
        {
            "id_entidade": "10000273",
            "co_municipio": "3100104",
            "n_unidades": 2,
            "mat_entidade": 10.0,
            "razao_social": None,
        },
    ]

    resultado = service.indice_redes(repo, _settings())

    assert [linha.razao_social for linha in resultado.linhas] == ["SESI / DRMG", None]


# -- razão social da mantenedora na RFB (`t_37270563`) -----------------------


def test_resumo_traz_razao_social_da_serie_e_null_quando_ausente():
    razao = (
        "SERVICO SOCIAL DA INDUSTRIA, DEPARTAMENTO REGIONAL DE MINAS GERAIS "
        "(SESI / DRMG)"
    )
    com = FakeRepository(
        rede_serie=[serie_estadual_row(razao_social=razao)],
        rede_unidades=[unidade_row()],
    )
    sem = FakeRepository(
        rede_serie=[serie_estadual_row(razao_social=None)],
        rede_unidades=[unidade_row()],
    )

    assert _resumo(com, cnpj_raiz=RAIZ).data.razao_social == razao
    assert _resumo(sem, cnpj_raiz=RAIZ).data.razao_social is None


def test_rota_resumo_devolve_razao_social_e_null(client, repository):
    razao = (
        "SERVICO SOCIAL DA INDUSTRIA, DEPARTAMENTO REGIONAL DE MINAS GERAIS "
        "(SESI / DRMG)"
    )
    repository.rede_serie = [serie_estadual_row(razao_social=razao)]
    repository.rede_unidades = [unidade_row()]

    body = client.get(f"/v1/mantenedoras/{RAIZ}/resumo").json()
    assert body["data"]["razao_social"] == razao

    repository.calls.clear()
    repository.rede_serie = [serie_estadual_row(razao_social=None)]
    body = client.get(f"/v1/mantenedoras/{RAIZ}/resumo?co_municipio={MUNICIPIO}").json()
    assert body["data"]["razao_social"] is None
