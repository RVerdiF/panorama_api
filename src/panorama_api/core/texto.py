"""Normalização do termo de busca — espelho do macro dbt `no_escola_busca`.

A coluna ``dim_escola.no_escola_busca`` é publicada pelo macro canônico
``panorama_escola/dbt/macros/busca_escola.sql``::

    upper(regexp_replace(trim(strip_accents(coluna)), '\\s+', ' ', 'g'))

O app replica a **mesma** regra para o termo digitado pelo cliente: a coluna
já vem pronta do serving (nenhum ``LOWER``/``NORMALIZE`` é montado em SQL) e,
se as duas regras divergirem, o termo normalizado deixa de casar com a
coluna. Os casos-âncora vivem em ``tests/unit/test_texto.py`` — mudar a regra
aqui exige revisar aquele teste **e** o macro, nesta ordem.
"""

from __future__ import annotations

import re
import unicodedata

#: Mesma classe do ``\s+`` do macro BigQuery: colapsa espaço, tab e quebra.
_ESPACOS = re.compile(r"\s+")


def normalizar_busca(termo: str) -> str:
    """``upper`` + sem acento + espaços colapsados e aparados.

    ``strip_accents`` do macro é reproduzido por normalização NFD seguida da
    remoção das marcas combinantes — mesmo resultado para o alfabeto latino
    publicado pelo INEP (verificado contra a coluna publicada: ``JOÃO``,
    ``AÇÃO``, ``PROFª`` etc.). Sinais diacríticos não decomponíveis (``ª``,
    ``º``) continuam intactos, como no macro.
    """
    decomposto = unicodedata.normalize("NFD", termo)
    sem_acento = "".join(c for c in decomposto if not unicodedata.combining(c))
    return _ESPACOS.sub(" ", sem_acento.strip()).upper()
