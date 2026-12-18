"""Sincronia do CSS do protótipo 15/12 (card V9-E0 `t_7367219a`).

O `panorama.css` vendorizado foi ressincronizado byte a byte com o design e
ganhou 94 linhas (zero removidas): regras das classes novas da ficha da escola
(`.presenca*`, `.estado*`, `.flag*`, `.legenda-estados`,
`table.tabela--rendimento|--eficiencia|--mudancas`, `tr.linha-bas`,
`.grupos-oferta--duas`, `.grupo-oferta dd.cad-dd`, `.localizacao*`,
`.painel--reservado`, `.slot-reservado*`).

Estas classes ainda NÃO são usadas por nenhuma outra tela — exceto as
compartilhadas com o mercado desde o V7-B2 (`.estado*` e `.legenda-estados`,
D0 do protótipo): o teste varre os templates de busca, mercado, índice de
municípios, metodologia, erro, início, comparar e parciais e falha se alguma
outra classe da ficha vazar para lá — assim uma mudança futura no CSS
compartilhado não altera silenciosamente as outras telas.
"""

from __future__ import annotations

import re
from pathlib import Path

TEMPLATES = (
    Path(__file__).resolve().parents[2]
    / "src"
    / "panorama_api"
    / "web"
    / "templates"
)
CSS_PROTOTIPO = TEMPLATES.parent / "static" / "prototipo" / "panorama.css"

#: Classes introduzidas no CSS do protótipo 15/12 (delta +94 linhas, 0
#: removidas). Todas pertencem à ficha da escola (V9-E1 em diante).
CLASSES_NOVAS_DA_FICHA = frozenset(
    {
        "cad-dd",
        "estado",
        "estado__marca",
        "flag",
        "flag__marca",
        "grupos-oferta--duas",
        "legenda-estados",
        "linha-bas",
        "localizacao",
        "localizacao__acao",
        "localizacao__coord",
        "localizacao__nota",
        "localizacao__rotulo",
        "painel--reservado",
        "presenca",
        "presenca__lista",
        "presenca__nome",
        "presenca__titulo",
        "slot-reservado",
        "slot-reservado__selo",
        "slots-reservados",
        "tabela--eficiencia",
        "tabela--mudancas",
        "tabela--rendimento",
    }
)

#: Classes da ficha que passaram a ser **compartilhadas com o mercado** no
#: V7-B2 (D0 do protótipo): `.estado*` e `.legenda-estados` agora são o
#: componente de estado usado pela ficha e por `#razao-agregada` (macro
#: `span_estado` em `partials/macros.html`). Continuam no CSS e no conjunto
#: acima, mas não contam como vazamento para o mercado.
CLASSES_COMPARTILHADAS_FICHA_MERCADO = frozenset(
    {"estado", "estado__marca", "legenda-estados"}
)

#: Templates das outras telas (a ficha da escola fica de fora).
OUTRAS_TELAS = (
    "busca.html",
    "mercado.html",
    "mercados_indice.html",
    "metodologia.html",
    "erro.html",
    "inicio.html",
    "comparar.html",
)

CLASS_ATTR = re.compile(r'class="([^"]*)"')
CLASS_SELECTOR = re.compile(r"\.([A-Za-z_][A-Za-z0-9_-]*)")


def _tokens_de_classe(html: str) -> set[str]:
    tokens: set[str] = set()
    for valor in CLASS_ATTR.findall(html):
        tokens.update(valor.split())
    return tokens


def _classes_do_css() -> set[str]:
    return set(CLASS_SELECTOR.findall(CSS_PROTOTIPO.read_text(encoding="utf-8")))


def test_css_novo_declara_as_classes_da_ficha():
    definidas = _classes_do_css()
    faltando = sorted(CLASSES_NOVAS_DA_FICHA - definidas)
    assert faltando == [], f"classes da ficha ausentes no CSS: {faltando}"


def test_outras_telas_nao_usam_nenhuma_classe_nova_da_ficha():
    alvos = [TEMPLATES / nome for nome in OUTRAS_TELAS]
    alvos.extend(sorted((TEMPLATES / "partials").glob("*.html")))
    assert all(caminho.exists() for caminho in alvos), alvos

    vazamentos: dict[str, list[str]] = {}
    classes_da_ficha = (
        CLASSES_NOVAS_DA_FICHA - CLASSES_COMPARTILHADAS_FICHA_MERCADO
    )
    for caminho in alvos:
        usadas = _tokens_de_classe(caminho.read_text(encoding="utf-8"))
        achadas = sorted(usadas & classes_da_ficha)
        if achadas:
            vazamentos[caminho.name] = achadas

    assert vazamentos == {}, f"classes novas da ficha em outras telas: {vazamentos}"
