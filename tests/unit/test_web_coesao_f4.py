"""Coesão visual F4 (card `t_455cbb25`) — guarda hermética contra regressão.

O plano é `~/hermes/docs/panorama-frontend/coesao-visual.md`. Depois das fases
F0–F3 (shell único, botões/marca, telas internas no padrão da landing), este
arquivo fecha a porta de entrada: qualquer mudança que devolva a divergência de
identidade visual faz o gate hermético falhar. São seis regras:

1. nenhum atributo ``style=`` em template (`src/panorama_api/web/templates/**`);
   a CSP é ``style-src 'self'`` e o inline já foi transcrito para o `app.css`;
2. nenhuma cor literal (``#hex``, ``rgb(``/``rgba(``, ``hsl(``/``hsla(``) nos
   templates; nos CSS próprios (`app.css`, `shell.css`, `landing.css`) só as
   cores da allowlist explícita e comentada abaixo (as `rgba` de sombra e
   overlay já existentes, herdadas da landing/protótipo);
3. toda classe usada nos templates existe em algum CSS servido
   (`prototipo/panorama.css`, `prototipo/panorama-telas.css`, `shell.css`,
   `landing.css`, `app.css`), com allowlist documentada para hook JS;
4. `app.css` não redeclara seletor de componente do protótipo (`.campo*`,
   `.botao*`, `.topo`, `.menu`, `.marca*`, `.painel`, `.tabela`) fora da lista
   fechada abaixo — só os ajustes de contenção/SSR que já vivem lá;
5. `static/prototipo/panorama.css` e `panorama-telas.css` byte-idênticos ao
   panorama-design (sha256 fixado);
6. toda rota web renderizada (landing, `/app/*` e a 404) traz `.lnav` e
   `.rodape` — o shell da F1, reaproveitando a fixture de `test_web_shell`.

Hermético: lê arquivos versionados do checkout e renderiza com `TestClient` +
repositório fake, sem rede, BigQuery ou dataset.
"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from panorama_api.config import Settings
from panorama_api.core.http_cache import HttpCacheMiddleware
from panorama_api.main import create_app
from panorama_api.web import PREFIXO_WEB
from tests.unit.conftest import (
    FakeRepository,
    competidor_row,
    history_row,
    indicator_row,
    market_row,
    municipio_row,
    rede_serie_estadual_row,
    rede_unidade_row,
    school_row,
    share_row,
)

ANOS = (2021, 2022, 2023, 2024, 2025)
ESCOLA = "31000001"
MUNICIPIO = "3106200"
RAIZ_REDE = "03773834"

#: `(rota, status, nome lógico)` — as mesmas rotas da fixture da F1
#: (`test_web_shell.ROTAS`), sem o detalhe de nav que aqui não é usado.
ROTAS = (
    ("/", 200, "landing"),
    ("/app/", 200, "busca"),
    (f"/app/escolas/{ESCOLA}", 200, "ficha"),
    (f"/app/escolas/{ESCOLA}/concorrencia", 200, "concorrencia"),
    (f"/app/comparar?escolas={ESCOLA}", 200, "comparar"),
    ("/app/mercados/", 200, "indice-municipios"),
    (f"/app/mercados/{MUNICIPIO}", 200, "mercado"),
    (f"/app/mercados/{MUNICIPIO}/escolas", 200, "mercado-escolas"),
    ("/app/redes/", 200, "indice-redes"),
    (f"/app/redes/mantenedora/{RAIZ_REDE}?recorte=estado", 200, "rede"),
    ("/app/metodologia", 200, "metodologia"),
    ("/app/rota-que-nao-existe", 404, "404"),
)

WEB = Path(__file__).resolve().parents[2] / "src" / "panorama_api" / "web"
TEMPLATES = WEB / "templates"
STATIC = WEB / "static"

#: Todo template do checkout (telas e parciais), em ordem estável.
TEMPLATE_FILES = tuple(sorted(TEMPLATES.rglob("*.html")))

#: CSS servidos ao navegador (`base.html` e `inicio.html`): protótipo
#: vendorizado, shell, landing e app-only. É a união que a regra 3 consulta.
CSS_SERVIDOS = (
    STATIC / "prototipo" / "panorama.css",
    STATIC / "prototipo" / "panorama-telas.css",
    STATIC / "shell.css",
    STATIC / "landing.css",
    STATIC / "app.css",
)

#: CSS próprios (não vendorizados) — a regra 2 vale para estes.
CSS_PROPIOS = (
    STATIC / "app.css",
    STATIC / "shell.css",
    STATIC / "landing.css",
)

APP_CSS = STATIC / "app.css"

#: Regra 1: atributo `style=` (qualquer caixa). `stylesheet` não casa porque o
#: `\b` + `=` exigem o sinal de igual depois de `style`.
ATRIBUTO_STYLE = re.compile(r"\bstyle\s*=", re.I)

#: Regra 2: cor literal. `#hex` com 3/4/6/8 dígitos (e sem `&` antes, para não
#: confundir entidade HTML `&#8212;`); `rgb(`/`rgba(`/`hsl(`/`hsla(`.
COR_LITERAL = re.compile(
    r"(?<!&)#(?:[0-9a-fA-F]{8}|[0-9a-fA-F]{6}|[0-9a-fA-F]{3,4})\b"
    r"|rgba?\([^)]*\)|hsla?\([^)]*\)",
    re.I,
)

#: Regra 2 — allowlist explícita e comentada das cores literais que restam nos
#: CSS próprios: só `rgba` de sombra/overlay herdadas da landing e do protótipo
#: (o resto do design usa os tokens `--*` do `:root` vendorizado). Chave:
#: `(arquivo, literal canônico sem espaços)`. Qualquer outra cor falha; entrada
#: que sumiu do CSS também falha (a lista só encolhe).
CORES_PERMITIDAS_CSS: dict[tuple[str, str], str] = {
    ("shell.css", "rgba(22,33,29,.55)"): (
        "sombra do header `.lnav[data-compacto=true]` (F1, mesma da landing)"
    ),
    ("shell.css", "rgba(22,33,29,.06)"): (
        "sombra do bevel do `.lnav .selo-data` e do `<summary>` do menu mobile (F1)"
    ),
    ("landing.css", "rgba(22,33,29,.06)"): "sombra de contato `.prancha` (base)",
    ("landing.css", "rgba(22,33,29,.55)"): "sombra profunda `.prancha` (base)",
    ("landing.css", "rgba(22,33,29,.5)"): "sombra profunda `.prancha:hover`",
    ("landing.css", "rgba(22,33,29,.22)"): "véu da `.banda__moldura::before`",
    ("landing.css", "rgba(255,255,255,.045)"): (
        "trama do `.metodo::before` sobre fundo escuro"
    ),
    ("landing.css", "rgba(255,255,255,.16)"): (
        "borda do `.metodo__cabecalho` sobre fundo escuro"
    ),
    ("landing.css", "rgba(255,255,255,.12)"): (
        "bordas de `.regra` e `.marquee` sobre fundo escuro"
    ),
}

#: Regra 3 — classes que só existem como hook JS (não têm regra em CSS) e
#: podem aparecer em `class="…"` de template. Documentar aqui com o motivo;
#: namespaces preferidos: `js-*` para comportamento e `data-*` (atributo, não
#: classe) para estado. Hoje nenhuma: todo hook do app usa `data-*`/id.
HOOKS_JS_PERMITIDOS: dict[str, str] = {}

#: Atributo `class="…"` literal (aspas duplas ou simples).
CLASSE_ATTR = re.compile(r"""class\s*=\s*(["'])(.*?)\1""", re.S)
JINJA_EXPR = re.compile(r"{{.*?}}", re.S)
JINJA_BLOCO = re.compile(r"{%.*?%}", re.S)

#: Seletor de classe `.nome` (prelúdios de CSS, sem comentários).
SELETOR_CLASSE = re.compile(r"\.(-?[A-Za-z_][A-Za-z0-9_-]*)")

COMENTARIO_CSS = re.compile(r"/\*.*?\*/", re.S)

#: Regra 4: componente do protótipo citado no seletor. `.campo*`, `.botao*` e
#: `.marca*` são prefixos (modificadores `--`/`__` inclusos); `.topo`, `.menu`,
#: `.painel` e `.tabela` são exatos (`.tabela-rolagem` não entra).
COMPONENTE_PROTOTIPO = re.compile(
    r"\.(?:campo|botao|marca)[A-Za-z0-9_-]*"
    r"|\.(?:topo|menu|painel|tabela)(?![A-Za-z0-9_-])"
)

#: Regra 4 — lista fechada dos seletores de componente do protótipo que o
#: `app.css` declara hoje. Cada um só existe por ajuste de SSR/contenção que o
#: bloco vendorizado não cobre; declaração visual nova é proibida (vai para o
#: shell/protótipo). A lista só encolhe: se o seletor sumir do `app.css`, a
#: entrada sai daqui no mesmo PR.
SELETORES_APP_CSS_PERMITIDOS: dict[str, str] = {
    ".campo input[type=\"search\"]": (
        "só `min-width: 0` no grid do `.formulario` (borda/estado do protótipo)"
    ),
    ".campo select": "só `min-width: 0` no grid do `.formulario`",
    ".campo--acao": "modificador app-only da coluna do botão (não existe no protótipo)",
    ".tabela th.nome-escola": "largura da coluna Nome das tabelas do SSR",
    ".tabela td.nome-escola": "quebra da coluna Nome das tabelas do SSR",
    ".tabela td[data-valor]": (
        "alinhamento numérico do atributo SSR `data-valor` (o protótipo usa `.num`)"
    ),
    ".tabela tbody th[data-valor]": "mesmo alinhamento do `th[data-valor]` do SSR",
    ".tabela th[data-tipo=\"numero\"]": "alinhamento do `th` numérico antes da seta",
    ".tabela .sec": (
        "regra da classe `.sec` do DOM do protótipo, sem CSS vendorizado"
    ),
    ".tabela tbody tr:target": "realce da linha alvo (`#ancora`) nas tabelas",
    ".tabela tbody tr:target > *:first-child": "marcador do alvo na linha `:target`",
    ".painel": "só `min-width: 0` (contenção na grade `.duas-col`)",
}

#: Regra 5 — sha256 dos CSS vendorizados. `panorama.css` e `panorama-telas.css`
#: são cópias byte a byte de `panorama-design/assets/css/` (decisão 9 do
#: plano); atualizar o design é card próprio.
SHA256_PROTOTIPO: dict[str, str] = {
    "panorama.css": "9f1b44a481f89080401efa596a5d3e37950a5faa8d86c32ff789cba5c3996f32",
    "panorama-telas.css": "d281970bb02741a06e5336379b4e13e3da1528b7812e2f52f671f043d1c46605",
}


def _canonico(literal: str) -> str:
    """Literal de cor canônico: sem espaços, caixa baixa."""
    return re.sub(r"\s+", "", literal).lower()


def _css_sem_comentario(caminho: Path) -> str:
    texto = caminho.read_text(encoding="utf-8")
    return COMENTARIO_CSS.sub(
        lambda m: "\n" * m.group(0).count("\n"), texto
    )


def _preludios_de_seletor(caminho: Path) -> list[str]:
    """Textos antes de cada `{` que não sejam at-rules (`@media`, `@font-face`).

    Varredura por chaves: o que está entre `}`/`{`/início e o próximo `{` é o
    prelúdio; o interior do bloco (declarações) é descartado. Assim valores
    como `0.5rem`, `url("…woff2")` e comentários não viram "classe".
    """
    texto = _css_sem_comentario(caminho)
    preludios: list[str] = []
    buffer: list[str] = []
    for caractere in texto:
        if caractere == "{":
            preludio = "".join(buffer).strip()
            if preludio and not preludio.startswith("@"):
                preludios.append(preludio)
            buffer = []
        elif caractere == "}":
            buffer = []
        else:
            buffer.append(caractere)
    return preludios


def _classes_de_css(caminho: Path) -> set[str]:
    classes: set[str] = set()
    for preludio in _preludios_de_seletor(caminho):
        classes.update(SELETOR_CLASSE.findall(preludio))
    return classes


def _classes_usadas_nos_templates() -> dict[str, list[str]]:
    """`classe -> [templates que a usam]`, só de `class="…"` literal.

    Trechos Jinja (`{{ … }}`/`{% … %}`) saem do valor antes de partir por
    espaço, como em `test_classes_prototipo`: classe condicional de expressão
    Jinja não é literal no template.
    """
    usadas: dict[str, list[str]] = {}
    for caminho in TEMPLATE_FILES:
        texto = caminho.read_text(encoding="utf-8")
        relativo = caminho.relative_to(TEMPLATES).as_posix()
        for _aspas, valor in CLASSE_ATTR.findall(texto):
            sem_jinja = JINJA_BLOCO.sub("", JINJA_EXPR.sub("", valor))
            for token in sem_jinja.split():
                usadas.setdefault(token, []).append(relativo)
    return usadas


def _settings() -> Settings:
    return Settings(
        bq_project="panorama-escola-staging",
        bq_dataset="panorama_serving",
        bq_location="us-central1",
        max_bytes_billed=256 * 1024 * 1024,
        validate_schema_on_startup=False,
        contract_version="mvp-3",
        data_version="dev",
        app_anos_disponiveis=",".join(str(ano) for ano in ANOS),
    )


@pytest.fixture
def repo() -> FakeRepository:
    """Repositório fake da fixture da F1 (`test_web_shell.shell_repo`)."""
    return FakeRepository(
        municipios=[municipio_row()],
        schools=[school_row(co_entidade=ESCOLA)],
        history=[history_row(co_entidade=ESCOLA, nu_ano_censo=ano) for ano in ANOS],
        indicators=[indicator_row(co_entidade=ESCOLA, nu_ano_censo=2025)],
        competidores=[competidor_row(co_entidade=ESCOLA, nu_ano_censo=2025)],
        markets=[market_row(nu_ano_censo=ano, etapa="bas") for ano in ANOS],
        share=[share_row(nu_ano_censo=ano) for ano in ANOS],
        rede_serie=[rede_serie_estadual_row()],
        rede_unidades=[rede_unidade_row()],
    )


@pytest.fixture
def cliente(repo: FakeRepository) -> TestClient:
    app = create_app(settings=_settings(), repository=repo)
    with TestClient(app) as test_client:
        yield test_client


def _limpar_cache_de_paginas(cliente: TestClient) -> None:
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


def _abrir(cliente: TestClient, caminho: str, status: int) -> str:
    _limpar_cache_de_paginas(cliente)
    resposta = cliente.get(
        caminho, headers={"Accept-Encoding": "identity", "Accept": "text/html"}
    )
    assert resposta.status_code == status, (caminho, resposta.status_code)
    assert resposta.headers["content-type"].startswith("text/html"), caminho
    return resposta.text


# -- 1. nenhum atributo `style=` nos templates --------------------------------


@pytest.mark.parametrize(
    "template",
    TEMPLATE_FILES,
    ids=lambda caminho: caminho.relative_to(TEMPLATES).as_posix(),
)
def test_template_nao_usa_atributo_style(template: Path):
    texto = template.read_text(encoding="utf-8")
    achados = [
        f"linha {numero}: {linha.strip()}"
        for numero, linha in enumerate(texto.splitlines(), start=1)
        if ATRIBUTO_STYLE.search(linha)
    ]

    assert not achados, (
        f"{template.name}: atributo `style=` voltou ao template (a CSP é "
        f"`style-src 'self'`; use classe no CSS servido): " + "; ".join(achados)
    )


# -- 2. nenhuma cor literal nos templates / só allowlist nos CSS próprios -----


@pytest.mark.parametrize(
    "template",
    TEMPLATE_FILES,
    ids=lambda caminho: caminho.relative_to(TEMPLATES).as_posix(),
)
def test_template_nao_usa_cor_literal(template: Path):
    texto = template.read_text(encoding="utf-8")
    achados = sorted(
        {
            f"linha {numero}: {achado}"
            for numero, linha in enumerate(texto.splitlines(), start=1)
            for achado in COR_LITERAL.findall(linha)
        }
    )

    assert not achados, (
        f"{template.name}: cor literal no template (use token `var(--…)` ou "
        f"o CSS servido): " + "; ".join(achados)
    )


@pytest.mark.parametrize("css", CSS_PROPIOS, ids=lambda caminho: caminho.name)
def test_css_proprio_so_usa_cor_literal_da_allowlist(css: Path):
    texto = css.read_text(encoding="utf-8")
    encontradas = {_canonico(m) for m in COR_LITERAL.findall(texto)}
    permitidas = {
        literal
        for (arquivo, literal) in CORES_PERMITIDAS_CSS
        if arquivo == css.name
    }

    extras = sorted(encontradas - permitidas)
    assert not extras, (
        f"{css.name}: cor literal fora da allowlist `CORES_PERMITIDAS_CSS` "
        f"(use token `var(--…)` ou justifique na allowlist): {extras}"
    )

    obsoletas = sorted(permitidas - encontradas)
    assert not obsoletas, (
        f"{css.name}: allowlist tem cor que não existe mais no CSS "
        f"(remover a entrada): {obsoletas}"
    )


# -- 3. toda classe dos templates existe em CSS servido -----------------------


def test_toda_classe_dos_templates_existe_em_css_servido():
    classes_css: set[str] = set()
    for css in CSS_SERVIDOS:
        classes_css.update(_classes_de_css(css))
    assert classes_css, "nenhum seletor de classe nos CSS servidos?"

    servidas = classes_css | set(HOOKS_JS_PERMITIDOS)
    usadas = _classes_usadas_nos_templates()

    faltando = {
        classe: sorted(set(origens))
        for classe, origens in usadas.items()
        if classe not in servidas
    }
    assert not faltando, (
        "classe usada em template sem regra em CSS servido "
        "(`prototipo/*`, `shell.css`, `landing.css`, `app.css`) e sem entrada "
        "em `HOOKS_JS_PERMITIDOS`: "
        + "; ".join(f".{classe} ({', '.join(origens)})" for classe, origens in sorted(faltando.items()))
    )


def test_allowlist_de_hooks_js_nao_guarda_entrada_obsoleta():
    usadas = _classes_usadas_nos_templates()
    obsoletas = sorted(
        classe for classe in HOOKS_JS_PERMITIDOS if classe not in usadas
    )
    assert not obsoletas, (
        "entrada de `HOOKS_JS_PERMITIDOS` sem uso em template (remover): "
        f"{obsoletas}"
    )


# -- 4. app.css não redeclara componentes do protótipo ------------------------


def test_app_css_nao_redeclara_componentes_do_prototipo():
    encontrados: set[str] = set()
    for preludio in _preludios_de_seletor(APP_CSS):
        for parte in preludio.split(","):
            seletor = " ".join(parte.split())
            if COMPONENTE_PROTOTIPO.search(seletor):
                encontrados.add(seletor)

    extras = sorted(encontrados - set(SELETORES_APP_CSS_PERMITIDOS))
    assert not extras, (
        "app.css declara seletor de componente do protótipo fora da lista "
        "fechada `SELETORES_APP_CSS_PERMITIDOS` (componente vive no "
        f"protótipo/shell): {extras}"
    )

    obsoletos = sorted(set(SELETORES_APP_CSS_PERMITIDOS) - encontrados)
    assert not obsoletos, (
        "entrada da lista fechada do app.css sem seletor correspondente "
        f"(remover): {obsoletos}"
    )


# -- 5. CSS vendorizado com sha256 fixado ------------------------------------

_CSS_PROTOTIPO = STATIC / "prototipo"


@pytest.mark.parametrize("nome", sorted(SHA256_PROTOTIPO))
def test_css_do_prototipo_byte_a_byte_com_o_design(nome: str):
    conteudo = (_CSS_PROTOTIPO / nome).read_bytes()
    digest = hashlib.sha256(conteudo).hexdigest()

    assert digest == SHA256_PROTOTIPO[nome], (
        f"static/prototipo/{nome} divergiu do panorama-design "
        f"(sha256 {digest} != {SHA256_PROTOTIPO[nome]})"
    )


# -- 6. toda rota renderizada traz `.lnav` e `.rodape` -------------------------


@pytest.mark.parametrize(("caminho", "status", "nome"), ROTAS)
def test_toda_rota_renderizada_tem_lnav_e_rodape(
    cliente: TestClient, caminho: str, status: int, nome: str
):
    html = _abrir(cliente, caminho, status)

    assert re.search(r'class="[^"]*\blnav\b[^"]*"', html), (
        f"{nome}: rota renderizada sem o header `.lnav` do shell único"
    )
    assert re.search(r'class="[^"]*\brodape\b[^"]*"', html), (
        f"{nome}: rota renderizada sem o rodapé `.rodape` global"
    )
    assert html.count('<header class="lnav"') == 1, nome
    assert html.count('<footer class="rodape"') == 1, nome
