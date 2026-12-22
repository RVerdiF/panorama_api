"""Tela da rede `/app/redes/mantenedora/{cnpj}` (`V7-D R2` — `rede.md` §1.2/§4/§5).

Testes herméticos (repositório fake, sem rede/dataset): a tabela de casos da
rota com o número de chamadas de dados certas (0 em 404 de endereço/422/307;
1 no 404 de rede; 2 no 200), a identidade CNPJ nos dois recortes, o DOM do
protótipo (4 `.kpi`, ilha JSON + `tabela--compacta`, `ul.ranking`,
`tabela--matriz` tri-estado, `.definicao` sem HHI/C4, `#meta-rede` com 4
linhas), o estado vazio e o `ETag`/LRU só nas respostas 200.
"""

from __future__ import annotations

import json
import re
from html.parser import HTMLParser

import pytest
from fastapi.testclient import TestClient

from panorama_api.config import Settings
from panorama_api.main import create_app
from tests.unit.conftest import (
    FakeRepository,
    rede_serie_estadual_row,
    rede_serie_municipal_row,
    rede_unidade_row,
)

RAIZ = "03773834"
CNPJ = "03.773.834"
MUNICIPIO = "3106200"
CAMINHO = f"/app/redes/mantenedora/{RAIZ}"
CAMINHO_ESTADO = "/app/redes/mantenedora/03773834?recorte=estado"

#: Métodos que a tela NUNCA pode chamar (`rede.md` §1.2 / `v7-d-redes.md` §7).
PROIBIDAS = frozenset(
    {
        "get_mantenedora",
        "get_mantenedora_share",
        "get_market",
        "get_market_share",
        "get_municipio",
        "get_school_history",
        "get_indicators",
        "get_school_indicators",
        "get_indice_municipios",
    }
)

#: Teto de peso da página da rede no recorte estadual representativo.
#:
#: O DOM do protótipo é linear no número de unidades (~1 438 B/unidade após
#: cortar o espaço em branco dos loops): 40 KB só caberia até ~21 unidades,
#: e a maior rede real tem 51 unidades em 46 municípios (`rede.md` A8 — SENAI
#: `03773700`). Medido no `TestClient` com a fixture de 51 unidades: 82 987 B
#: (era ~109 700 B antes do trim; 42 unidades 92 031 → 70 040 B). O teto sobe
#: de 40 KB para 96 KB com ~15% de folga, **sem** afrouxar o que ele protege:
#: 51 linhas no ranking e na matriz, sem paginação.
TETO_HTML_BYTES = 96 * 1024

#: Série real do SESI em Belo Horizonte (`rede-evidencia/resultados/19_*.csv`).
SERIE_BH = [
    (2020, 4133, 5, 167658.0),
    (2021, 4274, 5, 153521.0),
    (2022, 4342, 6, 178466.0),
    (2023, 4959, 6, 183316.0),
    (2024, 4904, 6, 183028.0),
    (2025, 4984, 7, 172322.0),
]
#: Série real do SESI em MG (`rede-evidencia/resultados/21_*.csv`).
SERIE_MG = [
    (2020, 18313, 35),
    (2021, 19100, 36),
    (2022, 20000, 38),
    (2023, 21000, 39),
    (2024, 22000, 40),
    (2025, 23217, 42),
]


def _settings(**overrides) -> Settings:
    base = dict(
        bq_project="panorama-escola-staging",
        bq_dataset="panorama_serving",
        bq_location="us-central1",
        max_bytes_billed=256 * 1024 * 1024,
        validate_schema_on_startup=False,
        contract_version="mvp-5",
        data_version="dev",
    )
    base.update(overrides)
    return Settings(**base)


def _serie_municipal() -> list[dict]:
    return [
        rede_serie_municipal_row(
            nu_ano_censo=ano,
            mat_rede=mat,
            n_unid=n,
            n_unid_com_mat=n,
            qt_mat_privada=qt,
            n_escolas_privadas=819,
            cnpj_raiz_mantenedora=RAIZ,
        )
        for ano, mat, n, qt in SERIE_BH
    ]


def _serie_estadual(**overrides) -> list[dict]:
    return [
        rede_serie_estadual_row(
            nu_ano_censo=ano,
            mat_rede=mat,
            mat_rede_coberta=mat,
            n_unid=n,
            n_unid_com_mat=n,
            n_mun=31 if ano == 2025 else 30,
            qt_mat_privada_mg=731981.0,
            cnpj_raiz_mantenedora=RAIZ,
            **overrides,
        )
        for ano, mat, n in SERIE_MG
    ]


def _unidades() -> list[dict]:
    return [
        rede_unidade_row(cnpj_raiz_mantenedora=RAIZ),
        rede_unidade_row(
            co_entidade="31005348",
            no_entidade="ESCOLA SESI A",
            qt_mat_bas=1000,
            rank_mat_municipio=30,
            crescimento_yoy_pct=-2.5,
            share_privado_pct=0.5803,
            cnpj_raiz_mantenedora=RAIZ,
        ),
    ]


#: 46 municípios de MG para a fixture representativa do recorte estadual — a
#: maior rede observada no dado real tem 51 unidades em 46 municípios (SENAI,
#: `rede.md` A8); os excedentes repetem município, como no dado real.
MUNICIPIOS_ESTADUAL = (
    ("3106200", "Belo Horizonte"),
    ("3100104", "Abadia dos Dourados"),
    ("3100203", "Abaeté"),
    ("3100302", "Abre Campo"),
    ("3100401", "Acaiaca"),
    ("3100500", "Açucena"),
    ("3100609", "Água Boa"),
    ("3100708", "Água Comprida"),
    ("3100807", "Aguanil"),
    ("3100906", "Águas Formosas"),
    ("3101003", "Águas Vermelhas"),
    ("3101102", "Aimorés"),
    ("3101201", "Aiuruoca"),
    ("3101300", "Alagoa"),
    ("3101409", "Albertina"),
    ("3101508", "Além Paraíba"),
    ("3101607", "Alfenas"),
    ("3101706", "Almenara"),
    ("3101805", "Alpercata"),
    ("3101904", "Alpinópolis"),
    ("3102001", "Alterosa"),
    ("3102100", "Alto Rio Doce"),
    ("3102209", "Alvarenga"),
    ("3102308", "Alvinópolis"),
    ("3102407", "Alvorada de Minas"),
    ("3102506", "Amparo do Serra"),
    ("3102605", "Andradas"),
    ("3102704", "Cachoeira de Pajeú"),
    ("3102803", "Andrelândia"),
    ("3102902", "Antônio Carlos"),
    ("3103009", "Antônio Dias"),
    ("3103108", "Antônio Prado de Minas"),
    ("3103207", "Araçaí"),
    ("3103306", "Aracitaba"),
    ("3103405", "Araçuaí"),
    ("3103504", "Araguari"),
    ("3103603", "Arantina"),
    ("3103702", "Araponga"),
    ("3103801", "Arapuá"),
    ("3103900", "Araújos"),
    ("3104007", "Araxá"),
    ("3104106", "Arceburgo"),
    ("3104205", "Arcos"),
    ("3104304", "Areado"),
    ("3104403", "Argirita"),
    ("3104502", "Arinos"),
)


def _unidades_estaduais_representativas(n: int = 51) -> list[dict]:
    """`n` unidades estaduais distribuídas nos 46 municípios (51 = máximo real)."""
    linhas: list[dict] = []
    for i in range(n):
        co_municipio, no_municipio = MUNICIPIOS_ESTADUAL[i % len(MUNICIPIOS_ESTADUAL)]
        prefixo = "ESCOLA SESI" if i < len(MUNICIPIOS_ESTADUAL) else "ESCOLA SENAI"
        sufixo = "" if i < len(MUNICIPIOS_ESTADUAL) else " II"
        linhas.append(
            rede_unidade_row(
                co_entidade=f"3100{i:04d}",
                no_entidade=f"{prefixo} {no_municipio.upper()}{sufixo}",
                co_municipio=co_municipio,
                no_municipio=no_municipio,
                qt_mat_bas=float(1383 - i * 20),
                crescimento_yoy_pct=17.1 if i % 3 else -2.5,
                share_privado_pct=0.5803 if i % 5 else None,
                rank_mat_municipio=15 + i,
                of_creche=i % 2,
                of_pre=1,
                of_fund_ai=1,
                of_fund_af=1,
                of_med=i % 3 != 0,
                of_prof=0,
                of_esp=1,
                is_oferta_desconhecida=False,
                cnpj_raiz_mantenedora=RAIZ,
            )
        )
    return linhas


@pytest.fixture
def cliente_municipal():
    repo = FakeRepository(rede_serie=_serie_municipal(), rede_unidades=_unidades())
    app = create_app(settings=_settings(), repository=repo)
    with TestClient(app) as cliente:
        yield cliente, repo


@pytest.fixture
def cliente_estadual():
    repo = FakeRepository(rede_serie=_serie_estadual(), rede_unidades=_unidades())
    app = create_app(settings=_settings(), repository=repo)
    with TestClient(app) as cliente:
        yield cliente, repo


def _chamadas(repo: FakeRepository) -> list[str]:
    nomes = [nome for nome, _kw in repo.chamadas_de_dados()]
    for nome in nomes:
        assert nome not in PROIBIDAS, nome
    return nomes


def _sem_cache(resposta) -> None:
    assert "etag" not in resposta.headers
    assert resposta.headers.get("cache-control") == "no-store"


def _limpar_cache_de_paginas(cliente: TestClient) -> None:
    from panorama_api.core.http_cache import HttpCacheMiddleware
    from panorama_api.web import PREFIXO_WEB

    pilha = cliente.app.middleware_stack
    while pilha is not None:
        if (
            isinstance(pilha, HttpCacheMiddleware)
            and pilha.prefix == PREFIXO_WEB
            and pilha.pagina
        ):
            pilha.cache.clear()
            return
        pilha = getattr(pilha, "app", None)
    raise AssertionError("cache de páginas /app não encontrado no stack")


# -- tabela de casos: validação antes de qualquer consulta (0 chamadas) -------


@pytest.mark.parametrize("caminho", ["/app/redes/grupo/03773834", "/app/redes/grupo/07500000"])
def test_modo_inexistente_e_404_de_endereco_sem_consulta(caminho):
    repo = FakeRepository(rede_serie=_serie_estadual(), rede_unidades=_unidades())
    with TestClient(create_app(settings=_settings(), repository=repo)) as cliente:
        resposta = cliente.get(caminho)

    assert resposta.status_code == 404
    assert resposta.headers["content-type"].startswith("text/html")
    assert "Página não encontrada" in resposta.text
    assert "recorte de Minas Gerais" not in resposta.text
    _sem_cache(resposta)
    assert repo.chamadas_de_dados() == []


@pytest.mark.parametrize("cnpj", ["abc", "1234567", "123456789", "0377383a"])
def test_cnpj_fora_de_8_digitos_e_422_sem_consulta(cnpj):
    repo = FakeRepository(rede_serie=_serie_municipal(), rede_unidades=_unidades())
    with TestClient(create_app(settings=_settings(), repository=repo)) as cliente:
        resposta = cliente.get(f"/app/redes/mantenedora/{cnpj}", params={"recorte": "estado"})

    assert resposta.status_code == 422
    assert "PARAMETRO_INVALIDO" in resposta.text
    _sem_cache(resposta)
    assert repo.chamadas_de_dados() == []


def test_recorte_invalido_e_422_sem_consulta():
    repo = FakeRepository(rede_serie=_serie_estadual(), rede_unidades=_unidades())
    with TestClient(create_app(settings=_settings(), repository=repo)) as cliente:
        resposta = cliente.get(CAMINHO, params={"recorte": "regiao"})

    assert resposta.status_code == 422
    assert "PARAMETRO_INVALIDO" in resposta.text
    _sem_cache(resposta)
    assert repo.chamadas_de_dados() == []


def test_recorte_municipio_sem_municipio_e_422_sem_consulta():
    repo = FakeRepository(rede_serie=_serie_municipal(), rede_unidades=_unidades())
    with TestClient(create_app(settings=_settings(), repository=repo)) as cliente:
        resposta = cliente.get(CAMINHO, params={"recorte": "municipio"})

    assert resposta.status_code == 422
    assert "PARAMETRO_INVALIDO" in resposta.text
    _sem_cache(resposta)
    assert repo.chamadas_de_dados() == []


@pytest.mark.parametrize("municipio", ["31062", "3506200", "310620a", "31062000"])
def test_municipio_invalido_e_422_sem_consulta(municipio):
    repo = FakeRepository(rede_serie=_serie_municipal(), rede_unidades=_unidades())
    with TestClient(create_app(settings=_settings(), repository=repo)) as cliente:
        resposta = cliente.get(
            CAMINHO, params={"recorte": "municipio", "municipio": municipio}
        )

    assert resposta.status_code == 422
    assert "PARAMETRO_INVALIDO" in resposta.text
    _sem_cache(resposta)
    assert repo.chamadas_de_dados() == []


def test_recorte_estado_com_municipio_e_422_sem_consulta():
    repo = FakeRepository(rede_serie=_serie_estadual(), rede_unidades=_unidades())
    with TestClient(create_app(settings=_settings(), repository=repo)) as cliente:
        resposta = cliente.get(
            CAMINHO, params={"recorte": "estado", "municipio": MUNICIPIO}
        )

    assert resposta.status_code == 422
    assert "PARAMETRO_INVALIDO" in resposta.text
    assert "contraditória" in resposta.text or "não aceita" in resposta.text
    _sem_cache(resposta)
    assert repo.chamadas_de_dados() == []


def test_ano_nao_e_suportado_na_tela_e_422_sem_consulta():
    repo = FakeRepository(rede_serie=_serie_estadual(), rede_unidades=_unidades())
    with TestClient(create_app(settings=_settings(), repository=repo)) as cliente:
        resposta = cliente.get(CAMINHO, params={"recorte": "estado", "ano": 2024})

    assert resposta.status_code == 422
    assert "PARAMETRO_INVALIDO" in resposta.text
    _sem_cache(resposta)
    assert repo.chamadas_de_dados() == []


def test_nem_recorte_nem_municipio_redireciona_307_para_estado_sem_consulta():
    repo = FakeRepository(rede_serie=_serie_estadual(), rede_unidades=_unidades())
    with TestClient(create_app(settings=_settings(), repository=repo)) as cliente:
        resposta = cliente.get(CAMINHO, follow_redirects=False)

    assert resposta.status_code == 307
    assert resposta.headers["location"] == CAMINHO_ESTADO
    assert repo.chamadas_de_dados() == []


def test_municipio_sem_recorte_equivale_a_recorte_municipio():
    repo = FakeRepository(rede_serie=_serie_municipal(), rede_unidades=_unidades())
    with TestClient(create_app(settings=_settings(), repository=repo)) as cliente:
        resposta = cliente.get(CAMINHO, params={"municipio": MUNICIPIO})

    assert resposta.status_code == 200
    assert _chamadas(repo) == ["get_rede_serie", "get_rede_unidades"]
    assert repo.chamadas_de_dados()[0][1]["co_municipio"] == MUNICIPIO
    assert "Rede CNPJ 03.773.834 em Belo Horizonte" in resposta.text


# -- casos de dado: 404 de rede (1 consulta) e 200 (2 consultas) --------------


def test_rede_sem_serie_estadual_e_404_com_uma_consulta():
    repo = FakeRepository(rede_serie=[], rede_unidades=[])
    with TestClient(create_app(settings=_settings(), repository=repo)) as cliente:
        resposta = cliente.get(CAMINHO, params={"recorte": "estado"})

    assert resposta.status_code == 404
    assert "NAO_ENCONTRADO" in resposta.text
    assert "nenhuma escola privada ativa de MG" in resposta.text
    _sem_cache(resposta)
    assert _chamadas(repo) == ["get_rede_serie"]


def test_rede_sem_unidade_no_municipio_e_404_com_link_incondicional_ao_estado():
    repo = FakeRepository(rede_serie=[], rede_unidades=[])
    with TestClient(create_app(settings=_settings(), repository=repo)) as cliente:
        resposta = cliente.get(
            CAMINHO, params={"recorte": "municipio", "municipio": MUNICIPIO}
        )

    assert resposta.status_code == 404
    assert "NAO_ENCONTRADO" in resposta.text
    assert f'href="{CAMINHO_ESTADO}"' in resposta.text
    _sem_cache(resposta)
    assert _chamadas(repo) == ["get_rede_serie"]


def test_200_municipal_sao_exatamente_duas_consultas_e_nenhuma_proibida(
    cliente_municipal,
):
    cliente, repo = cliente_municipal
    resposta = cliente.get(CAMINHO, params={"municipio": MUNICIPIO})

    assert resposta.status_code == 200
    assert _chamadas(repo) == ["get_rede_serie", "get_rede_unidades"]
    serie_kw = repo.chamadas_de_dados()[0][1]
    unid_kw = repo.chamadas_de_dados()[1][1]
    assert serie_kw == {"cnpj_raiz": RAIZ, "co_municipio": MUNICIPIO}
    assert unid_kw == {"cnpj_raiz": RAIZ, "co_municipio": MUNICIPIO, "ano": 2025}


def test_200_estadual_sao_exatamente_duas_consultas_e_nenhuma_proibida(
    cliente_estadual,
):
    cliente, repo = cliente_estadual
    resposta = cliente.get(CAMINHO, params={"recorte": "estado"})

    assert resposta.status_code == 200
    assert _chamadas(repo) == ["get_rede_serie", "get_rede_unidades"]
    assert repo.chamadas_de_dados()[0][1] == {
        "cnpj_raiz": RAIZ,
        "co_municipio": None,
    }


def test_200_tem_etag_lru_e_304_404_e_422_nao_sao_cacheados(cliente_municipal):
    cliente, repo = cliente_municipal
    params = {"municipio": MUNICIPIO}
    primeira = cliente.get(CAMINHO, params=params)

    assert primeira.status_code == 200
    etag = primeira.headers.get("etag")
    assert etag
    total = len(repo.chamadas_de_dados())
    assert total == 2

    segunda = cliente.get(CAMINHO, params=params)
    assert segunda.status_code == 200
    assert len(repo.chamadas_de_dados()) == total  # LRU hit: nada no repositório

    terceira = cliente.get(CAMINHO, params=params, headers={"If-None-Match": etag})
    assert terceira.status_code == 304
    assert len(repo.chamadas_de_dados()) == total

    _limpar_cache_de_paginas(cliente)
    nao_encontrado = cliente.get(f"/app/redes/mantenedora/99999999", params=params)
    assert nao_encontrado.status_code == 404
    _sem_cache(nao_encontrado)
    invalido = cliente.get(CAMINHO, params={"recorte": "x"})
    assert invalido.status_code == 422
    _sem_cache(invalido)


# -- identidade (`rede.md` §5) e DOM (`rede.md` §4) ---------------------------


def _h1(html: str) -> str:
    achado = re.search(r"<h1>(.*?)</h1>", html, re.S)
    assert achado is not None
    return achado.group(1).strip()


def _title(html: str) -> str:
    achado = re.search(r"<title>(.*?)</title>", html, re.S)
    assert achado is not None
    return achado.group(1).strip()


#: Tags vazias do HTML (não entram na pilha do parser de estrutura).
_VOID = frozenset(
    {
        "area",
        "base",
        "br",
        "col",
        "embed",
        "hr",
        "img",
        "input",
        "link",
        "meta",
        "param",
        "source",
        "track",
        "wbr",
    }
)


class _EstruturaDaRede(HTMLParser):
    """Filhos diretos de `div#rede` (tag, id), na ordem do documento."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.pilha: list[dict] = []
        self.filhos_rede: list[tuple[str, str | None]] = []

    def handle_starttag(self, tag, attrs):
        if tag in _VOID:
            return
        a = dict(attrs)
        no = {"tag": tag, "id": a.get("id")}
        pai = self.pilha[-1] if self.pilha else None
        if pai is not None and pai["tag"] == "div" and pai["id"] == "rede":
            self.filhos_rede.append((tag, no["id"]))
        self.pilha.append(no)

    def handle_startendtag(self, tag, attrs):
        return

    def handle_endtag(self, tag):
        for i in range(len(self.pilha) - 1, -1, -1):
            if self.pilha[i]["tag"] == tag:
                del self.pilha[i:]
                break


def _estrutura_da_rede(html: str) -> _EstruturaDaRede:
    parser = _EstruturaDaRede()
    parser.feed(html)
    parser.close()
    return parser


def test_identidade_municipal(cliente_municipal):
    cliente, _repo = cliente_municipal
    html = cliente.get(CAMINHO, params={"municipio": MUNICIPIO}).text

    assert _title(html) == "Rede CNPJ 03.773.834 em Belo Horizonte — Panorama Escola"
    assert _h1(html) == "Rede CNPJ 03.773.834 em Belo Horizonte"
    assert (
        '<p class="trilha"><a href="/app/mercados/">Municípios</a> '
        '<span aria-hidden="true">›</span> '
        '<a href="/app/mercados/3106200">Belo Horizonte</a> '
        '<span aria-hidden="true">›</span> '
        "<span>Rede CNPJ 03.773.834</span></p>"
    ) in html
    assert (
        '<p class="tela-sub">2 unidades em Belo Horizonte, lidas em conjunto: '
        "matrícula somada, participação no mercado privado e o que cada unidade "
        "oferta por etapa. A mantenedora é identificada pelo CNPJ raiz; o nome é "
        "a razão social da Receita Federal (dados abertos do CNPJ) e, quando não "
        "é recuperado, o rótulo do Censo (`Rede CNPJ …`) é o fallback.</p>"
    ) in html
    assert '<a href="/app/mercados/3106200" class="subnav__saida">Mercado de Belo Horizonte →</a>' in html
    assert '<a href="?recorte=estado" class="subnav__saida">A rede em MG →</a>' in html


def test_identidade_estadual(cliente_estadual):
    cliente, _repo = cliente_estadual
    html = cliente.get(CAMINHO, params={"recorte": "estado"}).text

    assert _title(html) == "Rede CNPJ 03.773.834 em MG — Panorama Escola"
    assert _h1(html) == "Rede CNPJ 03.773.834 em MG"
    assert (
        '<p class="trilha"><a href="/app/redes/">Redes</a> '
        '<span aria-hidden="true">›</span> '
        "<span>Rede CNPJ 03.773.834</span></p>"
    ) in html
    assert (
        '<p class="tela-sub">2 unidades em 1 municípios de MG, lidas em conjunto: '
        "matrícula somada, participação no mercado privado e o que cada unidade "
        "oferta por etapa. A mantenedora é identificada pelo CNPJ raiz; o nome é "
        "a razão social da Receita Federal (dados abertos do CNPJ) e, quando não "
        "é recuperado, o rótulo do Censo (`Rede CNPJ …`) é o fallback.</p>"
    ) in html
    assert "A rede em MG →" not in html
    assert "Mercado de " not in html


#: Nome real da mantenedora SESI (Receita Federal, serving `mvp-7`).
NOME_SESI = (
    "SERVICO SOCIAL DA INDUSTRIA, DEPARTAMENTO REGIONAL DE MINAS GERAIS "
    "(SESI / DRMG)"
)


def test_identidade_usa_razao_social_da_rfb_quando_presente():
    """Com nome na RFB o título/h1/migalha usam o nome, não `Rede CNPJ …`."""
    repo = FakeRepository(
        rede_serie=_serie_estadual(razao_social=NOME_SESI),
        rede_unidades=_unidades(),
    )
    with TestClient(create_app(settings=_settings(), repository=repo)) as cliente:
        html = cliente.get(CAMINHO, params={"recorte": "estado"}).text

    assert _title(html) == f"{NOME_SESI} em MG — Panorama Escola"
    assert _h1(html) == f"{NOME_SESI} em MG"
    assert (
        '<p class="trilha"><a href="/app/redes/">Redes</a> '
        '<span aria-hidden="true">›</span> '
        f"<span>{NOME_SESI}</span></p>"
    ) in html
    assert "Rede CNPJ 03.773.834" not in html
    # Só as 2 consultas do resumo (o nome vem do LEFT JOIN na série).
    assert _chamadas(repo) == ["get_rede_serie", "get_rede_unidades"]


def test_identidade_usa_razao_social_da_rfb_no_recorte_municipal():
    serie = [
        {**linha, "razao_social": NOME_SESI}
        for linha in _serie_municipal()
    ]
    repo = FakeRepository(rede_serie=serie, rede_unidades=_unidades())
    with TestClient(create_app(settings=_settings(), repository=repo)) as cliente:
        html = cliente.get(CAMINHO, params={"municipio": MUNICIPIO}).text

    assert _title(html) == f"{NOME_SESI} em Belo Horizonte — Panorama Escola"
    assert _h1(html) == f"{NOME_SESI} em Belo Horizonte"
    assert f"<span>{NOME_SESI}</span></p>" in html
    assert "Rede CNPJ 03.773.834" not in html


def test_identidade_cai_no_rotulo_do_censo_quando_razao_social_e_null():
    """`razao_social: null` (raiz sem empresa na RFB) → fallback `Rede CNPJ`."""
    repo = FakeRepository(
        rede_serie=_serie_estadual(razao_social=None),
        rede_unidades=_unidades(),
    )
    with TestClient(create_app(settings=_settings(), repository=repo)) as cliente:
        html = cliente.get(CAMINHO, params={"recorte": "estado"}).text

    assert _title(html) == "Rede CNPJ 03.773.834 em MG — Panorama Escola"
    assert _h1(html) == "Rede CNPJ 03.773.834 em MG"
    assert "<span>Rede CNPJ 03.773.834</span></p>" in html
    assert NOME_SESI not in html


def test_dom_municipal_completo(cliente_municipal):
    cliente, _repo = cliente_municipal
    html = cliente.get(CAMINHO, params={"municipio": MUNICIPIO}).text

    # 4 .kpi
    assert html.count('<div class="kpi">') == 4
    assert "Matrícula agregada 2025" in html
    assert ">4.984<" in html
    assert "7 unidades somadas" in html
    assert "Participação no município" in html
    assert "da matrícula privada de Belo Horizonte" in html
    assert "Variação anual" in html
    assert "vs. 2024 · 6 → 7 unidades" in html
    assert "Melhor posição" in html
    assert "15.º" in html
    assert "ESCOLA SESI MARIZA ARAUJO · de 819 escolas privadas" in html

    # #serie: ilha JSON + gráfico + tabela--compacta com os anos do contrato
    assert '<section class="painel" id="serie"' in html
    ilha = re.search(
        r'<script type="application/json" id="dados-serie-rede">(.*?)</script>',
        html,
        re.S,
    )
    assert ilha is not None
    dados = json.loads(ilha.group(1))
    assert dados["anos"] == [2021, 2022, 2023, 2024, 2025]
    assert dados["valores"] == [4274, 4342, 4959, 4904, 4984]
    assert 'class="grafico" id="serie-rede"' in html
    assert 'class="tabela tabela--compacta"' in html
    assert "Soma das 2 unidades em educação básica" in html
    assert '<th class="num" scope="col">Share no município</th>' in html

    # ranking: 1 li por unidade, links para a ficha e data-largura
    assert html.count("<li>") == 2
    assert '<ul class="ranking" id="unidades-rede">' in html
    assert '<a href="/app/escolas/31005347">ESCOLA SESI MARIZA ARAUJO</a>' in html
    assert '<a href="/app/escolas/31005348">ESCOLA SESI A</a>' in html
    assert 'data-largura="100.0%"' in html
    assert 'data-largura="72.3%"' in html
    assert '<span class="ranking__pos">15.</span>' in html
    assert '<span class="ranking__pos">30.</span>' in html
    assert "1.383 matrículas · +17,1% no ano" in html
    assert "1.000 matrículas · −2,5% no ano" in html
    assert '<span class="barra-share__valor">0,8%</span>' in html
    assert '<span class="barra-share__valor">0,6%</span>' in html

    # definição do share, sem "HHI e C4"
    assert '<div class="definicao">' in html
    assert "<strong>Share da rede</strong>" in html
    assert "HHI e C4" not in html
    assert "seguem fora do MVP" not in html

    # matriz: 7 colunas de etapa + Unidade, data-estado só no tri-estado
    assert 'class="tabela tabela--matriz"' in html
    for rotulo in ("Crc", "Pré", "EF I", "EF II", "EM", "Prof.", "Esp."):
        assert f'scope="col" title=' in html and f">{rotulo}</th>" in html
    estados = re.findall(r'class="oferta" data-estado="([^"]+)"', html)
    assert estados
    assert set(estados) <= {"sim", "nao", "desconhecido"}
    # 2 unidades × 7 etapas: 4 "sim" e 3 "nao" por unidade (defaults de
    # `rede_unidade_row`) + 1 de cada na legenda `legenda--pontos`.
    assert html.count('class="oferta" data-estado="sim"') == 8 + 1
    assert html.count('class="oferta" data-estado="nao"') == 6 + 1
    assert html.count('class="oferta" data-estado="desconhecido"') == 1
    assert "Como ler:" in html

    # meta rede: 4 linhas
    meta = re.search(r'<dl class="rodape-meta" id="meta-rede">(.*?)</dl>', html, re.S)
    assert meta is not None
    for rotulo in ("Ano de referência", "Universo", "Composição", "Fonte"):
        assert f"<dt>{rotulo}</dt>" in meta.group(1)
    assert "<dd>2025</dd>" in meta.group(1)
    assert "<dd>2 unidades · Belo Horizonte</dd>" in meta.group(1)
    assert (
        "<dd>escolas privadas ativas com o mesmo CNPJ raiz no Censo 2025</dd>"
        in meta.group(1)
    )
    assert "<dd>Censo Escolar (INEP)</dd>" in meta.group(1)
    assert "rede declarada no protótipo" not in html

    # rodapé é o do shell (proveniência), não o do protótipo
    assert '<footer class="rodape">' in html
    assert "protótipo" not in html

    # zero style inline (CSP style-src 'self')
    assert "style=" not in html


def test_links_sem_estilo_nenhum_link_cru(cliente_municipal, cliente_estadual):
    """A trava de `test_web_links_crus` vale também para a tela da rede."""
    from tests.unit.test_web_links_crus import links_crus

    cliente, _repo = cliente_municipal
    municipal = cliente.get(CAMINHO, params={"municipio": MUNICIPIO}).text
    assert links_crus(municipal) == []

    cliente, _repo = cliente_estadual
    estadual = cliente.get(CAMINHO, params={"recorte": "estado"}).text
    assert links_crus(estadual) == []


def test_dom_estadual_troca_kpi4_coluna_share_e_declara_denominador(cliente_estadual):
    cliente, _repo = cliente_estadual
    html = cliente.get(CAMINHO, params={"recorte": "estado"}).text

    assert html.count('<div class="kpi">') == 4
    assert "Municípios com presença" in html
    assert "<p class=\"kpi__valor\">31</p>" in html
    assert "maior: Belo Horizonte (4.984 matrículas)" in html
    assert "Melhor posição" not in html
    assert "Participação em MG" in html
    assert (
        "da matrícula privada de MG · 3 municípios sem total privado publicado "
        "ficam fora"
    ) in html
    assert "3 municípios sem total privado publicado no ano ficam fora" in html
    assert '<th class="num" scope="col">Share em MG</th>' in html
    assert "Share no município</th>" not in html
    assert (
        '· <a class="acao-tabela" '
        f'href="/app/redes/mantenedora/{RAIZ}?recorte=municipio&amp;municipio={MUNICIPIO}">'
        "Belo Horizonte</a>"
    ) in html
    assert "<dd>2 unidades · 1 municípios de MG</dd>" in html
    assert "style=" not in html


def test_unidades_e_cobertura_empilhadas_como_filhas_diretas_de_rede(cliente_municipal):
    """Card REDE-1: `#unidades` e `#cobertura` empilhadas, sem wrapper `.duas-col`.

    O DOM do protótipo atualizado (`panorama-escola-rede.html`, sha256
    `4f30f0a5…`) deixa as duas seções como filhas diretas de `div#rede`, na
    ordem `#serie` → `#unidades` → `#cobertura`.
    """
    cliente, _repo = cliente_municipal
    html = cliente.get(CAMINHO, params={"municipio": MUNICIPIO}).text
    estrutura = _estrutura_da_rede(html)

    secoes = [ident for tag, ident in estrutura.filhos_rede if tag == "section"]
    assert secoes == ["serie", "unidades", "cobertura"]
    assert "duas-col" not in html


def test_matriz_trata_null_e_oferta_desconhecida_como_desconhecido():
    unidades = [
        rede_unidade_row(
            of_creche=None,
            of_pre=True,
            is_oferta_desconhecida=True,
        ),
        rede_unidade_row(
            co_entidade="31005348",
            no_entidade="ESCOLA SESI A",
            of_creche=None,
            of_pre=0,
            of_fund_ai=None,
            is_oferta_desconhecida=None,
        ),
    ]
    repo = FakeRepository(rede_serie=_serie_municipal(), rede_unidades=unidades)
    with TestClient(create_app(settings=_settings(), repository=repo)) as cliente:
        html = cliente.get(CAMINHO, params={"municipio": MUNICIPIO}).text

    # primeira unidade: is_oferta_desconhecida=True → todas as 7 células desconhecidas
    assert html.count('data-estado="desconhecido"') >= 7 + 2
    assert 'data-estado="nao"' in html


def test_unidade_sem_matricula_mostra_traco_e_sem_ano_anterior():
    unidades = [
        rede_unidade_row(
            co_entidade="31005347",
            qt_mat_bas=None,
            is_qt_mat_bas_missing=True,
            crescimento_yoy_pct=None,
            share_privado_pct=None,
            rank_mat_municipio=None,
            is_oferta_desconhecida=None,
        ),
        rede_unidade_row(
            co_entidade="31005348",
            no_entidade="ESCOLA SESI A",
            qt_mat_bas=1000,
            crescimento_yoy_pct=None,
            share_privado_pct=0.5803,
            rank_mat_municipio=30,
        ),
    ]
    repo = FakeRepository(
        rede_serie=[
            rede_serie_municipal_row(
                nu_ano_censo=2025,
                mat_rede=1000.0,
                n_unid=2,
                n_unid_com_mat=1,
                n_unid_missing=1,
                qt_mat_privada=172322.0,
                n_escolas_privadas=819,
            )
        ],
        rede_unidades=unidades,
    )
    with TestClient(create_app(settings=_settings(), repository=repo)) as cliente:
        resposta = cliente.get(CAMINHO, params={"municipio": MUNICIPIO})

    assert resposta.status_code == 200
    html = resposta.text
    assert '<span class="ranking__pos">—</span>' in html
    assert "sem matrícula publicada" in html
    assert "sem ano anterior" in html
    assert '<span class="barra-share__valor"><span class="sem-dado">sem dado</span></span>' in html
    assert "1 sem matrícula publicada" in html
    # a unidade sem matrícula não vira 0 em lugar nenhum
    assert ">0<" not in html
    assert ">0 matrículas" not in html
    assert ">0,0%<" not in html


# -- estado vazio (rede existe, sem linha no ano de referência) ---------------


def test_rede_existe_sem_unidade_no_ano_e_200_com_estado_vazio():
    serie = [
        rede_serie_municipal_row(
            nu_ano_censo=2021,
            mat_rede=2000.0,
            n_unid=4,
            n_unid_com_mat=4,
            qt_mat_privada=150000.0,
            n_escolas_privadas=700,
        ),
        rede_serie_municipal_row(
            nu_ano_censo=2022,
            mat_rede=2100.0,
            n_unid=4,
            n_unid_com_mat=4,
            qt_mat_privada=160000.0,
            n_escolas_privadas=710,
        ),
    ]
    repo = FakeRepository(rede_serie=serie, rede_unidades=[])
    with TestClient(create_app(settings=_settings(), repository=repo)) as cliente:
        resposta = cliente.get(CAMINHO, params={"municipio": MUNICIPIO})

    assert resposta.status_code == 200
    assert _chamadas(repo) == ["get_rede_serie", "get_rede_unidades"]
    html = resposta.text

    # KPIs em estado vazio — "sem dado", nunca 0
    assert html.count('<div class="kpi">') == 4
    assert html.count('<p class="kpi__valor">sem dado</p>') == 4
    assert html.count("<p class=\"kpi__nota\">nenhuma unidade ativa em 2025</p>") == 4

    # série: anos existentes com null nos ausentes, "primeiro ano da série"
    ilha = re.search(
        r'<script type="application/json" id="dados-serie-rede">(.*?)</script>',
        html,
        re.S,
    )
    assert ilha is not None
    dados = json.loads(ilha.group(1))
    assert dados["anos"] == [2021, 2022, 2023, 2024, 2025]
    assert dados["valores"] == [2000, 2100, None, None, None]
    assert "primeiro ano da série" in html
    assert html.count("sem unidade ativa") >= 3

    # ranking e matriz em estado vazio (sem ul.ranking com zero linhas):
    # 4 notas dos KPIs + 1 `estado-vazio` no ranking + 1 `estado-vazio` na matriz
    assert '<ul class="ranking"' not in html
    assert html.count("nenhuma unidade ativa em 2025") == 6

    # ausência de matrícula nunca vira 0
    assert ">0 matrículas" not in html
    assert ">0,0%<" not in html
    assert ">0%<" not in html


def test_ano_sem_ano_anterior_na_serie_diz_sem_ano_anterior():
    serie = [
        rede_serie_municipal_row(nu_ano_censo=2021, mat_rede=2000.0, n_unid=2),
        rede_serie_municipal_row(nu_ano_censo=2023, mat_rede=2500.0, n_unid=2),
    ]
    repo = FakeRepository(
        rede_serie=serie,
        rede_unidades=[rede_unidade_row(qt_mat_bas=1000, crescimento_yoy_pct=None)],
    )
    with TestClient(create_app(settings=_settings(), repository=repo)) as cliente:
        html = cliente.get(CAMINHO, params={"municipio": MUNICIPIO}).text

    assert "primeiro ano da série" in html
    assert html.count("sem ano anterior") >= 2  # 2023 da série e a unidade sem yoy


def test_rede_com_serie_sem_linha_no_ano_mas_com_unidade_em_ano_anterior():
    """Rede com série em 2024 e o ano de referência 2025 existente (mat NULL)."""
    serie = [
        rede_serie_municipal_row(nu_ano_censo=2024, mat_rede=3000.0, n_unid=3),
        rede_serie_municipal_row(
            nu_ano_censo=2025,
            mat_rede=None,
            n_unid=3,
            n_unid_com_mat=0,
            n_unid_missing=3,
            qt_mat_privada=172322.0,
            n_escolas_privadas=819,
        ),
    ]
    repo = FakeRepository(rede_serie=serie, rede_unidades=[])
    with TestClient(create_app(settings=_settings(), repository=repo)) as cliente:
        html = cliente.get(CAMINHO, params={"municipio": MUNICIPIO}).text

    assert "sem matrícula publicada" in html
    assert "3 sem matrícula publicada" in html
    assert ">0<" not in html


# -- recorte estadual representativo (51 unidades — máximo real) -------------


def _estadual_representativo(n: int = 51) -> tuple[str, FakeRepository]:
    """HTML do recorte estadual com a maior rede real (`n` unidades)."""
    serie = _serie_estadual()
    serie[-1] = rede_serie_estadual_row(
        nu_ano_censo=2025,
        mat_rede=23217,
        mat_rede_coberta=23217,
        n_unid=n,
        n_unid_com_mat=n,
        n_mun=46,
        n_mun_denominador_nulo=3,
        qt_mat_privada_mg=731981.0,
        cnpj_raiz_mantenedora=RAIZ,
    )
    repo = FakeRepository(
        rede_serie=serie,
        rede_unidades=_unidades_estaduais_representativas(n),
    )
    with TestClient(create_app(settings=_settings(), repository=repo)) as cliente:
        resposta = cliente.get(CAMINHO, params={"recorte": "estado"})
    return resposta.text, repo


def test_estadual_representativa_51_unidades_lista_ranking_e_matriz():
    """Fixture representativa: 1 `li` por unidade e 1 linha por unidade na matriz.

    O máximo observado no dado real é 51 unidades em 46 municípios (SENAI,
    `rede.md` A8); anos anteriores da série mantêm a série de MG.
    """
    html, repo = _estadual_representativo()

    assert _chamadas(repo) == ["get_rede_serie", "get_rede_unidades"]
    assert html.count("<li>") == 51
    assert '<ul class="ranking" id="unidades-rede">' in html
    tbody = re.search(r'<tbody id="corpo-cobertura-rede">(.*?)</tbody>', html, re.S)
    assert tbody is not None
    assert tbody.group(1).count("<tr>") == 51
    assert tbody.group(1).count('class="oferta" data-estado="') == 51 * 7
    assert html.count('<div class="kpi">') == 4
    assert "51 unidades em 46 municípios" in html
    assert "style=" not in html


def test_estadual_representativa_cabe_no_teto_de_html():
    """Critério 9: a maior rede real (51 unidades) cabe no teto de 96 KB."""
    html, _repo = _estadual_representativo()
    tamanho = len(html.encode("utf-8"))

    assert tamanho <= TETO_HTML_BYTES, f"{tamanho} B > {TETO_HTML_BYTES} B"
