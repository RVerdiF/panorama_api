"""Painel "Detalhe cadastral" da ficha (card V9-E5 `t_17f925e0`).

Cobre o HTML renderizado de verdade (``TestClient`` + ``FakeRepository``, sem
rede/BigQuery) contra os critérios binários do card:

* ordem: ``#cadastro`` depois de ``#localizacao`` e antes do ranking, com 10
  ``<h2>`` na ordem do protótipo (inclui ``Detalhe cadastral`` e
  ``Espaço reservado — ENEM e POF``);
* markup literal do protótipo 15/12 (``panorama-escola-escola.html:213-222``):
  ``section#cadastro``, ``#titulo-cadastro``, ``p.painel__nota``,
  ``div#cadastro-conteudo.grupos-oferta.grupos-oferta--duas``, 5 grupos
  ``div.grupo-oferta``, ``p.grupo-oferta__titulo`` + ``<small>``, ``<dl>``,
  29 linhas ``<div><dt>…</dt><dd class="cad-dd">…</dd></div>`` e
  ``div.nota-metodo`` da auditoria;
* as 31 colunas de resposta de ``dim_escola`` presentes (por grupo) e
  ``no_escola_busca`` fora das linhas (só citado na nota de auditoria);
* CNPJ de 14 dígitos → ``00.000.000/0000-00``; inválido sai cru; ``null``/``""``
  → ``não informado`` (nunca "sem mantenedora"); booleanos tri-estado
  ``sim``/``não``/``desconhecido``;
* códigos INEP com rótulo completo (dependência, categoria, localização,
  localização diferenciada ``0`` → ``Não se aplica``, situação); ausente não é
  deduzido;
* 9 ``span.oferta[data-estado]`` com ``Sim``/``Não``/``Desconhecido``;
* consultas: ``detalhe_escola`` chama ``get_school_detail`` 1×; privada ativa =
  7 leituras; pública/inativa = 5; ``get_school`` proibido;
* 404 do detalhe → nota "sem dado" localizada, página 200; 503 → página 503;
  304 sem consulta;
* subnav com ``Cadastro`` → ``#cadastro``; HTML ≤ 51.200 B, sem ``style=``,
  sem ``None``/``nan``.
"""

from __future__ import annotations

import html as html_std
import re

import pytest
from fastapi import FastAPI
from starlette.requests import Request

from panorama_api.core.errors import UpstreamUnavailable
from panorama_api.web import dados
from tests.unit.conftest import (
    competidor_row,
    enem_row,
    evolution_row,
    history_row,
    indicator_row,
    location_row,
    school_row,
)

ESCOLA = "/app/escolas/31000001"

H2_NA_ORDEM = [
    "Série de matrículas",
    "Oferta por etapa",
    "Posição no município",
    "Rendimento",
    "Eficiência por etapa",
    "Mudanças ao longo do tempo",
    "Localização",
    "Detalhe cadastral",
    "Resultado no ENEM",
    "Ranking municipal por matrícula",
]

#: As 31 colunas de resposta de `dim_escola`, por grupo do painel (o
#: `no_escola_busca` é filtro interno da busca e fica fora).
COLUNAS_POR_GRUPO = {
    "Identificação": (
        "co_entidade",
        "no_entidade",
        "sg_uf",
        "co_uf",
        "no_municipio",
        "co_municipio",
        "co_distrito",
    ),
    "Cadastro": (
        "tp_dependencia",
        "tp_categoria_escola_privada",
        "tp_localizacao",
        "tp_localizacao_diferenciada",
        "tp_situacao_funcionamento",
    ),
    "Mantenedora e CNPJ": (
        "nu_cnpj_escola_privada",
        "cnpj_completo_mantenedora",
        "cnpj_raiz_mantenedora",
        "is_cnpj_generic",
        "is_cnpj_mantenedora_missing",
    ),
    "Série e oferta": (
        "nu_ano_ultimo_registro",
        "ano_primeiro_registro",
        "ano_ultimo_registro",
        "n_anos_serie",
        "is_oferta_desconhecida",
    ),
    "Oferta — flags of_*": (
        "of_bas",
        "of_creche",
        "of_pre",
        "of_fund_ai",
        "of_fund_af",
        "of_med",
        "of_prof",
        "of_eja",
        "of_esp",
    ),
}
COLUNAS_31 = tuple(col for cols in COLUNAS_POR_GRUPO.values() for col in cols)

TITULOS_GRUPOS = [
    ("Identificação", "colunas de dim_escola"),
    ("Cadastro", "códigos INEP preservados"),
    ("Mantenedora e CNPJ", "null ≡ não informado"),
    ("Série e oferta", "resumo da série e flags of_*"),
    ("Oferta — flags of_*", "mesmos valores do bloco Oferta por etapa"),
]

SEM_NOME_NAO_INFORMADO = '<span class="sem-dado">não informado</span>'


def _html(response, status: int = 200) -> str:
    assert response.status_code == status, response.text[:600]
    assert response.headers["content-type"].startswith("text/html")
    return response.text


def _leituras(repository) -> list[str]:
    return [
        nome
        for nome in repository.methods_called()
        if nome not in ("get_table_columns", "get_meta_publicacao")
    ]


def _secao(html: str) -> str:
    inicio = html.index('<section class="painel" id="cadastro"')
    return html[inicio : html.index("</section>", inicio)]


def _linhas_dl(secao: str) -> list[tuple[str, str]]:
    """`(dt, dd)` das 29 linhas do painel (com o HTML interno)."""
    return re.findall(
        r'<div><dt>(.*?)</dt><dd class="cad-dd">(.*?)</dd></div>',
        secao,
        flags=re.S,
    )


def _texto(fragmento: str) -> str:
    return html_std.unescape(re.sub(r"<[^>]+>", "", fragmento)).strip()


def _valores(secao: str) -> dict[str, str]:
    return {_texto(dt): dd for dt, dd in _linhas_dl(secao)}


def _dd(secao: str, rotulo: str) -> str:
    valores = _valores(secao)
    assert rotulo in valores, f"linha ausente no painel: {rotulo!r}"
    return valores[rotulo]


def _detalhe(**overrides):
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


def _ficha(
    client,
    repository,
    *,
    detalhe=None,
    dependencia: str = "4",
    situacao: str = "1",
    **detalhe_overrides,
) -> str:
    row = detalhe if detalhe is not None else _detalhe(**detalhe_overrides)
    repository.schools = [row]
    repository.history = [
        history_row(
            nu_ano_censo=2025,
            tp_dependencia=dependencia,
            tp_situacao_funcionamento=situacao,
        )
    ]
    repository.evolution = [evolution_row()]
    if dependencia == "4" and situacao == "1":
        repository.indicators = [indicator_row()]
        repository.competidores = [competidor_row()]
        repository.enem = [enem_row(nu_ano_censo=ano) for ano in (2024, 2025)]
    repository.locations = [location_row()]
    return _html(client.get(ESCOLA))


def _request(app: FastAPI) -> Request:
    return Request(
        {
            "type": "http",
            "app": app,
            "method": "GET",
            "scheme": "http",
            "path": "/app/",
            "root_path": "",
            "query_string": b"",
            "headers": [],
            "server": ("testserver", 80),
            "client": ("testclient", 50000),
        }
    )


# -- ordem e markup literal ----------------------------------------------------


def test_cadastro_vem_depois_de_localizacao_e_antes_do_ranking(client, repository):
    html = _ficha(client, repository)

    posicoes = {
        chave: html.index(f'id="{chave}"')
        for chave in ("mudancas", "localizacao", "cadastro", "titulo-ranking")
    }
    assert (
        posicoes["mudancas"]
        < posicoes["localizacao"]
        < posicoes["cadastro"]
        < posicoes["titulo-ranking"]
    )

    h2 = [
        _texto(texto)
        for texto in re.findall(r"<h2[^>]*>(.*?)</h2>", html, flags=re.S)
    ]
    assert h2 == H2_NA_ORDEM


def test_markup_literal_do_prototipo(client, repository):
    secao = _secao(_ficha(client, repository))

    assert 'id="cadastro" aria-labelledby="titulo-cadastro"' in secao
    assert '<h2 id="titulo-cadastro">Detalhe cadastral</h2>' in secao
    assert (
        '<p class="painel__nota">As 31 colunas de <code>dim_escola</code> que a '
        "API detalha, agrupadas por leitura. O que já aparece em outro bloco "
        "continua lá; aqui ficam os campos que faltavam (CNPJ, distrito, "
        "localização diferenciada e os códigos INEP).</p>"
    ) in secao
    assert (
        '<div class="grupos-oferta grupos-oferta--duas" id="cadastro-conteudo">'
        in secao
    )
    assert secao.count('<div class="grupo-oferta">') == 5
    assert secao.count('<p class="grupo-oferta__titulo">') == 5
    for titulo, nota in TITULOS_GRUPOS:
        assert (
            f'<p class="grupo-oferta__titulo">{titulo} <small>{nota}</small></p>'
        ) in secao
    assert secao.count("<dl>") == 5
    assert len(_linhas_dl(secao)) == 29
    assert secao.count('<dd class="cad-dd">') == 29

    assert '<div class="nota-metodo">' in secao
    assert "<strong>Auditoria:</strong>" in secao
    assert "os nove flags <code>of_*</code> repetem o bloco Oferta por etapa" in secao
    assert "<code>no_escola_busca</code> não é campo de resposta" in secao
    assert "<code>notas/auditoria-dim-escola.md</code>" in secao


# -- as 31 colunas ------------------------------------------------------------


def test_as_31_colunas_estao_no_html_por_grupo_e_no_escola_busca_fora(client, repository):
    secao = _secao(_ficha(client, repository))
    linhas = _linhas_dl(secao)
    # 5 + 5 + 5 + 5 + 9 linhas = 29 linhas; Identificação combina 2 pares.
    assert len(linhas) == 29
    assert len(COLUNAS_31) == 31

    dts = [_texto(dt) for dt, _dd_html in linhas]
    dts_por_grupo = {
        "Identificação": dts[0:5],
        "Cadastro": dts[5:10],
        "Mantenedora e CNPJ": dts[10:15],
        "Série e oferta": dts[15:20],
        "Oferta — flags of_*": dts[20:29],
    }
    # Todos os `dt` do bloco, juntos: cada coluna aparece exatamente uma vez
    # (na combinação `sg_uf · co_uf` e `no_municipio · co_municipio` as duas
    # colunas aparecem na mesma linha, como no protótipo).
    todos_dts = "\n".join(dts)
    for coluna in COLUNAS_31:
        achados = re.findall(
            rf"(?<![a-z_]){re.escape(coluna)}(?![a-z_])", todos_dts
        )
        assert len(achados) == 1, (coluna, achados)
    for grupo, colunas in COLUNAS_POR_GRUPO.items():
        texto_grupo = "\n".join(dts_por_grupo[grupo])
        for coluna in colunas:
            assert coluna in texto_grupo, (grupo, coluna)

    # `no_escola_busca` é filtro interno da busca: fora das linhas do painel,
    # só citado na nota de auditoria.
    assert "no_escola_busca" not in todos_dts
    assert "(no_escola_busca)" not in secao

    # A linha combinada mostra o par no formato do protótipo.
    valores = _valores(secao)
    assert valores["UF (sg_uf · co_uf)"] == "MG · 31"
    assert valores["Município (no_municipio · co_municipio)"] == "BELO HORIZONTE · 3106200"
    assert valores["Código INEP (co_entidade)"] == "31000001"


# -- CNPJ, null e booleanos ----------------------------------------------------


def test_cnpj_de_14_digitos_e_formatado_e_invalido_sai_cru(client, repository):
    secao = _secao(
        _ficha(
            client,
            repository,
            nu_cnpj_escola_privada="16518821000740",
            cnpj_completo_mantenedora="16.518.821/0001-54",
            cnpj_raiz_mantenedora="00012345",
        )
    )

    assert _texto(_dd(secao, "CNPJ da escola (nu_cnpj_escola_privada)")) == (
        "16.518.821/0007-40"
    )
    assert _texto(
        _dd(secao, "CNPJ completo da mantenedora (cnpj_completo_mantenedora)")
    ) == "16.518.821/0001-54"
    assert _texto(_dd(secao, "CNPJ raiz da mantenedora (cnpj_raiz_mantenedora)")) == (
        "00012345"
    )


def test_cnpj_invalido_sai_cru_sem_inventar(client, repository):
    secao = _secao(_ficha(client, repository, nu_cnpj_escola_privada="123.456"))

    assert _texto(_dd(secao, "CNPJ da escola (nu_cnpj_escola_privada)")) == "123.456"


def test_cnpj_nulo_e_vazio_viram_nao_informado_nunca_sem_mantenedora(
    client, repository
):
    secao = _secao(
        _ficha(
            client,
            repository,
            nu_cnpj_escola_privada=None,
            cnpj_completo_mantenedora="",
            cnpj_raiz_mantenedora=None,
            is_cnpj_mantenedora_missing=True,
            is_cnpj_generic=None,
        )
    )

    assert _dd(secao, "CNPJ da escola (nu_cnpj_escola_privada)") == SEM_NOME_NAO_INFORMADO
    assert (
        _dd(secao, "CNPJ completo da mantenedora (cnpj_completo_mantenedora)")
        == SEM_NOME_NAO_INFORMADO
    )
    assert _dd(secao, "CNPJ raiz da mantenedora (cnpj_raiz_mantenedora)") == (
        SEM_NOME_NAO_INFORMADO
    )
    assert _texto(_dd(secao, "CNPJ da mantenedora ausente (is_cnpj_mantenedora_missing)")) == "sim"
    assert _texto(_dd(secao, "CNPJ genérico (is_cnpj_generic)")) == "desconhecido"
    assert "sem mantenedora" not in secao.lower()


@pytest.mark.parametrize(
    ("valor", "esperado"),
    [(True, "sim"), (False, "não"), (None, "desconhecido")],
)
def test_booleanos_do_cadastro_sao_tri_estado(client, repository, valor, esperado):
    secao = _secao(
        _ficha(
            client,
            repository,
            is_cnpj_generic=valor,
            is_cnpj_mantenedora_missing=valor,
            is_oferta_desconhecida=valor,
        )
    )

    assert _texto(_dd(secao, "CNPJ genérico (is_cnpj_generic)")) == esperado
    assert _texto(
        _dd(secao, "CNPJ da mantenedora ausente (is_cnpj_mantenedora_missing)")
    ) == esperado
    assert _texto(_dd(secao, "Oferta desconhecida (is_oferta_desconhecida)")) == esperado


# -- códigos INEP --------------------------------------------------------------


@pytest.mark.parametrize(
    ("codigo", "esperado"),
    [
        ("1", "1 — Federal"),
        ("2", "2 — Estadual"),
        ("3", "3 — Municipal"),
        ("4", "4 — Privada"),
    ],
)
def test_codigo_de_dependencia_com_rotulo_completo(client, repository, codigo, esperado):
    secao = _secao(
        _ficha(client, repository, dependencia=codigo, tp_dependencia=codigo)
    )

    assert _texto(_dd(secao, "Dependência (tp_dependencia)")) == esperado


@pytest.mark.parametrize(
    ("codigo", "esperado"),
    [
        ("1", "1 — Em atividade"),
        ("2", "2 — Paralisada"),
        ("3", "3 — Extinta"),
        ("4", "4 — Extinta no ano anterior"),
    ],
)
def test_codigo_de_situacao_com_rotulo_completo(client, repository, codigo, esperado):
    secao = _secao(
        _ficha(
            client,
            repository,
            situacao=codigo,
            tp_situacao_funcionamento=codigo,
        )
    )

    assert _texto(_dd(secao, "Situação (tp_situacao_funcionamento)")) == esperado


@pytest.mark.parametrize(
    ("campo", "rotulo", "codigo", "esperado"),
    [
        ("tp_categoria_escola_privada", "Categoria privada (tp_categoria_escola_privada)", "1", "1 — Particular"),
        ("tp_categoria_escola_privada", "Categoria privada (tp_categoria_escola_privada)", "2", "2 — Comunitária"),
        ("tp_categoria_escola_privada", "Categoria privada (tp_categoria_escola_privada)", "3", "3 — Confessional"),
        ("tp_categoria_escola_privada", "Categoria privada (tp_categoria_escola_privada)", "4", "4 — Filantrópica"),
        ("tp_localizacao", "Localização (tp_localizacao)", "1", "1 — Urbana"),
        ("tp_localizacao", "Localização (tp_localizacao)", "2", "2 — Rural"),
        ("tp_localizacao_diferenciada", "Localização diferenciada (tp_localizacao_diferenciada)", "0", "0 — Não se aplica"),
        ("tp_localizacao_diferenciada", "Localização diferenciada (tp_localizacao_diferenciada)", "2", "2"),
    ],
)
def test_codigos_inep_do_cadastro(
    client, repository, campo, rotulo, codigo, esperado
):
    secao = _secao(_ficha(client, repository, **{campo: codigo}))

    assert _texto(_dd(secao, rotulo)) == esperado


def test_codigo_ausente_nao_e_classificado_por_deducao(client, repository):
    secao = _secao(
        _ficha(
            client,
            repository,
            tp_dependencia=None,
            tp_categoria_escola_privada=None,
            tp_localizacao=None,
            tp_localizacao_diferenciada=None,
            tp_situacao_funcionamento=None,
        )
    )

    for rotulo in (
        "Dependência (tp_dependencia)",
        "Categoria privada (tp_categoria_escola_privada)",
        "Localização (tp_localizacao)",
        "Localização diferenciada (tp_localizacao_diferenciada)",
        "Situação (tp_situacao_funcionamento)",
    ):
        assert _dd(secao, rotulo) == SEM_NOME_NAO_INFORMADO, rotulo
    for inventado in ("Federal", "Estadual", "Municipal", "Privada", "Urbana", "Rural"):
        assert inventado not in _texto(secao), inventado


# -- oferta: 9 flags tri-estado -----------------------------------------------


def test_oferta_tem_9_span_oferta_tri_estado_sem_null_virar_nao(client, repository):
    secao = _secao(
        _ficha(
            client,
            repository,
            of_bas=1,
            of_creche=0,
            of_pre=1,
            of_fund_ai=0,
            of_fund_af=1,
            of_med=None,
            of_prof=None,
            of_eja=0,
            of_esp=1,
        )
    )
    # Só os `span.oferta` das 9 flags `of_*` (a seção Oferta por etapa e a
    # presença ficam fora deste painel).
    assert secao.count('class="oferta"') == 9
    assert secao.count('data-estado="sim"') == 4
    assert secao.count('data-estado="nao"') == 3
    assert secao.count('data-estado="desconhecido"') == 2

    valores = _valores(secao)
    assert "Sim" in valores["Total oficial (BAS) (of_bas)"]
    assert "Não" in valores["Creche (of_creche)"]
    assert "Desconhecido" in valores["Ensino médio (of_med)"]
    assert "Desconhecido" in valores["Profissional (of_prof)"]
    assert "Não" in valores["EJA (of_eja)"]
    # Nenhum null virou "Não" nem 0.
    assert _texto(valores["Ensino médio (of_med)"]) == "Desconhecido"
    assert _texto(valores["Profissional (of_prof)"]) == "Desconhecido"


# -- consultas -----------------------------------------------------------------


def test_privada_ativa_faz_sete_leituras_e_publica_inativa_cinco(client, repository):
    _ficha(client, repository)
    assert _leituras(repository) == [
        "get_school_history",
        "get_school_indicators",
        "get_school_competidores",
        "get_school_etapa_razao",
        "get_school_evolution",
        "school_exists",
        "get_school_location",
        "get_school_detail",
        "get_school_enem",
    ]
    assert "get_school" not in _leituras(repository)


@pytest.mark.parametrize(
    ("dependencia", "situacao"),
    [("3", "1"), ("4", "2")],
)
def test_publica_e_inativa_fazem_cinco_leituras(
    client, repository, dependencia, situacao
):
    _ficha(client, repository, dependencia=dependencia, situacao=situacao)
    assert _leituras(repository) == [
        "get_school_history",
        "get_school_evolution",
        "school_exists",
        "get_school_location",
        "get_school_detail",
    ]
    assert "get_school" not in _leituras(repository)


def test_detalhe_escola_espelha_o_v1_com_uma_leitura(client, repository):
    repository.schools = [_detalhe()]

    do_v1 = client.get("/v1/schools/31000001")
    assert do_v1.status_code == 200
    repository.calls.clear()

    da_fachada = dados.detalhe_escola(
        _request(client.app), co_entidade="31000001"
    ).model_dump(mode="json")

    assert da_fachada == do_v1.json()
    assert _leituras(repository) == ["get_school_detail"]


# -- 404 / 503 / 304 -----------------------------------------------------------


def test_404_do_detalhe_mostra_nota_sem_dado_sem_derrubar_a_pagina(client, repository):
    # `sg_uf` fora de MG: `get_school_detail` devolve None (404 do detalhe) e a
    # série de `history` continua alimentando a página.
    html = _ficha(client, repository, detalhe=_detalhe(sg_uf="SP"))

    secao = _secao(html)
    assert '<h2 id="titulo-cadastro">Detalhe cadastral</h2>' in secao
    assert (
        '<div class="nota-metodo"><p><strong>sem dado</strong> — '
        "detalhe cadastral indisponível para esta escola</p></div>"
    ) in secao
    assert _linhas_dl(secao) == []
    assert _leituras(repository).count("get_school_detail") == 1


def test_503_do_detalhe_derruba_a_pagina_inteira(client, repository):
    repository.schools = [_detalhe()]
    repository.history = [history_row(nu_ano_censo=2025)]
    repository.evolution = [evolution_row()]
    repository.errors["get_school_detail"] = UpstreamUnavailable()

    resposta = client.get(ESCOLA)

    assert resposta.status_code == 503
    assert resposta.headers["cache-control"] == "no-store"
    html = _html(resposta, status=503)
    assert "Detalhe cadastral" not in html


def test_304_sem_consulta_ao_repositorio(client, repository):
    html = _ficha(client, repository)
    assert "Detalhe cadastral" in html
    etag = client.get(ESCOLA).headers["etag"]

    repository.calls.clear()
    segunda = client.get(ESCOLA, headers={"If-None-Match": etag})

    assert segunda.status_code == 304
    assert repository.calls == []


# -- subnav, peso e proibições -------------------------------------------------


def test_subnav_tem_cadastro_entre_localizacao_e_mercado(client, repository):
    html = _ficha(client, repository)
    subnav = re.search(r'<nav class="subnav".*?</nav>', html, flags=re.S)
    assert subnav is not None
    texto = subnav.group(0)

    assert '<a href="#cadastro">Cadastro</a>' in texto
    assert 'href="#cadastro" aria-current' not in texto
    ordem = [
        texto.index(f'href="{ancora}"')
        for ancora in ("#resumo", "#eficiencia", "#mudancas", "#localizacao", "#cadastro")
    ]
    assert ordem == sorted(ordem), ordem
    assert texto.index('href="#cadastro"') < texto.index('href="/app/mercados/')
    assert 'id="cadastro"' in html


def test_html_da_ficha_com_cadastro_cabe_em_51_200_bytes(client, repository):
    repository.schools = [_detalhe()]
    repository.history = [
        history_row(
            nu_ano_censo=ano,
            tp_dependencia="4",
            tp_situacao_funcionamento="1",
        )
        for ano in range(2020, 2026)
    ]
    repository.indicators = [indicator_row()]
    repository.competidores = [competidor_row()]
    repository.evolution = [
        evolution_row(
            nu_ano_censo=ano,
            flg_nome_mudou=ano % 2 == 0,
            flg_municipio_mudou=False,
            flg_mantenedora_mudou=None if ano == 2020 else ano == 2023,
            flg_categoria_mudou=False,
            flg_situacao_mudou=False,
            flg_oferta_mudou=None if ano == 2025 else False,
        )
        for ano in range(2020, 2026)
    ]
    repository.locations = [location_row()]

    resposta = client.get(ESCOLA, headers={"Accept-Encoding": "identity"})

    assert resposta.status_code == 200
    assert len(resposta.content) <= 51_200, f"{len(resposta.content)} B"


def test_cadastro_sem_style_sem_none_nem_nan(client, repository):
    html = _ficha(client, repository)
    secao = _secao(html)

    assert "style=" not in html
    assert "None" not in html
    assert "nan" not in secao.lower()
