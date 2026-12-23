"""Consultas da v1 — allowlist fixa no código.

Regras (contrato §0):
- nenhum nome de tabela/coluna/ordenação vem do cliente;
- todo valor vindo do cliente entra como parâmetro (`@nome`);
- `LIMIT`/`OFFSET` são inteiros já validados (`int` computado, nunca texto do cliente);
- `has_more` via `LIMIT L+1` — sem `COUNT(*)`.
"""

from __future__ import annotations

from typing import Any, Callable, Final

from panorama_api.contract import ETAPAS_RAZAO_APROX
from panorama_api.core.texto import normalizar_busca
from panorama_api.repositories.expected_schema import EXPECTED_COLUMNS, FLAGS_MUDANCA

TableRef = Callable[[str], str]
Params = list[tuple[str, str, Any]]


def _columns(table: str, *, exclude: frozenset[str] = frozenset()) -> str:
    return ", ".join(col for col in EXPECTED_COLUMNS[table] if col not in exclude)


#: Colunas publicadas em `dim_escola` que só o detalhe expõe (`t_eed1c14b`).
#: A lista (`/v1/schools`) mantém a projeção de 25 colunas: expor estas lá
#: mudaria o contrato da lista (fora do escopo do card) e encareceria a busca.
DIM_ESCOLA_DETAIL_ONLY: Final = frozenset(
    {
        "co_uf",
        "co_distrito",
        "tp_localizacao_diferenciada",
        "nu_cnpj_escola_privada",
        "cnpj_completo_mantenedora",
        "is_cnpj_mantenedora_missing",
    }
)
#: `no_escola_busca` é coluna de filtro, não campo de resposta: fica fora das
#: duas projeções (a busca custa o mesmo com ou sem ela no `SELECT` — o `WHERE`
#: já obriga a ler a coluna; ver `dry_run_templates.py`, `t_b69acec0`).
DIM_ESCOLA_SELECT: Final = _columns(
    "dim_escola", exclude=DIM_ESCOLA_DETAIL_ONLY | {"no_escola_busca"}
)
#: Projeção do detalhe (`GET /v1/schools/{co_entidade}`): as 31 colunas
#: publicadas que são campo de resposta (`no_escola_busca` é filtro).
DIM_ESCOLA_DETAIL_SELECT: Final = _columns(
    "dim_escola", exclude=frozenset({"no_escola_busca"})
)
#: `/history` projeta o mart sem as flags de mudança (`A5`): elas têm rota
#: própria (`/evolution`) com projeção dedicada e não ampliam o custo do
#: histórico, que é um endpoint distinto.
MART_ESCOLA_SELECT: Final = _columns(
    "mart_escola", exclude=frozenset({"is_mg", *FLAGS_MUDANCA})
)
MART_ESCOLA_INDICADORES_SELECT: Final = _columns("mart_escola_indicadores")
MART_COMPETIDORES_SELECT: Final = _columns("mart_competidores")
#: ENEM por escola (`mart_escola_resultado`, card `t_1a065e57`): as 18 colunas
#: publicadas, derivadas do schema esperado. Pass-through — nenhuma média
#: composta, nenhum arredondamento e nenhum `COALESCE` (NULL ≠ 0).
MART_ESCOLA_RESULTADO_SELECT: Final = _columns("mart_escola_resultado")
#: Potencial do entorno (`mart_potencial_escola`, card `t_1a424fa7`): 15 das
#: 16 colunas publicadas. `is_geocode_utilizavel` é redundante com
#: `status_estimativa` (o mart já deriva o estado) e não é campo de resposta —
#: fica fora da projeção, mas continua validada no boot (`EXPECTED_COLUMNS`).
MART_POTENCIAL_ESCOLA_SELECT: Final = _columns(
    "mart_potencial_escola", exclude=frozenset({"is_geocode_utilizavel"})
)
MART_MERCADO_SELECT: Final = _columns("mart_mercado")
MART_CONCENTRACAO_SELECT: Final = _columns("mart_concentracao")
#: Contexto municipal (`t_d070bbf0`): as 29 colunas publicadas. A projeção é
#: derivada do schema esperado — nenhuma coluna é somada ou recalculada aqui.
MART_CONTEXTO_MUNICIPIO_SELECT: Final = _columns("mart_contexto_municipio")
#: Referência nacional da POF (`dim_razao_educacao`, card `t_38ccca44`): as 31
#: colunas publicadas, sem allowlist paralela. A razão despesa-educação/renda e
#: os limites equivalentes em SM vêm calculados do serving — nada é somado,
#: agrupado ou arredondado aqui (NULL ≠ 0).
DIM_RAZAO_EDUCACAO_SELECT: Final = _columns("dim_razao_educacao")
#: Trava da lista plana de `dim_razao_educacao`: o grão publicado é
#: `(edicao, classe_ordem)` — 14 linhas (2 edições × 7 classes). Não é
#: paginação (o endpoint não tem `page`): é só o teto que impede uma resposta
#: ilimitada se a dimensão crescer sem revisão do contrato.
RAZAO_EDUCACAO_ROW_CAP: Final = 100

DIM_MANTENEDORA_SELECT: Final = _columns("dim_mantenedora")
#: Geolocalização: 13 colunas na dimensão, 11 expostas (D2 do `A3`).
#: `address_hash` é auditoria interna e `is_current` é constante (`1`) na
#: dimensão corrente — nenhum dos dois vira campo de resposta.
DIM_ESCOLA_GEO_SELECT: Final = _columns(
    "dim_escola_geolocalizacao", exclude=frozenset({"address_hash", "is_current"})
)
SHARE_SELECT: Final = (
    ", ".join(f"s.{col}" for col in EXPECTED_COLUMNS["mart_market_share"])
    + ", m.no_grupo, m.razao_social"
)


def search_schools(
    fq: TableRef,
    *,
    q: str | None,
    co_entidade: str | None,
    co_municipio: str | None,
    tp_dependencia: str | None,
    apenas_ativas: bool,
    limit: int,
    offset: int,
) -> tuple[str, Params]:
    clauses = ["sg_uf = 'MG'"]
    params: Params = []

    if q is not None:
        # BigQuery Standard SQL não aceita a cláusula ESCAPE do LIKE; `STRPOS`
        # faz busca literal de substring ("contém") sem curingas — `%` e `_` do
        # termo são tratados como texto, não como wildcard.
        # A coluna `no_escola_busca` já vem normalizada do serving (macro
        # `no_escola_busca` do dbt: upper + sem acento + espaços colapsados);
        # o termo é normalizado em Python pela mesma regra (`core/texto.py`),
        # por isso nada de `LOWER`/`NORMALIZE` no SQL.
        clauses.append("STRPOS(no_escola_busca, @q) > 0")
        params.append(("q", "STRING", normalizar_busca(q)))
    if co_entidade is not None:
        clauses.append("co_entidade = @co_entidade")
        params.append(("co_entidade", "STRING", co_entidade))
    if co_municipio is not None:
        clauses.append("co_municipio = @co_municipio")
        params.append(("co_municipio", "STRING", co_municipio))
    if tp_dependencia is not None:
        clauses.append("tp_dependencia = @tp_dependencia")
        params.append(("tp_dependencia", "STRING", tp_dependencia))
    if apenas_ativas:
        clauses.append("tp_situacao_funcionamento = '1'")

    sql = (
        f"SELECT {DIM_ESCOLA_SELECT}\n"
        f"FROM {fq('dim_escola')}\n"
        f"WHERE {' AND '.join(clauses)}\n"
        "ORDER BY (no_entidade IS NULL), no_entidade, co_entidade\n"
        f"LIMIT {limit + 1} OFFSET {offset}"
    )
    return sql, params


def school_detail(fq: TableRef, *, co_entidade: str) -> tuple[str, Params]:
    """Linha corrente de `dim_escola` para `GET /v1/schools/{co_entidade}`.

    Uma linha por escola (último ano observado) e projeção das **31** colunas
    servidas. O recorte `sg_uf = 'MG'` faz a escola fora de MG não ter linha —
    a API responde 404, nunca 200 com `null`s (D7). Sem agregação: `n_anos_serie`
    e os anos de primeiro/último registro já vêm prontos da dimensão (D8).
    """
    sql = (
        f"SELECT {DIM_ESCOLA_DETAIL_SELECT}\n"
        f"FROM {fq('dim_escola')}\n"
        "WHERE co_entidade = @co_entidade AND sg_uf = 'MG'\n"
        "LIMIT 1"
    )
    return sql, [("co_entidade", "STRING", co_entidade)]


#: Listagem do recorte da busca web (card `t_6a9f6b6f`, decisões V6-P4).
#: Allowlists fixas: o cliente escolhe a **chave**, nunca a coluna/direção SQL.
#: Coluna de ordenação → expressão SQL (aliases `e` = dim_escola, `i` = indicadores).
ORDENACAO_RECORTE: Final[dict[str, str]] = {
    "nome": "e.no_entidade",
    "municipio": "e.no_municipio",
    "dependencia": "e.tp_dependencia",
    "matricula": "i.qt_mat_bas",
    "share": "i.share_privado_pct",
    "variacao": "i.crescimento_yoy_pct",
    "situacao": "e.tp_situacao_funcionamento",
}
DIRECOES_RECORTE: Final[dict[str, str]] = {"asc": "ASC", "desc": "DESC"}
#: Etapa ofertada → coluna de oferta de `dim_escola` (1 = oferta a etapa).
ETAPAS_RECORTE: Final[dict[str, str]] = {
    "creche": "of_creche",
    "pre": "of_pre",
    "fund_ai": "of_fund_ai",
    "fund_af": "of_fund_af",
    "med": "of_med",
}
#: Situação de funcionamento (código INEP): 1 Em atividade, 2 Paralisada.
SITUACOES_RECORTE: Final = frozenset({"1", "2"})
RECORTE_SELECT: Final = (
    "e.co_entidade, e.no_entidade, e.co_municipio, e.no_municipio, "
    "e.tp_dependencia, e.tp_situacao_funcionamento, "
    "i.qt_mat_bas, i.is_qt_mat_bas_missing, i.share_privado_pct, i.crescimento_yoy_pct"
)


def escolas_recorte(
    fq: TableRef,
    *,
    ano: int,
    q: str | None,
    co_municipio: str | None,
    etapa: str | None,
    situacao: str | None,
    ordem: str,
    direcao: str,
    limit: int,
    offset: int,
) -> tuple[str, Params]:
    """Recorte da busca web: `dim_escola` LEFT JOIN indicadores do ano.

    LEFT JOIN (decisão b): o universo é o de `dim_escola` inteiro — escola
    pública ou paralisada continua listada, com as métricas NULL (`sem dado`).
    Toda ordenação usa ``NULLS LAST`` (decisão d) e desempata por
    `co_entidade`, para a paginação por offset ser determinística.
    """
    coluna = ORDENACAO_RECORTE[ordem]
    sentido = DIRECOES_RECORTE[direcao]
    clauses = ["e.sg_uf = 'MG'"]
    params: Params = [("ano", "INT64", ano)]

    if q is not None:
        clauses.append("STRPOS(LOWER(e.no_entidade), @q) > 0")
        params.append(("q", "STRING", q.lower()))
    if co_municipio is not None:
        clauses.append("e.co_municipio = @co_municipio")
        params.append(("co_municipio", "STRING", co_municipio))
    if etapa is not None:
        clauses.append(f"e.{ETAPAS_RECORTE[etapa]} = 1")
    if situacao is not None:
        if situacao not in SITUACOES_RECORTE:
            raise ValueError(f"situação fora da allowlist: {situacao!r}")
        clauses.append("e.tp_situacao_funcionamento = @situacao")
        params.append(("situacao", "STRING", situacao))

    sql = (
        f"SELECT {RECORTE_SELECT}\n"
        f"FROM {fq('dim_escola')} AS e\n"
        f"LEFT JOIN {fq('mart_escola_indicadores')} AS i\n"
        "  ON i.co_entidade = e.co_entidade AND i.nu_ano_censo = @ano\n"
        f"WHERE {' AND '.join(clauses)}\n"
        f"ORDER BY {coluna} {sentido} NULLS LAST, e.co_entidade ASC\n"
        f"LIMIT {limit + 1} OFFSET {offset}"
    )
    return sql, params


def school_history(
    fq: TableRef,
    *,
    co_entidade: str,
    ano_inicio: int | None,
    ano_fim: int | None,
) -> tuple[str, Params]:
    clauses = ["co_entidade = @co_entidade", "is_mg = TRUE"]
    params: Params = [("co_entidade", "STRING", co_entidade)]
    if ano_inicio is not None:
        clauses.append("nu_ano_censo >= @ano_inicio")
        params.append(("ano_inicio", "INT64", ano_inicio))
    if ano_fim is not None:
        clauses.append("nu_ano_censo <= @ano_fim")
        params.append(("ano_fim", "INT64", ano_fim))

    sql = (
        f"SELECT {MART_ESCOLA_SELECT}\n"
        f"FROM {fq('mart_escola')}\n"
        f"WHERE {' AND '.join(clauses)}\n"
        "ORDER BY nu_ano_censo ASC"
    )
    return sql, params


#: Projeção mínima do `/evolution` (`A5`, decisão D7): 9 colunas — identificação
#: do ano, a contagem que gera o aviso de metodologia e as 6 flags de mudança.
#: Reusar `MART_ESCOLA_SELECT` projetaria 60+ colunas e inflaria o custo por
#: escola; a série desta rota não precisa de matrícula, rendimento nem geo.
SCHOOL_EVOLUTION_SELECT: Final = (
    "co_entidade, nu_ano_censo, n_etapas_metodologia_incomparavel, "
    + ", ".join(FLAGS_MUDANCA)
)


def school_evolution(fq: TableRef, *, co_entidade: str) -> tuple[str, Params]:
    """Série de flags de mudança de atributo da escola (`mart_escola`).

    Nenhum `COALESCE`: as flags são tri-estado (`NULL` = sem baseline ou oferta
    desconhecida; `FALSE` = igual; `TRUE` = mudou) e `NULL` precisa chegar ao
    JSON como `null` — converter para `FALSE` afirmaria uma comparação que não
    aconteceu. `is_mg` no filtro porque `mart_escola` cobre o Brasil: escola
    fora de MG não tem série neste recorte (404).
    """
    sql = (
        f"SELECT {SCHOOL_EVOLUTION_SELECT}\n"
        f"FROM {fq('mart_escola')}\n"
        "WHERE co_entidade = @co_entidade AND is_mg = TRUE\n"
        "ORDER BY nu_ano_censo ASC"
    )
    return sql, [("co_entidade", "STRING", co_entidade)]


def school_indicators(
    fq: TableRef, *, co_entidade: str, ano: int | None
) -> tuple[str, Params]:
    clauses = ["co_entidade = @co_entidade"]
    params: Params = [("co_entidade", "STRING", co_entidade)]
    if ano is not None:
        clauses.append("nu_ano_censo = @ano")
        params.append(("ano", "INT64", ano))

    sql = (
        f"SELECT {MART_ESCOLA_INDICADORES_SELECT}\n"
        f"FROM {fq('mart_escola_indicadores')}\n"
        f"WHERE {' AND '.join(clauses)}\n"
        "ORDER BY nu_ano_censo ASC"
    )
    return sql, params


#: Etapas fixas da consulta por etapa (constantes de código, nunca do cliente):
#: `prof`/`eja`/`esp` não têm razão alunos/docente no serving.
_ETAPAS_RAZAO_APROX_SQL: Final = ", ".join(
    f"'{etapa}'" for etapa in ETAPAS_RAZAO_APROX
)
#: Projeção derivada do schema esperado (9 colunas): valor aproximado + `tem_*`
#: + as 4 flags D3 exclusivas. Pass-through: nada é somado, arredondado ou
#: convertido aqui (NULL ≠ 0).
FATO_ESCOLA_ETAPA_RAZAO_SELECT: Final = _columns("fato_escola_etapa_ano")


def school_etapa_razao(
    fq: TableRef, *, co_entidade: str, ano: int
) -> tuple[str, Params]:
    """Razão alunos/docente **aproximada** por etapa (`fato_escola_etapa_ano`).

    Grão `(co_entidade, nu_ano_censo, etapa)`: uma linha por etapa pedida. O
    filtro por `nu_ano_censo` é obrigatório — sem ele o scan da view fica acima
    do teto de 256 MB (a tabela é particionada por ano; uma partição custa
    ~218 MB, a série inteira ~1,56 GB e o job falha). O `ano` é resolvido no
    serviço (o pedido em query ou o ano de referência da resposta).
    """
    sql = (
        f"SELECT {FATO_ESCOLA_ETAPA_RAZAO_SELECT}\n"
        f"FROM {fq('fato_escola_etapa_ano')}\n"
        "WHERE co_entidade = @co_entidade AND nu_ano_censo = @ano\n"
        f"  AND etapa IN ({_ETAPAS_RAZAO_APROX_SQL})\n"
        "ORDER BY etapa ASC"
    )
    return sql, [
        ("co_entidade", "STRING", co_entidade),
        ("ano", "INT64", ano),
    ]


def school_competidores(fq: TableRef, *, co_entidade: str) -> tuple[str, Params]:
    sql = (
        f"SELECT {MART_COMPETIDORES_SELECT}\n"
        f"FROM {fq('mart_competidores')}\n"
        "WHERE co_entidade = @co_entidade\n"
        "ORDER BY nu_ano_censo ASC"
    )
    return sql, [("co_entidade", "STRING", co_entidade)]


def school_enem(fq: TableRef, *, co_entidade: str) -> tuple[str, Params]:
    """Resultado do ENEM por escola (`mart_escola_resultado`, grão escola × ano).

    Lista plana ordenada por `nu_ano_censo` ASC, com `sg_uf = 'MG'` literal
    (decisão 7 do card `t_1a065e57`: sem parametrização de UF nesta etapa). A
    consulta é pass-through: o piso N ≥ 10 e as flags (`is_abaixo_n_minimo`,
    `is_sem_participante_enem`) vêm do mart e não são reaplicados aqui. Sem
    `COALESCE` e sem agregação — `NULL` nunca vira `0`.
    """
    sql = (
        f"SELECT {MART_ESCOLA_RESULTADO_SELECT}\n"
        f"FROM {fq('mart_escola_resultado')}\n"
        "WHERE co_entidade = @co_entidade AND sg_uf = 'MG'\n"
        "ORDER BY nu_ano_censo ASC"
    )
    return sql, [("co_entidade", "STRING", co_entidade)]


def school_potencial(
    fq: TableRef, *, co_entidade: str, ano: int | None
) -> tuple[str, Params]:
    """Estimativa de gasto potencial da escola (`mart_potencial_escola`).

    Uma consulta só, sem `JOIN` (`qt_mat_bas` já vem no mart), `ORDER BY
    nu_ano_censo ASC` e filtro de ano opcional (a partição é `nu_ano_censo`):
    com `ano` lê uma partição; sem `ano`, a série inteira (2020–2025). O filtro
    por escola é `co_entidade = @co_entidade`. Pass-through puro: nenhum
    `COALESCE`, nenhuma agregação, nenhum arredondamento — `NULL` sai `null`
    (ausência nunca vira `0`).
    """
    clauses = ["co_entidade = @co_entidade"]
    params: Params = [("co_entidade", "STRING", co_entidade)]
    if ano is not None:
        clauses.append("nu_ano_censo = @ano")
        params.append(("ano", "INT64", ano))

    sql = (
        f"SELECT {MART_POTENCIAL_ESCOLA_SELECT}\n"
        f"FROM {fq('mart_potencial_escola')}\n"
        f"WHERE {' AND '.join(clauses)}\n"
        "ORDER BY nu_ano_censo ASC"
    )
    return sql, params


#: Projeção da consulta de existência (`A3`, decisão D5): **só** `co_entidade`.
#: Projetar a tabela inteira custa dezenas de MB por chamada e inflaria o
#: endpoint `/location` — a resposta só precisa saber se a linha existe.
SCHOOL_EXISTS_SELECT: Final = "co_entidade"


def school_exists_min(fq: TableRef, *, co_entidade: str) -> tuple[str, Params]:
    """A escola existe em MG? Consulta de projeção mínima (uma coluna, `LIMIT 1`).

    Separa 404 de "escola sem coordenada" sem `JOIN`: a existência é checada em
    `mart_escola` (recorte `is_mg`) e a geolocalização vem de outra consulta.

    `mart_escola` — não `dim_escola` — porque o custo aqui é dominado pelo scan
    das colunas do filtro, não pela projeção: em `dim_escola` o filtro por
    `sg_uf` custa ~25,0 MB e não cabe no orçamento de 16 MiB do `/location`
    somado à dimensão geo (~1,9 MB). Alternativa autorizada pelo dono no card
    `t_b721d810` após a medição; a cobertura é idêntica (25 952 escolas MG nas
    duas tabelas, 0 ausentes em `mart_escola`).
    """
    sql = (
        f"SELECT {SCHOOL_EXISTS_SELECT}\n"
        f"FROM {fq('mart_escola')}\n"
        "WHERE co_entidade = @co_entidade AND is_mg = TRUE\n"
        "LIMIT 1"
    )
    return sql, [("co_entidade", "STRING", co_entidade)]


def school_location(fq: TableRef, *, co_entidade: str) -> tuple[str, Params]:
    """Linha de `dim_escola_geolocalizacao` da escola (11 colunas expostas).

    Dimensão corrente: uma linha por `co_entidade`. Nenhum `COALESCE` — escola
    sem coordenada devolve `latitude`/`longitude`/`geom` nulos (R2).
    """
    sql = (
        f"SELECT {DIM_ESCOLA_GEO_SELECT}\n"
        f"FROM {fq('dim_escola_geolocalizacao')}\n"
        "WHERE co_entidade = @co_entidade\n"
        "LIMIT 1"
    )
    return sql, [("co_entidade", "STRING", co_entidade)]


def municipio(fq: TableRef, *, co_municipio: str) -> tuple[str, Params]:
    sql = (
        f"SELECT {_columns('dim_geografia')}\n"
        f"FROM {fq('dim_geografia')}\n"
        "WHERE co_municipio = @co_municipio AND is_mg = TRUE"
    )
    return sql, [("co_municipio", "STRING", co_municipio)]


def contexto_municipio(fq: TableRef, *, co_municipio: str) -> tuple[str, Params]:
    """Contexto populacional e de renda do município (`mart_contexto_municipio`).

    O grão do mart é 1 linha por município × ano de referência; `ORDER BY
    nu_ano_referencia DESC` + `LIMIT 1` devolve a linha mais recente sem
    agregar nada. Nenhum `SUM`/`GROUP BY`/aritmética: `pop_5_14` já vem
    derivada da mart e os demais campos são valores como publicados
    (NULL ≠ 0 — campo sem dado continua `null`, nunca 0).
    """
    sql = (
        f"SELECT {MART_CONTEXTO_MUNICIPIO_SELECT}\n"
        f"FROM {fq('mart_contexto_municipio')}\n"
        "WHERE co_municipio = @co_municipio\n"
        "ORDER BY nu_ano_referencia DESC\n"
        "LIMIT 1"
    )
    return sql, [("co_municipio", "STRING", co_municipio)]


def razao_educacao(fq: TableRef, *, edicao: str | None) -> tuple[str, Params]:
    """Tabela de referência nacional da POF (`dim_razao_educacao`).

    Grão `(edicao, classe_ordem)` — 14 linhas publicadas. Lista plana, sem
    paginação: o `LIMIT` é a trava `RAZAO_EDUCACAO_ROW_CAP` (+1 para o serviço
    detectar estouro), não um `page`. `WHERE edicao = @edicao` só existe quando
    o filtro vem; edição não publicada devolve zero linhas (200 com `data: []`),
    nunca erro. Nenhum `SUM`/`GROUP BY`/aritmética: a razão, os limites em SM e
    as famílias expandidas vêm prontos do serving, e `NULL` continua `NULL`
    (nunca 0).
    """
    clauses: list[str] = []
    params: Params = []
    if edicao is not None:
        clauses.append("edicao = @edicao")
        params.append(("edicao", "STRING", edicao))

    where = f"WHERE {' AND '.join(clauses)}\n" if clauses else ""
    sql = (
        f"SELECT {DIM_RAZAO_EDUCACAO_SELECT}\n"
        f"FROM {fq('dim_razao_educacao')}\n"
        f"{where}"
        "ORDER BY edicao DESC, classe_ordem ASC\n"
        f"LIMIT {RAZAO_EDUCACAO_ROW_CAP + 1}"
    )
    return sql, params


def market(
    fq: TableRef, *, co_municipio: str, ano: int, etapa: str | None
) -> tuple[str, Params]:
    clauses = ["co_municipio = @co_municipio", "nu_ano_censo = @ano"]
    params: Params = [
        ("co_municipio", "STRING", co_municipio),
        ("ano", "INT64", ano),
    ]
    if etapa is not None:
        clauses.append("etapa = @etapa")
        params.append(("etapa", "STRING", etapa))

    sql = (
        f"SELECT {MART_MERCADO_SELECT}\n"
        f"FROM {fq('mart_mercado')}\n"
        f"WHERE {' AND '.join(clauses)}\n"
        "ORDER BY etapa ASC"
    )
    return sql, params


def concentracao(
    fq: TableRef, *, co_municipio: str, ano: int, etapa: str | None
) -> tuple[str, Params]:
    clauses = ["co_municipio = @co_municipio", "nu_ano_censo = @ano"]
    params: Params = [
        ("co_municipio", "STRING", co_municipio),
        ("ano", "INT64", ano),
    ]
    if etapa is not None:
        clauses.append("etapa = @etapa")
        params.append(("etapa", "STRING", etapa))

    sql = (
        f"SELECT {MART_CONCENTRACAO_SELECT}\n"
        f"FROM {fq('mart_concentracao')}\n"
        f"WHERE {' AND '.join(clauses)}\n"
        "ORDER BY etapa ASC, recorte ASC, nivel ASC"
    )
    return sql, params


def market_share(
    fq: TableRef,
    *,
    co_municipio: str,
    ano: int,
    etapa: str,
    entidade_tipo: str,
    limit: int,
    offset: int,
) -> tuple[str, Params]:
    params: Params = [
        ("co_municipio", "STRING", co_municipio),
        ("ano", "INT64", ano),
        ("etapa", "STRING", etapa),
        ("entidade_tipo", "STRING", entidade_tipo),
    ]
    sql = (
        f"SELECT {SHARE_SELECT}\n"
        f"FROM {fq('mart_market_share')} AS s\n"
        f"LEFT JOIN {fq('dim_mantenedora')} AS m\n"
        "  ON m.cnpj_raiz_mantenedora = s.id_entidade\n"
        "WHERE s.co_municipio = @co_municipio\n"
        "  AND s.nu_ano_censo = @ano\n"
        "  AND s.etapa = @etapa\n"
        "  AND s.entidade_tipo = @entidade_tipo\n"
        "ORDER BY (s.mat_entidade IS NULL), s.mat_entidade DESC, s.id_entidade ASC\n"
        f"LIMIT {limit + 1} OFFSET {offset}"
    )
    return sql, params


def dim_mantenedora(fq: TableRef, *, cnpj_raiz: str) -> tuple[str, Params]:
    """Lookup da mantenedora por CNPJ raiz (8 dígitos, STRING — zero à esquerda).

    Devolve **só** as colunas de `dim_mantenedora`: nenhuma contagem ou soma da
    rede é calculada aqui (KPI não pertence à dimensão; `A1` do plano).
    """
    sql = (
        f"SELECT {DIM_MANTENEDORA_SELECT}\n"
        f"FROM {fq('dim_mantenedora')}\n"
        "WHERE cnpj_raiz_mantenedora = @cnpj_raiz\n"
        "LIMIT 1"
    )
    return sql, [("cnpj_raiz", "STRING", cnpj_raiz)]


def mantenedora_share(
    fq: TableRef,
    *,
    cnpj_raiz: str,
    ano: int,
    etapa: str | None,
    co_municipio: str | None,
    limit: int,
    offset: int,
) -> tuple[str, Params]:
    """Market share de uma mantenedora (`A2` do plano).

    Reusa `SHARE_SELECT` e o mesmo `LEFT JOIN` de `dim_mantenedora` de
    `market_share` — não existe segunda forma de montar share (D9).

    `entidade_tipo = 'mantenedora'` é **literal** de código: o filtro não é
    parâmetro de query neste endpoint (D3). `ano` + ao menos um de
    `etapa`/`co_municipio` são obrigatórios: sem o segundo filtro o scan cresce
    sobre a mart inteira (D4). A ordenação é determinística para a paginação por
    offset (`NULLS LAST` escrito como `(col IS NULL), col`).
    """
    if etapa is None and co_municipio is None:
        raise ValueError("etapa ou co_municipio é obrigatório no share de mantenedora")

    clauses = [
        "s.id_entidade = @cnpj_raiz",
        "s.entidade_tipo = 'mantenedora'",
        "s.nu_ano_censo = @ano",
    ]
    params: Params = [
        ("cnpj_raiz", "STRING", cnpj_raiz),
        ("ano", "INT64", ano),
    ]
    if etapa is not None:
        clauses.append("s.etapa = @etapa")
        params.append(("etapa", "STRING", etapa))
    if co_municipio is not None:
        clauses.append("s.co_municipio = @co_municipio")
        params.append(("co_municipio", "STRING", co_municipio))

    sql = (
        f"SELECT {SHARE_SELECT}\n"
        f"FROM {fq('mart_market_share')} AS s\n"
        f"LEFT JOIN {fq('dim_mantenedora')} AS m\n"
        "  ON m.cnpj_raiz_mantenedora = s.id_entidade\n"
        f"WHERE {' AND '.join(clauses)}\n"
        "ORDER BY s.nu_ano_censo DESC, s.etapa ASC, (s.co_municipio IS NULL), "
        "s.co_municipio ASC, s.id_entidade ASC\n"
        f"LIMIT {limit + 1} OFFSET {offset}"
    )
    return sql, params


def rede_serie(
    fq: TableRef, *, cnpj_raiz: str, co_municipio: str | None = None
) -> tuple[str, Params]:
    """Série anual da rede privada ativa em MG (`V7-D R1`), um ponto por ano.

    Porte das consultas `19` (municipal) e `21` (estadual) de
    `rede-evidencia/sql/`, com `etapa = 'bas'` fixa e `NOT is_cnpj_generic` nas
    duas (universo `privadas_ativas_mg`: a raiz genérica fica fora da série).
    Só `@id` (e `@mun` no recorte municipal) são parâmetros.

    Municipal: soma `qt_mat_bas` por ano e `LEFT JOIN mart_mercado` do
    município (`qt_mat_privada`, `n_escolas_privadas`). Estadual: agrega por ano
    depois de agregar por município; numerador coberto (`mat_rede_coberta`) e
    denominador (`qt_mat_privada_mg`) só contam municípios com total privado
    publicado, e `n_mun_denominador_nulo` declara os excluídos. `municipio_maior_*`
    é o município de maior `mat_rede` do ano (`ROW_NUMBER` sobre `rm`; a mesma
    leitura de `mart_escola_indicadores`, com `no_municipio` da linha).

    `LEFT JOIN dim_mantenedora` (card `t_37270563`) expõe `razao_social` na
    mesma consulta (NULL quando a raiz não tem empresa na RFB) — a série e as
    unidades continuam sendo as **duas** consultas do resumo.
    """
    if co_municipio is not None:
        sql = (
            "WITH r AS (\n"
            "  SELECT\n"
            "    nu_ano_censo,\n"
            "    SUM(qt_mat_bas) AS mat_rede,\n"
            "    COUNTIF(qt_mat_bas IS NOT NULL) AS n_unid_com_mat,\n"
            "    COUNT(*) AS n_unid,\n"
            "    COUNTIF(is_qt_mat_bas_missing) AS n_unid_missing\n"
            f"  FROM {fq('mart_escola_indicadores')}\n"
            "  WHERE cnpj_raiz_mantenedora = @id\n"
            "    AND co_municipio = @mun\n"
            "    AND NOT is_cnpj_generic\n"
            "  GROUP BY nu_ano_censo\n"
            ")\n"
            "SELECT r.*, m.qt_mat_privada, m.n_escolas_privadas, g.razao_social\n"
            "FROM r\n"
            f"LEFT JOIN {fq('mart_mercado')} AS m\n"
            "  ON m.nu_ano_censo = r.nu_ano_censo\n"
            "  AND m.co_municipio = @mun\n"
            "  AND m.etapa = 'bas'\n"
            f"LEFT JOIN {fq('dim_mantenedora')} AS g\n"
            "  ON g.cnpj_raiz_mantenedora = @id\n"
            "ORDER BY r.nu_ano_censo"
        )
        return sql, [("id", "STRING", cnpj_raiz), ("mun", "STRING", co_municipio)]

    sql = (
        "WITH r AS (\n"
        "  SELECT nu_ano_censo, co_municipio, no_municipio, qt_mat_bas,\n"
        "    is_qt_mat_bas_missing\n"
        f"  FROM {fq('mart_escola_indicadores')}\n"
        "  WHERE cnpj_raiz_mantenedora = @id\n"
        "    AND NOT is_cnpj_generic\n"
        "),\n"
        "d AS (\n"
        "  SELECT nu_ano_censo, co_municipio, qt_mat_privada, n_escolas_privadas\n"
        f"  FROM {fq('mart_mercado')}\n"
        "  WHERE etapa = 'bas'\n"
        "),\n"
        "rm AS (\n"
        "  SELECT\n"
        "    nu_ano_censo,\n"
        "    co_municipio,\n"
        "    MAX(no_municipio) AS no_municipio,\n"
        "    SUM(qt_mat_bas) AS mat,\n"
        "    COUNT(*) AS n_unid,\n"
        "    COUNTIF(qt_mat_bas IS NOT NULL) AS n_unid_com_mat,\n"
        "    COUNTIF(is_qt_mat_bas_missing) AS n_unid_missing\n"
        "  FROM r\n"
        "  GROUP BY nu_ano_censo, co_municipio\n"
        "),\n"
        "maior AS (\n"
        "  SELECT nu_ano_censo, co_municipio, no_municipio, mat\n"
        "  FROM (\n"
        "    SELECT\n"
        "      nu_ano_censo,\n"
        "      co_municipio,\n"
        "      no_municipio,\n"
        "      mat,\n"
        "      ROW_NUMBER() OVER (\n"
        "        PARTITION BY nu_ano_censo\n"
        "        ORDER BY (mat IS NULL), mat DESC, co_municipio ASC\n"
        "      ) AS rn\n"
        "    FROM rm\n"
        "  )\n"
        "  WHERE rn = 1\n"
        ")\n"
        "SELECT\n"
        "  d.nu_ano_censo,\n"
        "  SUM(rm.mat) AS mat_rede,\n"
        "  SUM(IF(d.qt_mat_privada IS NOT NULL, rm.mat, NULL)) AS mat_rede_coberta,\n"
        "  SUM(rm.n_unid) AS n_unid,\n"
        "  SUM(rm.n_unid_com_mat) AS n_unid_com_mat,\n"
        "  SUM(rm.n_unid_missing) AS n_unid_missing,\n"
        "  COUNT(rm.co_municipio) AS n_mun,\n"
        "  SUM(d.qt_mat_privada) AS qt_mat_privada_mg,\n"
        "  COUNTIF(d.qt_mat_privada IS NULL AND d.n_escolas_privadas > 0)\n"
        "    AS n_mun_denominador_nulo,\n"
        "  MAX(g.razao_social) AS razao_social,\n"
        "  m.co_municipio AS municipio_maior_co_municipio,\n"
        "  m.no_municipio AS municipio_maior_no_municipio,\n"
        "  m.mat AS municipio_maior_mat_rede\n"
        "FROM d\n"
        "LEFT JOIN rm USING (nu_ano_censo, co_municipio)\n"
        "LEFT JOIN maior AS m ON m.nu_ano_censo = d.nu_ano_censo\n"
        f"LEFT JOIN {fq('dim_mantenedora')} AS g\n"
        "  ON g.cnpj_raiz_mantenedora = @id\n"
        "GROUP BY d.nu_ano_censo, m.co_municipio, m.no_municipio, m.mat\n"
        "HAVING COUNT(rm.co_municipio) > 0\n"
        "ORDER BY d.nu_ano_censo"
    )
    return sql, [("id", "STRING", cnpj_raiz)]


def rede_unidades(
    fq: TableRef,
    *,
    cnpj_raiz: str,
    co_municipio: str | None = None,
    ano: int | None = None,
) -> tuple[str, Params]:
    """Unidades da rede no ano com a oferta por etapa (`V7-D R1`).

    Porte das consultas `02` (municipal) e `04` (estadual) de
    `rede-evidencia/sql/`: `mart_escola_indicadores` da rede no ano com
    `LEFT JOIN mart_escola` do ano para `of_*`/`is_oferta_desconhecida`
    (NULL quando a unidade não tem linha na mart — nunca oferta `false`).
    `NOT is_cnpj_generic` nas duas. Ordem `qt_mat_bas DESC NULLS LAST,
    co_entidade ASC` (NULLS LAST escrito como `(qt_mat_bas IS NULL)`).

    Só `@id`, `@mun` (municipal) e `@ano` são parâmetros. O recorte municipal
    projeta também `co_municipio`/`no_municipio` da própria linha de
    indicadores, para o item ter a mesma forma nos dois recortes.
    """
    if ano is None:
        raise ValueError("ano é obrigatório na consulta de unidades da rede")

    colunas = (
        "i.co_entidade, i.no_entidade, i.co_municipio, i.no_municipio,\n"
        "  i.qt_mat_bas, i.is_qt_mat_bas_missing, i.crescimento_yoy_pct,\n"
        "  i.share_privado_pct, i.is_abaixo_porte, i.rank_mat_municipio,\n"
        "  e.of_creche, e.of_pre, e.of_fund_ai, e.of_fund_af, e.of_med,\n"
        "  e.of_prof, e.of_esp, e.is_oferta_desconhecida"
    )
    order = "ORDER BY (i.qt_mat_bas IS NULL), i.qt_mat_bas DESC, i.co_entidade ASC"

    if co_municipio is not None:
        sql = (
            f"SELECT\n  {colunas}\n"
            f"FROM {fq('mart_escola_indicadores')} AS i\n"
            f"LEFT JOIN {fq('mart_escola')} AS e\n"
            "  ON e.co_entidade = i.co_entidade\n"
            "  AND e.nu_ano_censo = i.nu_ano_censo\n"
            "  AND e.co_municipio = @mun\n"
            "  AND e.nu_ano_censo = @ano\n"
            "WHERE i.cnpj_raiz_mantenedora = @id\n"
            "  AND i.co_municipio = @mun\n"
            "  AND i.nu_ano_censo = @ano\n"
            "  AND NOT i.is_cnpj_generic\n"
            f"{order}"
        )
        return sql, [
            ("id", "STRING", cnpj_raiz),
            ("mun", "STRING", co_municipio),
            ("ano", "INT64", ano),
        ]

    sql = (
        f"SELECT\n  {colunas}\n"
        f"FROM {fq('mart_escola_indicadores')} AS i\n"
        f"LEFT JOIN {fq('mart_escola')} AS e\n"
        "  ON e.co_entidade = i.co_entidade\n"
        "  AND e.nu_ano_censo = i.nu_ano_censo\n"
        "  AND e.nu_ano_censo = @ano\n"
        "  AND e.is_mg\n"
        "WHERE i.cnpj_raiz_mantenedora = @id\n"
        "  AND i.nu_ano_censo = @ano\n"
        "  AND NOT i.is_cnpj_generic\n"
        f"{order}"
    )
    return sql, [("id", "STRING", cnpj_raiz), ("ano", "INT64", ano)]


def redes_indice(
    fq: TableRef, *, ano: int, co_municipio: str | None = None
) -> tuple[str, Params]:
    """Índice de redes (`V7-D R3`): redes com mais de uma unidade no ano.

    Porte da consulta `09` de `rede-evidencia/sql/`: `mart_market_share` com
    `entidade_tipo = 'mantenedora'` e `etapa = 'bas'` fixos, agrupada por
    `id_entidade` e filtrada por `HAVING SUM(n_unidades) > 1`. O filtro
    opcional `co_municipio = @mun` entra **antes** do `GROUP BY`/`HAVING`:
    a lista passa a ser das redes com mais de uma unidade no município (71 em
    BH), com o custo da mesma consulta estadual. Ordem
    `(mat_rede IS NULL), mat_rede DESC, id_entidade ASC` (NULLS LAST escrito
    como `(mat_rede IS NULL)`). Só `@ano` (e `@mun` no recorte municipal) são
    parâmetros.

    O `LEFT JOIN dim_mantenedora` traz a razão social da mantenedora na
    Receita Federal (`razao_social`, card `t_37270563`) na **mesma consulta**:
    `NULL` quando a raiz não tem empresa na RFB (a web cai no rótulo do Censo
    `Rede CNPJ <raiz>`); `MAX(m.razao_social)` preserva o `GROUP BY id_entidade`.
    """
    filtro = "  AND co_municipio = @mun\n" if co_municipio is not None else ""
    sql = (
        "SELECT\n"
        "  id_entidade,\n"
        "  SUM(n_unidades) AS n_unid,\n"
        "  COUNT(DISTINCT co_municipio) AS n_mun,\n"
        "  SUM(mat_entidade) AS mat_rede,\n"
        "  MAX(m.razao_social) AS razao_social\n"
        f"FROM {fq('mart_market_share')}\n"
        f"LEFT JOIN {fq('dim_mantenedora')} AS m\n"
        "  ON m.cnpj_raiz_mantenedora = id_entidade\n"
        "WHERE entidade_tipo = 'mantenedora'\n"
        "  AND etapa = 'bas'\n"
        "  AND nu_ano_censo = @ano\n"
        f"{filtro}"
        "GROUP BY id_entidade\n"
        "HAVING SUM(n_unidades) > 1\n"
        "ORDER BY (mat_rede IS NULL), mat_rede DESC, id_entidade ASC"
    )
    params: Params = [("ano", "INT64", ano)]
    if co_municipio is not None:
        params.append(("mun", "STRING", co_municipio))
    return sql, params


def indice_municipios(fq: TableRef, *, ano: int) -> tuple[str, Params]:
    """Índice de municípios (V4-4b): 1 linha por município de MG, etapa `bas` fixa.

    SQL idêntico a `q4b_final.sql`: tabelas via `fq`, ano via `@ano INT64`.
    Os KPIs da página são somas feitas no Python sobre estas linhas.
    """
    sql = (
        "WITH m AS (\n"
        "  SELECT co_municipio, nu_ano_censo, qt_mat_privada, n_escolas_privadas\n"
        f"  FROM {fq('mart_mercado')}\n"
        "  WHERE etapa = 'bas' AND nu_ano_censo IN (@ano, @ano - 1)\n"
        "),\n"
        "c AS (\n"
        "  SELECT co_municipio, share_lider_pct\n"
        f"  FROM {fq('mart_concentracao')}\n"
        "  WHERE etapa = 'bas' AND nu_ano_censo = @ano AND recorte = 'privado' AND nivel = 'escola'\n"
        ")\n"
        "SELECT\n"
        "  a.co_municipio,\n"
        "  a.qt_mat_privada,\n"
        "  b.qt_mat_privada AS qt_mat_privada_anterior,\n"
        "  a.n_escolas_privadas,\n"
        "  SAFE_DIVIDE(a.qt_mat_privada - b.qt_mat_privada, b.qt_mat_privada) * 100 AS variacao_pct,\n"
        "  c.share_lider_pct\n"
        "FROM m AS a\n"
        "LEFT JOIN m AS b\n"
        "  ON b.co_municipio = a.co_municipio AND b.nu_ano_censo = a.nu_ano_censo - 1\n"
        "LEFT JOIN c ON c.co_municipio = a.co_municipio\n"
        "WHERE a.nu_ano_censo = @ano\n"
        "ORDER BY (a.qt_mat_privada IS NULL), a.qt_mat_privada DESC, a.co_municipio"
    )
    return sql, [("ano", "INT64", ano)]


def meta_publicacao(fq: TableRef) -> tuple[str, Params]:
    """Linha única da view de publicação (`meta_publicacao`).

    Sem filtro de cliente e sem `WHERE` de geografia: a view já é o recorte
    (`single_row: true`, derivada de `__publish_pointer`). Nenhuma agregação —
    o run, a geração e os anos vêm prontos (decisão D7).
    """
    sql = f"SELECT {_columns('meta_publicacao')}\nFROM {fq('meta_publicacao')}"
    return sql, []


INFORMATION_SCHEMA_SQL = """
SELECT table_name, column_name, data_type
FROM `{project}.{dataset}.INFORMATION_SCHEMA.COLUMNS`
WHERE table_name IN ({tables})
ORDER BY table_name, ordinal_position
"""
