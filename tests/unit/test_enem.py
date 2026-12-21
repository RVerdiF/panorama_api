"""`GET /v1/schools/{co_entidade}/enem` — resultado do ENEM por escola (2024–2025).

Fonte única: `mart_escola_resultado` (grão `co_entidade × nu_ano_censo`). Lista
plana ordenada por `nu_ano_censo` ASC **sem cálculo**: as 5 médias de área
chegam como o mart publicou (sem média geral composta e sem arredondamento), o
piso N ≥ 10 e as flags vêm do mart e a API repassa (`NULL` nunca vira `0`).
Escola fora do universo do mart → 404 `NAO_ENCONTRADO` (decisão 3 do card).
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from panorama_api.core.errors import UpstreamUnavailable
from panorama_api.core.startup import SchemaValidationError
from panorama_api.main import create_app
from panorama_api.repositories import queries
from panorama_api.repositories.expected_schema import EXPECTED_COLUMNS
from panorama_api.schemas.enem import EnemItem
from panorama_api.services.schools import ENEM_DEFINICOES, UNIVERSO_ENEM_DETALHE
from tests.unit.conftest import FakeRepository, enem_row, full_schema, school_row

URL = "/v1/schools/31000001/enem"

#: As 18 colunas de `mart_escola_resultado` expostas pela rota (nomes do serving).
_CAMPOS_ENEM = set(EXPECTED_COLUMNS["mart_escola_resultado"])


def _dois_anos(**overrides_2025):
    return [
        enem_row(
            nu_ano_censo=2024,
            qt_participantes=74,
            qt_nota_cn=74,
            qt_nota_ch=74,
            qt_nota_lc=74,
            qt_nota_mt=74,
            qt_nota_redacao=74,
            media_cn=636.818918918919,
            media_ch=670.8621621621622,
            media_lc=624.318918918919,
            media_mt=794.118918918919,
            media_redacao=914.8648648648649,
        ),
        enem_row(nu_ano_censo=2025, **overrides_2025),
    ]


def test_lista_plana_ordenada_por_ano_asc_no_envelope_contrato(client, repository):
    repository.enem = _dois_anos()

    response = client.get(URL)

    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"data", "meta"}  # lista plana: sem `page`
    assert isinstance(body["data"], list) and len(body["data"]) == 2
    assert [item["nu_ano_censo"] for item in body["data"]] == [2024, 2025]
    assert set(body["data"][0]) == _CAMPOS_ENEM
    # identificação de cada linha (escola × ano) vem no próprio item
    assert body["data"][0]["co_entidade"] == "31000001"
    assert body["data"][0]["no_entidade"] == "ESCOLA MODELO"
    assert body["data"][0]["sg_uf"] == "MG"
    assert body["data"][0]["co_municipio"] == "3106200"


def test_meta_traz_tabela_universo_fonte_e_definicoes(client, repository):
    repository.enem = _dois_anos()

    meta = client.get(URL).json()["meta"]

    assert meta["contract"] == "serving-marts"
    assert meta["contract_version"] == "mvp-5"
    assert meta["ano_referencia"] == 2025  # ano mais recente da resposta
    assert meta["etapa"] == "bas"
    assert meta["universo"] == "escolas_privadas_ativas_em_mg"
    assert meta["fonte"] == {
        "orgao": "INEP",
        "base": "microdados do ENEM",
        "tabela": "mart_escola_resultado",
    }
    assert meta["avisos"] == []
    assert meta["cobertura"] is None
    assert meta["definicoes"] == ENEM_DEFINICOES
    assert set(ENEM_DEFINICOES) == {
        "piso_n_minimo",
        "participante_nao_matriculado",
        "ausencia_nao_e_zero",
        "cobertura",
        "media_por_area",
    }
    # piso N ≥ 10 aparece na definição; participante ≠ matriculado também
    assert "10" in ENEM_DEFINICOES["piso_n_minimo"]
    assert "Participante ≠ aluno matriculado" in ENEM_DEFINICOES[
        "participante_nao_matriculado"
    ]
    assert "2024 e 2025" in ENEM_DEFINICOES["cobertura"]


def test_ano_referencia_e_o_ano_mais_recente_mesmo_com_apenas_um_ano(
    client, repository
):
    repository.enem = [enem_row(nu_ano_censo=2025)]

    body = client.get(URL).json()

    assert [item["nu_ano_censo"] for item in body["data"]] == [2025]
    assert body["meta"]["ano_referencia"] == 2025


def test_campos_do_mart_chegam_sem_transformacao(client, repository):
    """Médias com a precisão do mart: nada de média geral e nada de

    arredondamento; `qt_nota_*` e flags vêm com os valores publicados.
    """
    repository.enem = _dois_anos()

    data = client.get(URL).json()["data"]

    primeiro = data[0]
    assert primeiro["media_cn"] == 636.818918918919
    assert primeiro["media_redacao"] == 914.8648648648649
    assert primeiro["qt_nota_cn"] == 74
    assert primeiro["is_sem_participante_enem"] is False
    assert primeiro["is_abaixo_n_minimo"] is False
    # sem média geral composta: só as 5 áreas publicadas
    assert not any("media_geral" in chave for chave in primeiro)
    assert set(primeiro) == _CAMPOS_ENEM
    # a rota não calcula: os floats saem exatamente como entraram
    assert data[1]["media_mt"] == 815.5867647058824


def test_flag_sem_participante_preserva_zero_observado_e_medias_nulas(
    client, repository
):
    """`is_sem_participante_enem=true`: participante 0 é zero observado,

    médias `null` — nunca nota zero.
    """
    repository.enem = [
        enem_row(
            nu_ano_censo=2025,
            qt_participantes=0,
            is_sem_participante_enem=True,
            is_abaixo_n_minimo=True,
            qt_nota_cn=0,
            qt_nota_ch=0,
            qt_nota_lc=0,
            qt_nota_mt=0,
            qt_nota_redacao=0,
            media_cn=None,
            media_ch=None,
            media_lc=None,
            media_mt=None,
            media_redacao=None,
        )
    ]

    item = client.get(URL).json()["data"][0]

    assert item["qt_participantes"] == 0
    assert item["is_sem_participante_enem"] is True
    for campo in ("media_cn", "media_ch", "media_lc", "media_mt", "media_redacao"):
        assert item[campo] is None, campo


def test_flag_abaixo_do_piso_preserva_n_e_medias_nulas(client, repository):
    """`is_abaixo_n_minimo=true` (N < 10): linha aparece com o N e médias null."""
    repository.enem = [
        enem_row(
            nu_ano_censo=2025,
            qt_participantes=7,
            is_abaixo_n_minimo=True,
            qt_nota_cn=0,
            qt_nota_ch=0,
            qt_nota_lc=0,
            qt_nota_mt=0,
            qt_nota_redacao=0,
            media_cn=None,
            media_ch=None,
            media_lc=None,
            media_mt=None,
            media_redacao=None,
        )
    ]

    body = client.get(URL).json()

    assert len(body["data"]) == 1
    item = body["data"][0]
    assert item["qt_participantes"] == 7
    assert item["is_abaixo_n_minimo"] is True
    assert item["media_cn"] is None
    assert item["media_ch"] is None
    assert item["media_lc"] is None
    assert item["media_mt"] is None
    assert item["media_redacao"] is None


def test_null_preservado_nunca_vira_zero(client, repository):
    """Área sem piso de 10 notas: média `null` mesmo com N total ≥ 10 (R2)."""
    repository.enem = [
        enem_row(
            nu_ano_censo=2025,
            qt_participantes=21,
            qt_nota_cn=20,
            qt_nota_ch=21,
            qt_nota_lc=21,
            qt_nota_mt=20,
            qt_nota_redacao=21,
            media_cn=None,  # N de notas da área < 10 nunca; aqui simulado ausente
            media_ch=605.0333333333333,
            media_lc=609.352380952381,
            media_mt=None,
            media_redacao=741.9047619047619,
        )
    ]

    item = client.get(URL).json()["data"][0]

    assert item["media_cn"] is None
    assert item["media_mt"] is None
    assert item["media_ch"] == 605.0333333333333
    assert item["media_lc"] == 609.352380952381
    assert item["media_redacao"] == 741.9047619047619
    assert item["qt_nota_cn"] == 20


def test_schema_openapi_expoe_so_as_18_colunas_da_mart(client):
    schema = client.get("/openapi.json").json()
    props = schema["components"]["schemas"]["EnemItem"]["properties"]

    assert set(props) == _CAMPOS_ENEM
    assert set(EnemItem.model_fields) == _CAMPOS_ENEM
    assert len(_CAMPOS_ENEM) == 18
    operacao = schema["paths"]["/v1/schools/{co_entidade}/enem"]["get"]
    texto = f"{operacao['summary']} {operacao['description']}"
    assert "sem média geral" in texto.lower() or "média geral" in texto.lower()
    assert "N ≥ 10" in texto


def test_escola_inexistente_e_404(client, repository):
    response = client.get(URL)

    assert response.status_code == 404
    body = response.json()
    assert body["code"] == "NAO_ENCONTRADO"
    assert body["type"] == "https://api.panorama/erros/nao-encontrado"
    assert "não encontrada" in body["detail"]
    assert "data" not in body


def test_escola_publica_e_404_com_universo(client, repository):
    repository.schools = [school_row(tp_dependencia="3")]

    response = client.get(URL)

    assert response.status_code == 404
    body = response.json()
    assert body["code"] == "NAO_ENCONTRADO"
    assert "universo do ENEM" in body["detail"]
    assert UNIVERSO_ENEM_DETALHE in body["detail"]
    assert "data" not in body


def test_escola_inativa_e_404_com_universo(client, repository):
    repository.schools = [school_row(tp_dependencia="4", tp_situacao_funcionamento="2")]

    response = client.get(URL)

    assert response.status_code == 404
    assert response.json()["code"] == "NAO_ENCONTRADO"
    assert "universo do ENEM" in response.json()["detail"]


def test_escola_sem_ensino_medio_e_404_com_universo(client, repository):
    repository.schools = [school_row(of_med=0)]

    response = client.get(URL)

    assert response.status_code == 404
    assert response.json()["code"] == "NAO_ENCONTRADO"
    assert "universo do ENEM" in response.json()["detail"]


def test_escola_com_oferta_de_em_desconhecida_e_404_com_universo(client, repository):
    """`of_med` é tri-estado: só `1` prova a oferta; `null` cai fora do universo."""
    repository.schools = [school_row(of_med=None)]

    response = client.get(URL)

    assert response.status_code == 404
    assert response.json()["code"] == "NAO_ENCONTRADO"
    assert "universo do ENEM" in response.json()["detail"]


def test_privada_ativa_com_em_sem_linha_na_mart_e_404(client, repository):
    """Universo sem resultado publicado: 404 explícito, nunca 200 com zeros."""
    repository.schools = [school_row()]  # privada ativa, of_med=1

    response = client.get(URL)

    assert response.status_code == 404
    body = response.json()
    assert body["code"] == "NAO_ENCONTRADO"
    assert "não tem resultado do ENEM publicado" in body["detail"]
    assert "data" not in body


def test_co_entidade_invalida_e_422(client):
    response = client.get("/v1/schools/abc/enem")

    assert response.status_code == 422
    body = response.json()
    assert body["code"] == "PARAMETRO_INVALIDO"
    assert body["errors"][0]["loc"] == ["path", "co_entidade"]


def test_parametro_fora_da_allowlist_e_400(client, repository):
    """`ano`, `limit`, `uf`... não existem nesta rota."""
    repository.enem = _dois_anos()

    for query in ({"ano": "2024"}, {"limit": "10"}, {"uf": "SP"}, {"order": "ano"}):
        response = client.get(URL, params=query)

        assert response.status_code == 400, query
        assert response.json()["code"] == "PARAMETRO_INVALIDO"


def test_fonte_indisponivel_e_503(client, repository):
    repository.errors["get_school_enem"] = UpstreamUnavailable("timeout")

    response = client.get(URL)

    assert response.status_code == 503
    body = response.json()
    assert body["code"] == "FONTE_INDISPONIVEL"
    assert "timeout" not in body["detail"]
    assert "data" not in body


def test_resposta_e_cacheavel(client, repository):
    repository.enem = _dois_anos()

    response = client.get(URL)

    assert response.status_code == 200
    assert response.headers["cache-control"].startswith("public, max-age=86400")
    assert "etag" in {name.lower() for name in response.headers}


def test_consulta_e_allowlist_sem_calculo_e_so_com_o_parametro_da_escola():
    sql, params = queries.school_enem(
        lambda table: f"`proj.dset.{table}`", co_entidade="31000001"
    )

    assert "FROM `proj.dset.mart_escola_resultado`" in sql
    assert "WHERE co_entidade = @co_entidade AND sg_uf = 'MG'" in sql
    assert "ORDER BY nu_ano_censo ASC" in sql
    assert [(name, type_) for name, type_, _ in params] == [("co_entidade", "STRING")]
    # pass-through: nenhuma agregação, nenhum COUNT, nenhum COALESCE, nenhum
    # arredondamento e nenhuma média composta
    for proibido in ("COUNT(", "SUM(", "AVG(", "GROUP BY", "COALESCE", "ROUND("):
        assert proibido not in sql.upper()
    # projeta exatamente as 18 colunas do schema esperado
    selecionadas = sql.split("FROM", 1)[0].removeprefix("SELECT").strip().split(", ")
    assert set(selecionadas) == _CAMPOS_ENEM
    assert len(selecionadas) == 18


def test_consulta_do_enem_tambem_esta_no_builder_de_producao_do_dry_run():
    """O `dry_run_templates.py` mede a consulta real do endpoint."""
    from scripts.dry_run_templates import ORCAMENTOS, production_queries

    consultas = production_queries("p", "d")
    assert "school_enem" in consultas
    sql, _ = consultas["school_enem"]
    assert "mart_escola_resultado" in sql
    assert ("school_enem",) in {consultas_ for consultas_, _, _ in ORCAMENTOS}


def test_startup_exige_a_tabela_nova_do_mvp6(settings):
    """Fail-closed: `mart_escola_resultado` ausente no serving derruba o boot."""
    schema = full_schema()
    del schema["mart_escola_resultado"]
    app = create_app(settings=settings, repository=FakeRepository(schema=schema))

    with pytest.raises(SchemaValidationError) as excinfo:
        with TestClient(app):
            pass

    assert "mart_escola_resultado" in str(excinfo.value)
