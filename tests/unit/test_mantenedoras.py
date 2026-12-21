"""`GET /v1/mantenedoras/{cnpj_raiz}` e `.../share` (`A1`/`A2` do plano)."""

from __future__ import annotations

import pytest

from tests.unit.conftest import mantenedora_row, share_row

RAIZ = "00012345"


def _share_rows() -> list[dict]:
    """Três linhas de share da raiz em municípios/etapas diferentes."""
    return [
        share_row(
            entidade_tipo="mantenedora",
            id_entidade=RAIZ,
            no_entidade=None,
            no_grupo="Rede CNPJ 00012345",
            razao_social="MANTENEDORA MODELO LTDA",
            n_unidades=7,
            etapa="bas",
            co_municipio="3106200",
            mat_entidade=900.0,
        ),
        share_row(
            entidade_tipo="mantenedora",
            id_entidade=RAIZ,
            no_entidade=None,
            no_grupo="Rede CNPJ 00012345",
            razao_social="MANTENEDORA MODELO LTDA",
            n_unidades=4,
            etapa="med",
            co_municipio="3106200",
            mat_entidade=300.0,
        ),
        share_row(
            entidade_tipo="mantenedora",
            id_entidade=RAIZ,
            no_entidade=None,
            no_grupo="Rede CNPJ 00012345",
            razao_social="MANTENEDORA MODELO LTDA",
            n_unidades=2,
            etapa="bas",
            co_municipio="3118304",
            mat_entidade=150.0,
        ),
    ]


# -- A1: dimensão ----------------------------------------------------------


def test_lookup_devolve_exatamente_as_seis_colunas(client, repository):
    repository.mantenedoras = [mantenedora_row()]

    response = client.get(f"/v1/mantenedoras/{RAIZ}")

    assert response.status_code == 200
    body = response.json()
    assert list(body["data"]) == [
        "cnpj_raiz_mantenedora",
        "no_grupo",
        "razao_social",
        "no_municipio_principal",
        "cnpj_completo_amostra",
        "nu_ano_ultimo_registro",
    ]
    assert body["data"] == {
        "cnpj_raiz_mantenedora": RAIZ,
        "no_grupo": "Rede CNPJ 00012345",
        "razao_social": "MANTENEDORA MODELO LTDA",
        "no_municipio_principal": "BELO HORIZONTE",
        "cnpj_completo_amostra": "00012345000190",
        "nu_ano_ultimo_registro": 2025,
    }
    assert body["meta"]["universo"] == "escolas_mg"
    assert body["meta"]["fonte"]["tabela"] == "dim_mantenedora"
    assert body["meta"]["ano_referencia"] == 2025
    # `no_grupo` não é razão social: a definição precisa dizer isso.
    assert "razão social" in body["meta"]["definicoes"]["no_grupo"]
    # `razao_social` declara a fonte (RFB) e a semântica de NULL.
    definicao = body["meta"]["definicoes"]["razao_social"]
    assert "Receita Federal" in definicao
    assert "null" in definicao


def test_lookup_raiz_sem_empresa_na_rfb_devolve_razao_social_null(client, repository):
    """Raiz sem empresa na RFB: `razao_social: null`, `no_grupo` inalterado."""
    repository.mantenedoras = [mantenedora_row(razao_social=None)]

    body = client.get(f"/v1/mantenedoras/{RAIZ}").json()

    assert body["data"]["razao_social"] is None
    assert body["data"]["no_grupo"] == "Rede CNPJ 00012345"


def test_lookup_nao_agrega_nada_da_rede(client, repository):
    """D1: nenhuma contagem/soma — a resposta é a linha da dimensão, e só."""
    repository.mantenedoras = [mantenedora_row()]
    repository.share = _share_rows()

    body = client.get(f"/v1/mantenedoras/{RAIZ}").json()

    assert set(body["data"]) == {
        "cnpj_raiz_mantenedora",
        "no_grupo",
        "razao_social",
        "no_municipio_principal",
        "cnpj_completo_amostra",
        "nu_ano_ultimo_registro",
    }
    assert "n_unidades" not in body["data"]
    assert "mat_entidade" not in body["data"]
    assert "get_mantenedora_share" not in repository.methods_called()


def test_lookup_raiz_ausente_e_404(client, repository):
    repository.mantenedoras = [mantenedora_row(cnpj_raiz_mantenedora="99999999")]

    response = client.get(f"/v1/mantenedoras/{RAIZ}")

    assert response.status_code == 404
    assert response.json()["code"] == "NAO_ENCONTRADO"


@pytest.mark.parametrize("valor", ["1234567", "123456789", "0001234a", "abcdefgh"])
def test_lookup_cnpj_raiz_fora_do_formato_e_422(client, valor):
    response = client.get(f"/v1/mantenedoras/{valor}")

    assert response.status_code == 422
    assert response.json()["code"] == "PARAMETRO_INVALIDO"
    assert response.json()["errors"][0]["loc"] == ["path", "cnpj_raiz"]


def test_lookup_rejeita_query_string(client, repository):
    repository.mantenedoras = [mantenedora_row()]

    response = client.get(f"/v1/mantenedoras/{RAIZ}", params={"fields": "no_grupo"})

    assert response.status_code == 400
    assert response.json()["code"] == "PARAMETRO_INVALIDO"
    assert "fields" in response.json()["detail"]


# -- A2: share -------------------------------------------------------------


def test_share_devolve_data_meta_e_page(client, repository):
    repository.mantenedoras = [mantenedora_row()]
    repository.share = _share_rows()

    response = client.get(
        f"/v1/mantenedoras/{RAIZ}/share", params={"ano": 2025, "etapa": "bas"}
    )

    assert response.status_code == 200
    body = response.json()
    assert body["data"]["cnpj_raiz"] == RAIZ
    item = body["data"]["items"][0]
    assert item["id_entidade"] == RAIZ
    # `no_entidade` vem do JOIN com `dim_mantenedora.no_grupo`.
    assert item["no_entidade"] == "Rede CNPJ 00012345"
    # `razao_social` vem do JOIN com `dim_mantenedora.razao_social`.
    assert item["razao_social"] == "MANTENEDORA MODELO LTDA"
    assert item["co_municipio"] == "3106200"
    assert item["nu_ano_censo"] == 2025
    assert item["etapa"] == "bas"
    assert item["n_unidades"] == 7
    assert item["mat_entidade"] == 900.0
    assert item["share_privado_pct"] == 0.8
    assert item["share_total_pct"] == 0.24
    assert item["is_abaixo_porte"] is False
    assert body["meta"]["universo"] == "escolas_ativas_mg"
    assert body["meta"]["fonte"]["tabela"] == "mart_market_share"
    assert body["meta"]["ano_referencia"] == 2025
    assert body["meta"]["etapa"] == "bas"
    assert "entidade_tipo" in body["meta"]["definicoes"]
    assert body["page"] == {"limit": 50, "offset": 0, "returned": 2, "has_more": False}


def test_share_entidade_tipo_nao_e_parametro(client, repository):
    """D3: `entidade_tipo` é literal no SQL, não parâmetro de query."""
    repository.mantenedoras = [mantenedora_row()]

    response = client.get(
        f"/v1/mantenedoras/{RAIZ}/share",
        params={"ano": 2025, "etapa": "bas", "entidade_tipo": "escola"},
    )

    assert response.status_code == 400
    assert response.json()["code"] == "PARAMETRO_INVALIDO"
    assert "get_mantenedora_share" not in repository.methods_called()


def test_share_com_co_municipio_sem_etapa(client, repository):
    repository.mantenedoras = [mantenedora_row()]
    repository.share = _share_rows()

    body = client.get(
        f"/v1/mantenedoras/{RAIZ}/share",
        params={"ano": 2025, "co_municipio": "3106200"},
    ).json()

    assert body["meta"]["etapa"] is None
    assert {item["co_municipio"] for item in body["data"]["items"]} == {"3106200"}
    assert body["page"]["returned"] == 2


def test_share_sem_ano_e_400(client, repository):
    repository.mantenedoras = [mantenedora_row()]

    response = client.get(f"/v1/mantenedoras/{RAIZ}/share", params={"etapa": "bas"})

    assert response.status_code == 400
    assert response.json()["code"] == "PARAMETRO_INVALIDO"
    assert response.json()["errors"][0]["loc"] == ["query", "ano"]


def test_share_sem_segundo_filtro_e_400(client, repository):
    repository.mantenedoras = [mantenedora_row()]

    response = client.get(f"/v1/mantenedoras/{RAIZ}/share", params={"ano": 2025})

    assert response.status_code == 400
    assert response.json()["code"] == "PARAMETRO_INVALIDO"
    assert "get_mantenedora_share" not in repository.methods_called()


def test_share_etapa_invalida_e_422(client, repository):
    repository.mantenedoras = [mantenedora_row()]

    response = client.get(
        f"/v1/mantenedoras/{RAIZ}/share", params={"ano": 2025, "etapa": "superior"}
    )

    assert response.status_code == 422
    assert response.json()["errors"][0]["loc"] == ["query", "etapa"]


def test_share_cnpj_raiz_fora_do_formato_e_422(client):
    response = client.get(
        "/v1/mantenedoras/1234567/share", params={"ano": 2025, "etapa": "bas"}
    )

    assert response.status_code == 422
    assert response.json()["errors"][0]["loc"] == ["path", "cnpj_raiz"]


def test_share_raiz_inexistente_e_404(client, repository):
    repository.mantenedoras = []
    repository.share = _share_rows()

    response = client.get(
        f"/v1/mantenedoras/{RAIZ}/share", params={"ano": 2025, "etapa": "bas"}
    )

    assert response.status_code == 404
    assert response.json()["code"] == "NAO_ENCONTRADO"
    assert "get_mantenedora_share" not in repository.methods_called()


def test_share_raiz_existente_sem_linha_no_recorte_e_200_vazio(client, repository):
    """D7: ausência de linha no recorte ≠ zero — 200 com `items: []`."""
    repository.mantenedoras = [mantenedora_row()]
    repository.share = _share_rows()

    response = client.get(
        f"/v1/mantenedoras/{RAIZ}/share", params={"ano": 2020, "etapa": "bas"}
    )

    assert response.status_code == 200
    body = response.json()
    assert body["data"]["items"] == []
    assert body["page"] == {"limit": 50, "offset": 0, "returned": 0, "has_more": False}


def test_share_has_more_vem_de_limit_mais_um(client, repository):
    repository.mantenedoras = [mantenedora_row()]
    repository.share = _share_rows()

    body = client.get(
        f"/v1/mantenedoras/{RAIZ}/share",
        params={"ano": 2025, "etapa": "bas", "limit": 1},
    ).json()

    assert body["page"] == {"limit": 1, "offset": 0, "returned": 1, "has_more": True}
    assert len(body["data"]["items"]) == 1

    ultima = client.get(
        f"/v1/mantenedoras/{RAIZ}/share",
        params={"ano": 2025, "etapa": "bas", "limit": 2, "offset": 1},
    ).json()
    assert ultima["page"] == {
        "limit": 2,
        "offset": 1,
        "returned": 1,
        "has_more": False,
    }


def test_share_ordenacao_estavel_entre_offsets(client, repository):
    repository.mantenedoras = [mantenedora_row()]
    repository.share = _share_rows()

    def pagina(offset: int, limit: int = 2) -> list[dict]:
        return client.get(
            f"/v1/mantenedoras/{RAIZ}/share",
            params={"ano": 2025, "etapa": "bas", "limit": limit, "offset": offset},
        ).json()["data"]["items"]

    primeira = pagina(0)
    segunda = pagina(1, limit=1)

    # Ordem: etapa ASC, co_municipio ASC — 3106200 antes de 3118304.
    assert [item["co_municipio"] for item in primeira] == ["3106200", "3118304"]
    # Offset 1 é exatamente a segunda linha da página anterior (sem repetição).
    assert segunda == [primeira[1]]
    # Repetir a chamada devolve o mesmo recorte (determinístico).
    assert pagina(0) == primeira


def test_share_limite_e_offset_tem_teto(client, repository):
    repository.mantenedoras = [mantenedora_row()]

    assert (
        client.get(
            f"/v1/mantenedoras/{RAIZ}/share",
            params={"ano": 2025, "etapa": "bas", "limit": 201},
        ).status_code
        == 422
    )
    assert (
        client.get(
            f"/v1/mantenedoras/{RAIZ}/share",
            params={"ano": 2025, "etapa": "bas", "offset": 1001},
        ).status_code
        == 422
    )


def test_share_aviso_is_abaixo_porte(client, repository):
    repository.mantenedoras = [mantenedora_row()]
    repository.share = [
        share_row(
            entidade_tipo="mantenedora",
            id_entidade=RAIZ,
            no_entidade=None,
            no_grupo="Rede CNPJ 00012345",
            is_abaixo_porte=True,
        )
    ]

    body = client.get(
        f"/v1/mantenedoras/{RAIZ}/share", params={"ano": 2025, "etapa": "bas"}
    ).json()

    assert body["meta"]["avisos"] == ["IS_ABAIXO_PORTE"]


def test_share_item_sem_empresa_na_rfb_traz_razao_social_null(client, repository):
    """Raiz sem empresa na RFB: `razao_social: null`, `no_entidade` (no_grupo) mantido."""
    repository.mantenedoras = [mantenedora_row(razao_social=None)]
    repository.share = [
        share_row(
            entidade_tipo="mantenedora",
            id_entidade=RAIZ,
            no_entidade=None,
            no_grupo="Rede CNPJ 00012345",
            razao_social=None,
        )
    ]

    item = client.get(
        f"/v1/mantenedoras/{RAIZ}/share", params={"ano": 2025, "etapa": "bas"}
    ).json()["data"]["items"][0]

    assert item["razao_social"] is None
    assert item["no_entidade"] == "Rede CNPJ 00012345"
