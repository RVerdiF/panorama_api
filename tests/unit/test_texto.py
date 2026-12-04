"""Casos-âncora da normalização do termo de busca (D5 do card t_b69acec0).

A regra canônica é o macro dbt `no_escola_busca` de `panorama_escola`
(`upper(regexp_replace(trim(strip_accents(coluna)), '\\s+', ' ', 'g'))`).
`core/texto.normalizar_busca` replica essa regra em Python para o termo
digitado pelo cliente. Se um caso abaixo falhar, a divergência é entre o
app e o macro: **não** ajustar a expectativa sem revisar o macro primeiro.
"""

from __future__ import annotations

import pytest

from panorama_api.core.texto import normalizar_busca

#: (entrada do cliente, forma esperada — igual à coluna publicada).
CASOS = [
    # Acento removido (ã/ç/é) e caixa alta.
    ("joão", "JOAO"),
    ("JOÃO", "JOAO"),
    ("JoÃo", "JOAO"),
    ("Ação", "ACAO"),
    ("educação", "EDUCACAO"),
    # Espaços: sobra nas pontas e repetição interna colapsam.
    ("  dom  bosco ", "DOM BOSCO"),
    ("sao   joao\n del rei", "SAO JOAO DEL REI"),
    ("\t dom\t\tbosco \n", "DOM BOSCO"),
    # Hífen, apóstrofo e pontuação continuam literais (só acento/caixa/espaço).
    ("Santo-Ângelo", "SANTO-ANGELO"),
    ("D'Ávila", "D'AVILA"),
    ("E.E. São João", "E.E. SAO JOAO"),
    # Curinga do cliente não vira wildcard: `%` e `_` são texto.
    ("50%_a", "50%_A"),
    # `ª`/`º` não decompõem e o macro também os preserva (verificado contra a
    # coluna publicada: "EMEF PROFª …" -> "EMEF PROFª …").
    ("profª", "PROFª"),
    ("1º grau", "1º GRAU"),
]


@pytest.mark.parametrize(("entrada", "esperado"), CASOS)
def test_normaliza_como_o_macro_no_escola_busca(entrada: str, esperado: str) -> None:
    assert normalizar_busca(entrada) == esperado


@pytest.mark.parametrize(("entrada", "_esperado"), CASOS)
def test_normalizacao_e_idempotente(entrada: str, _esperado: str) -> None:
    uma_vez = normalizar_busca(entrada)
    assert normalizar_busca(uma_vez) == uma_vez


def test_normalizacao_nao_cria_nem_remove_texto() -> None:
    # Sem acento/caixa/espaço a normalizar, o termo sai intacto.
    assert normalizar_busca("ESCOLA MODELO 100") == "ESCOLA MODELO 100"
    assert normalizar_busca("") == ""
