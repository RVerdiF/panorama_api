"""Casos de uso de escola: busca, histórico e indicadores."""

from __future__ import annotations

from typing import Any, Final, Mapping

from panorama_api.config import Settings
from panorama_api.contract import (
    DEFINICAO_RETENCAO,
    ETAPAS_RAZAO_APROX,
    FONTE_BASE_MICRODADOS_ENEM,
    NOTAS_EFICIENCIA,
    UNIVERSO_ESCOLAS_MG,
    UNIVERSO_ESCOLAS_PRIVADAS_ATIVAS_EM_MG,
    UNIVERSO_PRIVADAS_ATIVAS_MG,
)
from panorama_api.core.errors import ano_fora_do_contrato, not_found
from panorama_api.repositories.serving import ServingRepository
from panorama_api.schemas.common import avisos_metodologia, build_meta, page_from
from panorama_api.schemas.competitors import (
    Competitors,
    CompetitorsResponse,
    CompetitorItem,
)
from panorama_api.schemas.enem import EnemItem, EnemResponse
from panorama_api.schemas.indicators import (
    Competicao,
    IndicatorItem,
    Indicators,
    IndicatorsResponse,
)
from panorama_api.schemas.schools import (
    Evolution,
    EvolutionItem,
    EvolutionResponse,
    GeoPoint,
    History,
    HistoryItem,
    HistoryResponse,
    LocationResponse,
    School,
    SchoolDetail,
    SchoolDetailResponse,
    SchoolLocation,
    SchoolsResponse,
)
from panorama_api.services.mappers import flags_abaixo_porte, oferta

TABELA_ESCOLA = "dim_escola"
TABELA_HISTORICO = "mart_escola"
TABELA_INDICADORES = "mart_escola_indicadores"
TABELA_COMPETIDORES = "mart_competidores"
TABELA_GEOLOCALIZACAO = "dim_escola_geolocalizacao"
TABELA_EVOLUCAO = "mart_escola"
TABELA_ENEM = "mart_escola_resultado"

#: Universo do ENEM por escola (privadas ativas **com ensino médio** em MG):
#: escola fora dele recebe 404 com este texto no detalhe, como em `/competitors`.
UNIVERSO_ENEM_DETALHE = (
    "não pertence ao universo do ENEM (privadas ativas com ensino médio em MG)"
)

#: Definições semânticas obrigatórias de `meta.definicoes` (decisão 2 do card
#: `t_1a065e57`): piso N ≥ 10; participante ≠ matriculado; ausência explícita ≠
#: zero; cobertura 2024–2025. Nota estática **não** é aviso (`meta.avisos` fica
#: vazio: não há condição dinâmica que gere código).
ENEM_DEFINICOES: Final[dict[str, str]] = {
    "piso_n_minimo": (
        "A média de uma área só é publicada quando há pelo menos 10 "
        "participantes no ano e 10 notas na área (piso N ≥ 10, aplicado no "
        "mart e não reaplicado pela API). Com `qt_participantes` < 10 a linha "
        "sai com `is_abaixo_n_minimo=true` e as médias `null`."
    ),
    "participante_nao_matriculado": (
        "A média é dos participantes do ENEM da escola — quem faltou à prova "
        "não entra. Participante ≠ aluno matriculado; a média é um retrato do "
        "grupo que fez a prova, não índice de valor agregado nem medida de "
        "qualidade de ensino."
    ),
    "ausencia_nao_e_zero": (
        "`is_sem_participante_enem=true` indica ausência explícita de "
        "participante no ano (`qt_participantes=0`, médias `null`): ausência "
        "de participante nunca é nota zero, e ausência de dado em uma área "
        "`null` significa menos de 10 notas na área. Nenhuma média ausente "
        "vira 0."
    ),
    "cobertura": (
        "Cobertura por escola: 2024 e 2025 apenas (antes disso o microdado do "
        "ENEM não identifica a escola). Ano sem fonte não existe na tabela — "
        "não é exibido como 'sem participante'. Só existem as linhas que a API "
        "devolve: não se fabrica um ano ausente."
    ),
    "media_por_area": (
        "As médias são por área — Ciências da Natureza (CN), Ciências Humanas "
        "(CH), Linguagens (LC), Matemática (MT) e Redação —, com o valor e a "
        "precisão publicados pelo mart. Não existe média geral composta e a "
        "API não calcula nem arredonda."
    ),
}

#: Definição obrigatória de `flg_oferta_mudou` (decisão D5 do card `A5`): a
#: comparação de oferta ignora PROF e EJA na transição 2024→2025 (quebra
#: metodológica do INEP), e as flags são tri-estado.
DEFINICAO_FLG_OFERTA_MUDOU = (
    "Compara a oferta de etapas entre anos consecutivos. Na transição "
    "2024→2025 ignora PROF e EJA (quebra metodológica INEP). NULL = sem "
    "baseline (primeiro ano, início da série ou retorno após lacuna) ou oferta "
    "desconhecida em algum dos dois anos; false = comparado e igual; "
    "true = mudou."
)

#: Descrição obrigatória da comparação servida por `/competitors` (card t_318e6f3e):
#: a unidade de comparação é o município e o ano censitário.
DESCRICAO_COMPETIDORES = "Escolas privadas ativas no mesmo município e ano censitário (MG)"


def _school(row: Mapping[str, Any]) -> School:
    return School(
        co_entidade=row["co_entidade"],
        no_entidade=row.get("no_entidade"),
        co_municipio=row.get("co_municipio"),
        no_municipio=row.get("no_municipio"),
        sg_uf=row.get("sg_uf"),
        tp_dependencia=row.get("tp_dependencia"),
        tp_categoria_escola_privada=row.get("tp_categoria_escola_privada"),
        tp_localizacao=row.get("tp_localizacao"),
        tp_situacao_funcionamento=row.get("tp_situacao_funcionamento"),
        cnpj_raiz_mantenedora=row.get("cnpj_raiz_mantenedora"),
        is_cnpj_generic=row.get("is_cnpj_generic"),
        oferta=oferta(row),
        is_oferta_desconhecida=row.get("is_oferta_desconhecida"),
        nu_ano_ultimo_registro=row.get("nu_ano_ultimo_registro"),
        n_anos_serie=row.get("n_anos_serie"),
        ano_primeiro_registro=row.get("ano_primeiro_registro"),
        ano_ultimo_registro=row.get("ano_ultimo_registro"),
    )


def _texto(value: Any) -> str | None:
    """String do serving normalizada: `''` (e só espaços) vira `None`.

    `dim_escola` publica `''` em campos de código — medido em
    `panorama-escola-staging`: `tp_localizacao_diferenciada = ''` em 4 242
    escolas de MG, enquanto `co_distrito`/`co_uf`/CNPJs não têm vazio (só NULL).
    String vazia não é dado: sai como `null` (R2), nunca como `""`.
    """
    if isinstance(value, str):
        value = value.strip()
        return value or None
    return value


def _school_detail(row: Mapping[str, Any]) -> SchoolDetail:
    """`School` + os 6 campos novos — reaproveita o mapper da lista (D5).

    Nenhum campo é remapeado aqui: o que a lista já expõe vem de `_school`; só
    as colunas que a lista não projeta são acrescentadas (e normalizadas).
    """
    base = _school(row)
    return SchoolDetail(
        **base.model_dump(),
        co_uf=_texto(row.get("co_uf")),
        co_distrito=_texto(row.get("co_distrito")),
        tp_localizacao_diferenciada=_texto(row.get("tp_localizacao_diferenciada")),
        nu_cnpj_escola_privada=_texto(row.get("nu_cnpj_escola_privada")),
        cnpj_completo_mantenedora=_texto(row.get("cnpj_completo_mantenedora")),
        is_cnpj_mantenedora_missing=row.get("is_cnpj_mantenedora_missing"),
    )


def _ano_mais_recente(rows: list[Mapping[str, Any]], campo: str) -> int | None:
    anos = [row[campo] for row in rows if row.get(campo) is not None]
    return max(anos) if anos else None


def search_schools(
    repository: ServingRepository,
    settings: Settings,
    *,
    q: str | None,
    co_entidade: str | None,
    co_municipio: str | None,
    tp_dependencia: str | None,
    apenas_ativas: bool,
    limit: int,
    offset: int,
) -> SchoolsResponse:
    fetched = repository.search_schools(
        q=q,
        co_entidade=co_entidade,
        co_municipio=co_municipio,
        tp_dependencia=tp_dependencia,
        apenas_ativas=apenas_ativas,
        limit=limit,
        offset=offset,
    )
    if not fetched and co_entidade is not None:
        # Lookup por identidade (código INEP): vazio é ausência, não busca sem resultado.
        raise not_found(f"escola {co_entidade} não encontrada no recorte MG")

    rows, page = page_from(fetched, limit=limit, offset=offset)
    meta = build_meta(
        contract_version=settings.contract_version,
        ano_referencia=_ano_mais_recente(rows, "nu_ano_ultimo_registro"),
        etapa="bas",
        universo=UNIVERSO_ESCOLAS_MG,
        tabela=TABELA_ESCOLA,
    )
    return SchoolsResponse(data=[_school(row) for row in rows], meta=meta, page=page)


def school_detail(
    repository: ServingRepository,
    settings: Settings,
    *,
    co_entidade: str,
) -> SchoolDetailResponse:
    """Detalhe corrente da escola (`dim_escola`, 31 colunas).

    Sem linha em MG → 404 `NAO_ENCONTRADO`; nunca 200 com `data` nulo ou com
    campos zerados. `meta.ano_referencia` é o `nu_ano_ultimo_registro` da
    dimensão (o ano em que a escola foi vista por último), `universo` é
    `escolas_mg` (a dimensão inclui inativas) e nenhum aviso é inventado: o
    único aviso de metodologia existente (`METODOLOGIA_INCOMPARAVEL_<ano>`)
    depende de `n_etapas_metodologia_incomparavel`, que não existe em
    `dim_escola` — logo, lista vazia.
    """
    row = repository.get_school_detail(co_entidade)
    if row is None:
        raise not_found(f"escola {co_entidade} não encontrada no recorte MG")

    data = _school_detail(row)
    meta = build_meta(
        contract_version=settings.contract_version,
        ano_referencia=data.nu_ano_ultimo_registro,
        etapa="bas",
        universo=UNIVERSO_ESCOLAS_MG,
        tabela=TABELA_ESCOLA,
    )
    return SchoolDetailResponse(data=data, meta=meta)


def _history_item(row: Mapping[str, Any]) -> HistoryItem:
    return HistoryItem(
        nu_ano_censo=row["nu_ano_censo"],
        tp_dependencia=row.get("tp_dependencia"),
        tp_categoria_escola_privada=row.get("tp_categoria_escola_privada"),
        tp_localizacao=row.get("tp_localizacao"),
        tp_situacao_funcionamento=row.get("tp_situacao_funcionamento"),
        cnpj_raiz_mantenedora=row.get("cnpj_raiz_mantenedora"),
        is_cnpj_generic=row.get("is_cnpj_generic"),
        oferta=oferta(row),
        is_oferta_desconhecida=row.get("is_oferta_desconhecida"),
        qt_mat_bas=row.get("qt_mat_bas"),
        is_qt_mat_bas_missing=row.get("is_qt_mat_bas_missing"),
        qt_mat_creche=row.get("qt_mat_creche"),
        is_qt_mat_creche_missing=row.get("is_qt_mat_creche_missing"),
        qt_mat_pre=row.get("qt_mat_pre"),
        is_qt_mat_pre_missing=row.get("is_qt_mat_pre_missing"),
        qt_mat_fund_ai=row.get("qt_mat_fund_ai"),
        is_qt_mat_fund_ai_missing=row.get("is_qt_mat_fund_ai_missing"),
        qt_mat_fund_af=row.get("qt_mat_fund_af"),
        is_qt_mat_fund_af_missing=row.get("is_qt_mat_fund_af_missing"),
        qt_mat_med=row.get("qt_mat_med"),
        is_qt_mat_med_missing=row.get("is_qt_mat_med_missing"),
        qt_mat_prof=row.get("qt_mat_prof"),
        is_qt_mat_prof_missing=row.get("is_qt_mat_prof_missing"),
        qt_mat_eja=row.get("qt_mat_eja"),
        is_qt_mat_eja_missing=row.get("is_qt_mat_eja_missing"),
        qt_mat_esp=row.get("qt_mat_esp"),
        is_qt_mat_esp_missing=row.get("is_qt_mat_esp_missing"),
        n_etapas_metodologia_incomparavel=row.get("n_etapas_metodologia_incomparavel"),
        tx_aprov_fund_t=row.get("tx_aprov_fund_t"),
        tx_aprov_fund_ai=row.get("tx_aprov_fund_ai"),
        tx_aprov_fund_af=row.get("tx_aprov_fund_af"),
        tx_aprov_med_t=row.get("tx_aprov_med_t"),
        tx_reprov_fund_t=row.get("tx_reprov_fund_t"),
        tx_reprov_fund_ai=row.get("tx_reprov_fund_ai"),
        tx_reprov_fund_af=row.get("tx_reprov_fund_af"),
        tx_reprov_med_t=row.get("tx_reprov_med_t"),
        tx_aband_fund_t=row.get("tx_aband_fund_t"),
        tx_aband_fund_ai=row.get("tx_aband_fund_ai"),
        tx_aband_fund_af=row.get("tx_aband_fund_af"),
        tx_aband_med_t=row.get("tx_aband_med_t"),
        is_tx_aprov_fund_t_missing=row.get("is_tx_aprov_fund_t_missing"),
        is_tx_aprov_fund_ai_missing=row.get("is_tx_aprov_fund_ai_missing"),
        is_tx_aprov_fund_af_missing=row.get("is_tx_aprov_fund_af_missing"),
        is_tx_aprov_med_t_missing=row.get("is_tx_aprov_med_t_missing"),
        is_tx_reprov_fund_t_missing=row.get("is_tx_reprov_fund_t_missing"),
        is_tx_aband_fund_t_missing=row.get("is_tx_aband_fund_t_missing"),
        latitude=row.get("latitude"),
        longitude=row.get("longitude"),
        geocode_precision=row.get("geocode_precision"),
        confidence_score=row.get("confidence_score"),
        needs_review=row.get("needs_review"),
    )


def school_history(
    repository: ServingRepository,
    settings: Settings,
    *,
    co_entidade: str,
    ano_inicio: int | None,
    ano_fim: int | None,
) -> HistoryResponse:
    rows = repository.get_school_history(
        co_entidade=co_entidade, ano_inicio=ano_inicio, ano_fim=ano_fim
    )
    if not rows:
        raise not_found(
            f"escola {co_entidade} não encontrada no recorte MG"
            + (" para o intervalo pedido" if ano_inicio or ano_fim else "")
        )

    mais_recente = rows[-1]  # ORDER BY nu_ano_censo ASC
    meta = build_meta(
        contract_version=settings.contract_version,
        ano_referencia=mais_recente["nu_ano_censo"],
        etapa="bas",
        universo=UNIVERSO_ESCOLAS_MG,
        tabela=TABELA_HISTORICO,
        avisos=avisos_metodologia(rows),
    )
    data = History(
        co_entidade=mais_recente["co_entidade"],
        no_entidade=mais_recente.get("no_entidade"),
        co_municipio=mais_recente.get("co_municipio"),
        no_municipio=mais_recente.get("no_municipio"),
        items=[_history_item(row) for row in rows],
    )
    return HistoryResponse(data=data, meta=meta)


def _evolution_item(row: Mapping[str, Any]) -> EvolutionItem:
    """Linha crua do mart → item; `None` continua `None` (nunca vira `False`)."""
    return EvolutionItem(
        nu_ano_censo=row["nu_ano_censo"],
        flg_nome_mudou=row.get("flg_nome_mudou"),
        flg_mantenedora_mudou=row.get("flg_mantenedora_mudou"),
        flg_situacao_mudou=row.get("flg_situacao_mudou"),
        flg_categoria_mudou=row.get("flg_categoria_mudou"),
        flg_municipio_mudou=row.get("flg_municipio_mudou"),
        flg_oferta_mudou=row.get("flg_oferta_mudou"),
    )


def school_evolution(
    repository: ServingRepository,
    settings: Settings,
    *,
    co_entidade: str,
) -> EvolutionResponse:
    """Mudanças de atributo da escola entre anos (`A5`).

    As flags vêm prontas de `mart_escola` — a API não recalcula nada. Série
    vazia **nunca** vira `200` com lista vazia: escola ausente do recorte MG é
    404 de inexistente; escola presente em MG sem linha no mart recebe 404 com
    o detalhe do recorte.
    """
    rows = repository.get_school_evolution(co_entidade=co_entidade)
    if not rows:
        if repository.school_exists(co_entidade):
            raise not_found(
                f"escola {co_entidade} não tem série de evolução no recorte MG "
                "(mart_escola)"
            )
        raise not_found(f"escola {co_entidade} não encontrada no recorte MG")

    mais_recente = rows[-1]  # ORDER BY nu_ano_censo ASC
    meta = build_meta(
        contract_version=settings.contract_version,
        ano_referencia=mais_recente["nu_ano_censo"],
        etapa="bas",
        universo=UNIVERSO_ESCOLAS_MG,
        tabela=TABELA_EVOLUCAO,
        avisos=avisos_metodologia(rows),
        definicoes={"flg_oferta_mudou": DEFINICAO_FLG_OFERTA_MUDOU},
    )
    data = Evolution(
        co_entidade=mais_recente["co_entidade"],
        items=[_evolution_item(row) for row in rows],
    )
    return EvolutionResponse(data=data, meta=meta)


def _competicao_fields(row: Mapping[str, Any]) -> dict[str, Any]:
    """Campos de `mart_competidores` comuns a `/indicators` e `/competitors`."""
    return {
        "no_entidade": row.get("no_entidade"),
        "co_municipio": row.get("co_municipio"),
        "qt_mat_bas": row.get("qt_mat_bas"),
        "rank_mat_bas_municipio": row.get("rank_mat_bas_municipio"),
        "n_concorrentes_privados_municipio": row.get("n_concorrentes_privados_municipio"),
        "n_concorrentes_com_matricula_bas": row.get("n_concorrentes_com_matricula_bas"),
        "n_concorrentes_creche_xself": row.get("n_concorrentes_creche_xself"),
        "n_concorrentes_pre_xself": row.get("n_concorrentes_pre_xself"),
        "n_concorrentes_fund_ai_xself": row.get("n_concorrentes_fund_ai_xself"),
        "n_concorrentes_fund_af_xself": row.get("n_concorrentes_fund_af_xself"),
        "n_concorrentes_med_xself": row.get("n_concorrentes_med_xself"),
        "lider_no_entidade": row.get("lider_no_entidade"),
        "lider_qt_mat_bas": row.get("lider_qt_mat_bas"),
        "gap_mat_bas_para_lider": row.get("gap_mat_bas_para_lider"),
    }


def _competicao(row: Mapping[str, Any] | None) -> Competicao | None:
    if row is None:
        return None
    return Competicao(**_competicao_fields(row))


def school_competitors(
    repository: ServingRepository,
    settings: Settings,
    *,
    co_entidade: str,
) -> CompetitorsResponse:
    """Comparação MUNICIPAL da escola (privadas ativas no mesmo município/ano).

    Escola fora do recorte da mart — pública, inativa, fora de MG ou sem matrícula
    BAS — não tem linha: 404, nunca 200 com zeros ou lista vazia. Pública/inativa
    é distinguível em `dim_escola` e recebe detalhe explicando o universo.
    """
    rows = repository.get_school_competidores(co_entidade=co_entidade)
    if not rows:
        school = repository.get_school(co_entidade)
        if school is None:
            raise not_found(f"escola {co_entidade} não encontrada no recorte MG")
        if school.get("tp_dependencia") != "4":
            raise not_found(
                f"escola {co_entidade} não pertence ao universo de competidores "
                "(privadas ativas MG)"
            )
        if school.get("tp_situacao_funcionamento") != "1":
            raise not_found(
                f"escola {co_entidade} não pertence ao universo de competidores "
                "(privadas ativas MG)"
            )
        # Privada ativa em MG sem linha na mart: sem matrícula BAS observada —
        # ausência de dado nunca vira 0 concorrentes.
        raise not_found(
            f"escola {co_entidade} não tem matrícula BAS observada para comparar "
            "no município"
        )

    mais_recente = rows[-1]  # ORDER BY nu_ano_censo ASC
    meta = build_meta(
        contract_version=settings.contract_version,
        ano_referencia=mais_recente["nu_ano_censo"],
        etapa="bas",
        universo=UNIVERSO_PRIVADAS_ATIVAS_MG,
        tabela=TABELA_COMPETIDORES,
        definicoes={"competidores": DESCRICAO_COMPETIDORES},
    )
    data = Competitors(
        co_entidade=mais_recente["co_entidade"],
        no_entidade=mais_recente.get("no_entidade"),
        co_municipio=mais_recente.get("co_municipio"),
        items=[
            CompetitorItem(
                nu_ano_censo=row["nu_ano_censo"], **_competicao_fields(row)
            )
            for row in rows
        ],
    )
    return CompetitorsResponse(data=data, meta=meta)


def _enem_item(row: Mapping[str, Any]) -> EnemItem:
    """Pass-through 1:1 das 18 colunas de `mart_escola_resultado`.

    Nenhum cálculo e nenhum default: `NULL` continua `None` (`row.get`),
    `qt_participantes = 0` continua `0` (zero observado), e os floats saem com
    a precisão publicada — sem média geral composta e sem arredondamento.
    """
    return EnemItem(
        nu_ano_censo=row["nu_ano_censo"],
        co_entidade=row["co_entidade"],
        sg_uf=row.get("sg_uf"),
        co_municipio=row.get("co_municipio"),
        no_entidade=row.get("no_entidade"),
        qt_participantes=row.get("qt_participantes"),
        is_sem_participante_enem=row.get("is_sem_participante_enem"),
        is_abaixo_n_minimo=row.get("is_abaixo_n_minimo"),
        qt_nota_cn=row.get("qt_nota_cn"),
        qt_nota_ch=row.get("qt_nota_ch"),
        qt_nota_lc=row.get("qt_nota_lc"),
        qt_nota_mt=row.get("qt_nota_mt"),
        qt_nota_redacao=row.get("qt_nota_redacao"),
        media_cn=row.get("media_cn"),
        media_ch=row.get("media_ch"),
        media_lc=row.get("media_lc"),
        media_mt=row.get("media_mt"),
        media_redacao=row.get("media_redacao"),
    )


def school_enem(
    repository: ServingRepository,
    settings: Settings,
    *,
    co_entidade: str,
) -> EnemResponse:
    """Resultado do ENEM por escola (lista plana, 2024–2025, sem cálculo).

    Fonte `mart_escola_resultado` (grão `co_entidade × nu_ano_censo`), uma
    linha por ano ordenada por `nu_ano_censo` ASC. O piso N ≥ 10 e as flags
    vêm do mart; a API repassa `is_abaixo_n_minimo`, `is_sem_participante_enem`
    e as médias já condicionadas, sem reaplicar a regra.

    Vazio **nunca** vira `200` com zeros. Decisão 3 do card, pela convenção de
    `docs/contrato-respostas.md` (R5): escola fora do universo do endpoint
    (pública, inativa, sem ensino médio ou fora de MG) → **404**
    `NAO_ENCONTRADO` com o universo no detalhe, como `/competitors`; privada
    ativa com EM sem linha no mart (ausência de resultado) → também 404, nunca
    `data` zerado. Como o front não chama a rota para escolas fora do universo
    (`[ENEM-3]`), `200 data: []` não existe nesta rota.
    """
    rows = repository.get_school_enem(co_entidade)
    if not rows:
        school = repository.get_school(co_entidade)
        if school is None:
            raise not_found(f"escola {co_entidade} não encontrada no recorte MG")
        if school.get("tp_dependencia") != "4":
            raise not_found(f"escola {co_entidade} {UNIVERSO_ENEM_DETALHE}")
        if school.get("tp_situacao_funcionamento") != "1":
            raise not_found(f"escola {co_entidade} {UNIVERSO_ENEM_DETALHE}")
        # Oferta de ensino médio é tri-estado (`of_med`: 1/0/NULL): só `1`
        # prova a oferta; desconhecido cai fora do universo (regra D8).
        if school.get("of_med") != 1:
            raise not_found(f"escola {co_entidade} {UNIVERSO_ENEM_DETALHE}")
        raise not_found(
            f"escola {co_entidade} não tem resultado do ENEM publicado "
            "(privada ativa com ensino médio em MG, cobertura 2024–2025)"
        )

    mais_recente = rows[-1]  # ORDER BY nu_ano_censo ASC
    meta = build_meta(
        contract_version=settings.contract_version,
        ano_referencia=mais_recente["nu_ano_censo"],
        etapa="bas",
        universo=UNIVERSO_ESCOLAS_PRIVADAS_ATIVAS_EM_MG,
        tabela=TABELA_ENEM,
        base=FONTE_BASE_MICRODADOS_ENEM,
        definicoes=dict(ENEM_DEFINICOES),
    )
    return EnemResponse(data=[_enem_item(row) for row in rows], meta=meta)


def _razao_etapa_fields(
    razao_etapas: Mapping[str, Mapping[str, Any]],
) -> dict[str, Any]:
    """Campos flat da razão aproximada por etapa (pass-through do serving).

    `razao_etapas` é `{etapa: linha de fato_escola_etapa_ano}` do ano de
    referência; etapa sem linha (ou ano não consultado, mapa vazio) fica com
    todos os campos `None` — ausência nunca vira `0` nem `False`. As colunas de
    origem mantêm o nome do serving (o sufixo `_aprox` marca que é aproximação).
    """
    campos: dict[str, Any] = {}
    for etapa in ETAPAS_RAZAO_APROX:
        linha = razao_etapas.get(etapa) or {}
        campos[f"razao_alunos_docente_aprox_{etapa}"] = linha.get(
            "razao_alunos_docente_aprox"
        )
        campos[f"tem_razao_alunos_docente_aprox_{etapa}"] = linha.get(
            "tem_razao_alunos_docente"
        )
        campos[f"is_razao_alunos_docente_aprox_{etapa}_missing"] = linha.get(
            "is_razao_alunos_docente_missing"
        )
        campos[f"is_razao_alunos_docente_aprox_{etapa}_nao_aplicavel"] = linha.get(
            "is_razao_alunos_docente_nao_aplicavel"
        )
        campos[f"is_razao_alunos_docente_aprox_{etapa}_inconsistente"] = linha.get(
            "is_razao_alunos_docente_inconsistente"
        )
        campos[f"is_razao_alunos_docente_aprox_{etapa}_abaixo_porte"] = linha.get(
            "is_razao_alunos_docente_abaixo_porte"
        )
    return campos


def _indicator(
    row: Mapping[str, Any],
    competidores: Mapping[int, Mapping[str, Any]],
    razao_etapas: Mapping[str, Mapping[str, Any]],
) -> IndicatorItem:
    return IndicatorItem(
        co_entidade=row["co_entidade"],
        nu_ano_censo=row["nu_ano_censo"],
        no_entidade=row.get("no_entidade"),
        co_municipio=row.get("co_municipio"),
        no_municipio=row.get("no_municipio"),
        cnpj_raiz_mantenedora=row.get("cnpj_raiz_mantenedora"),
        is_cnpj_generic=row.get("is_cnpj_generic"),
        is_oferta_desconhecida=row.get("is_oferta_desconhecida"),
        qt_mat_bas=row.get("qt_mat_bas"),
        is_qt_mat_bas_missing=row.get("is_qt_mat_bas_missing"),
        qt_mat_creche=row.get("qt_mat_creche"),
        qt_mat_pre=row.get("qt_mat_pre"),
        qt_mat_fund_ai=row.get("qt_mat_fund_ai"),
        qt_mat_fund_af=row.get("qt_mat_fund_af"),
        qt_mat_med=row.get("qt_mat_med"),
        qt_mat_prof=row.get("qt_mat_prof"),
        qt_mat_eja=row.get("qt_mat_eja"),
        qt_mat_esp=row.get("qt_mat_esp"),
        prev_qt_mat_bas=row.get("prev_qt_mat_bas"),
        crescimento_yoy_pct=row.get("crescimento_yoy_pct"),
        saldo_serie_matriculas=row.get("saldo_serie_matriculas"),
        retencao_liquida_proxy_pct=row.get("retencao_liquida_proxy_pct"),
        cagr_pct=row.get("cagr_pct"),
        ano_ini_cagr=row.get("ano_ini_cagr"),
        ano_fim_cagr=row.get("ano_fim_cagr"),
        tx_aprov_fund_t=row.get("tx_aprov_fund_t"),
        tx_reprov_fund_t=row.get("tx_reprov_fund_t"),
        tx_aband_fund_t=row.get("tx_aband_fund_t"),
        tx_aprov_med_t=row.get("tx_aprov_med_t"),
        tx_reprov_med_t=row.get("tx_reprov_med_t"),
        tx_aband_med_t=row.get("tx_aband_med_t"),
        is_tx_aprov_fund_t_missing=row.get("is_tx_aprov_fund_t_missing"),
        is_tx_aprov_med_t_missing=row.get("is_tx_aprov_med_t_missing"),
        is_tx_reprov_fund_t_missing=row.get("is_tx_reprov_fund_t_missing"),
        is_tx_aband_fund_t_missing=row.get("is_tx_aband_fund_t_missing"),
        share_privado_pct=row.get("share_privado_pct"),
        share_total_pct=row.get("share_total_pct"),
        is_abaixo_porte=row.get("is_abaixo_porte"),
        hhi_municipio_priv_escola_bas=row.get("hhi_municipio_priv_escola_bas"),
        rank_mat_municipio=row.get("rank_mat_municipio"),
        rank_crec_municipio=row.get("rank_crec_municipio"),
        rank_crec_mg=row.get("rank_crec_mg"),
        flg_entrou_mercado=row.get("flg_entrou_mercado"),
        n_etapas_metodologia_incomparavel=row.get("n_etapas_metodologia_incomparavel"),
        razao_alunos_docente=row.get("razao_alunos_docente"),
        is_razao_alunos_docente_missing=row.get("is_razao_alunos_docente_missing"),
        is_razao_alunos_docente_nao_aplicavel=row.get("is_razao_alunos_docente_nao_aplicavel"),
        is_razao_alunos_docente_inconsistente=row.get("is_razao_alunos_docente_inconsistente"),
        is_razao_alunos_docente_abaixo_porte=row.get("is_razao_alunos_docente_abaixo_porte"),
        possui_atu=row.get("possui_atu"),
        possui_had=row.get("possui_had"),
        possui_dsu=row.get("possui_dsu"),
        atu_media_alunos_turma_creche=row.get("atu_media_alunos_turma_creche"),
        is_atu_media_alunos_turma_creche_missing=row.get(
            "is_atu_media_alunos_turma_creche_missing"
        ),
        atu_media_alunos_turma_pre=row.get("atu_media_alunos_turma_pre"),
        is_atu_media_alunos_turma_pre_missing=row.get(
            "is_atu_media_alunos_turma_pre_missing"
        ),
        atu_media_alunos_turma_fund_ai=row.get("atu_media_alunos_turma_fund_ai"),
        is_atu_media_alunos_turma_fund_ai_missing=row.get(
            "is_atu_media_alunos_turma_fund_ai_missing"
        ),
        atu_media_alunos_turma_fund_af=row.get("atu_media_alunos_turma_fund_af"),
        is_atu_media_alunos_turma_fund_af_missing=row.get(
            "is_atu_media_alunos_turma_fund_af_missing"
        ),
        atu_media_alunos_turma_med=row.get("atu_media_alunos_turma_med"),
        is_atu_media_alunos_turma_med_missing=row.get(
            "is_atu_media_alunos_turma_med_missing"
        ),
        had_media_horas_aula_creche=row.get("had_media_horas_aula_creche"),
        is_had_media_horas_aula_creche_missing=row.get(
            "is_had_media_horas_aula_creche_missing"
        ),
        had_media_horas_aula_pre=row.get("had_media_horas_aula_pre"),
        is_had_media_horas_aula_pre_missing=row.get(
            "is_had_media_horas_aula_pre_missing"
        ),
        had_media_horas_aula_fund_ai=row.get("had_media_horas_aula_fund_ai"),
        is_had_media_horas_aula_fund_ai_missing=row.get(
            "is_had_media_horas_aula_fund_ai_missing"
        ),
        had_media_horas_aula_fund_af=row.get("had_media_horas_aula_fund_af"),
        is_had_media_horas_aula_fund_af_missing=row.get(
            "is_had_media_horas_aula_fund_af_missing"
        ),
        had_media_horas_aula_med=row.get("had_media_horas_aula_med"),
        is_had_media_horas_aula_med_missing=row.get(
            "is_had_media_horas_aula_med_missing"
        ),
        dsu_pct_docentes_superior_creche=row.get("dsu_pct_docentes_superior_creche"),
        is_dsu_pct_docentes_superior_creche_missing=row.get(
            "is_dsu_pct_docentes_superior_creche_missing"
        ),
        dsu_pct_docentes_superior_pre=row.get("dsu_pct_docentes_superior_pre"),
        is_dsu_pct_docentes_superior_pre_missing=row.get(
            "is_dsu_pct_docentes_superior_pre_missing"
        ),
        dsu_pct_docentes_superior_fund_ai=row.get("dsu_pct_docentes_superior_fund_ai"),
        is_dsu_pct_docentes_superior_fund_ai_missing=row.get(
            "is_dsu_pct_docentes_superior_fund_ai_missing"
        ),
        dsu_pct_docentes_superior_fund_af=row.get("dsu_pct_docentes_superior_fund_af"),
        is_dsu_pct_docentes_superior_fund_af_missing=row.get(
            "is_dsu_pct_docentes_superior_fund_af_missing"
        ),
        dsu_pct_docentes_superior_med=row.get("dsu_pct_docentes_superior_med"),
        is_dsu_pct_docentes_superior_med_missing=row.get(
            "is_dsu_pct_docentes_superior_med_missing"
        ),
        competicao=_competicao(competidores.get(row["nu_ano_censo"])),
        **_razao_etapa_fields(razao_etapas),
    )


def school_indicators(
    repository: ServingRepository,
    settings: Settings,
    *,
    co_entidade: str,
    ano: int | None,
) -> IndicatorsResponse:
    rows = repository.get_school_indicators(co_entidade=co_entidade, ano=ano)
    if not rows:
        school = repository.get_school(co_entidade)
        if school is None:
            raise not_found(f"escola {co_entidade} não encontrada no recorte MG")
        if ano is not None:
            disponiveis = repository.get_school_indicators(co_entidade=co_entidade, ano=None)
            if disponiveis:
                anos = sorted(row["nu_ano_censo"] for row in disponiveis)
                raise ano_fora_do_contrato(
                    f"escola {co_entidade} não tem indicadores em {ano}; "
                    f"anos disponíveis: {', '.join(str(a) for a in anos)}"
                )
        # Escola existe em MG mas fora do universo de indicadores (ex.: pública/inativa).
        raise not_found(
            f"escola {co_entidade} não pertence ao universo de indicadores "
            "(privadas ativas MG)"
        )

    competidores = {
        row["nu_ano_censo"]: row
        for row in repository.get_school_competidores(co_entidade=co_entidade)
    }
    mais_recente = rows[-1]
    # Razão aproximada por etapa (`fato_escola_etapa_ano`): uma consulta por
    # requisição, sempre por ano (a partição custa ~218 MB; sem o filtro de ano
    # o scan passa do teto de 256 MB). Sem `ano` na query, vale o ano de
    # referência da resposta (o mais recente da série) — os itens de outros
    # anos ficam com os campos por etapa `null` (ano não consultado).
    ano_etapa = ano if ano is not None else mais_recente["nu_ano_censo"]
    razao_etapas = {
        linha["etapa"]: linha
        for linha in repository.get_school_etapa_razao(
            co_entidade=co_entidade, ano=ano_etapa
        )
    }
    meta = build_meta(
        contract_version=settings.contract_version,
        ano_referencia=mais_recente["nu_ano_censo"],
        etapa="bas",
        universo=UNIVERSO_PRIVADAS_ATIVAS_MG,
        tabela=TABELA_INDICADORES,
        avisos=avisos_metodologia(rows) + flags_abaixo_porte(rows),
        definicoes={**NOTAS_EFICIENCIA, "retencao_liquida_proxy_pct": DEFINICAO_RETENCAO},
    )
    data = Indicators(
        co_entidade=mais_recente["co_entidade"],
        no_entidade=mais_recente.get("no_entidade"),
        co_municipio=mais_recente.get("co_municipio"),
        no_municipio=mais_recente.get("no_municipio"),
        items=[
            _indicator(
                row,
                competidores,
                razao_etapas if row["nu_ano_censo"] == ano_etapa else {},
            )
            for row in rows
        ],
    )
    return IndicatorsResponse(data=data, meta=meta)


def _location(row: Mapping[str, Any] | None, *, co_entidade: str) -> SchoolLocation:
    """Linha da dimensão geo → `SchoolLocation`; NULL preservado, nunca zero.

    `geom` é montado a partir de `latitude`/`longitude` (mesma coordenada da
    linha) em ordem GeoJSON `[lon, lat]` — o objeto `GEOGRAPHY` do client do
    BigQuery nunca vai para o JSON.
    """
    row = row or {}
    latitude = row.get("latitude")
    longitude = row.get("longitude")
    ponto: GeoPoint | None = None
    if latitude is not None and longitude is not None:
        ponto = GeoPoint(coordinates=[float(longitude), float(latitude)])
    return SchoolLocation(
        co_entidade=row.get("co_entidade") or co_entidade,
        endereco_origem=row.get("endereco_origem"),
        ano_endereco_origem=row.get("ano_endereco_origem"),
        latitude=latitude,
        longitude=longitude,
        geom=ponto,
        geocoder=row.get("geocoder"),
        geocode_precision=row.get("geocode_precision"),
        confidence_score=row.get("confidence_score"),
        geocoded_at=row.get("geocoded_at"),
        needs_review=row.get("needs_review"),
        is_geolocalizada=ponto is not None,
    )


def school_location(
    repository: ServingRepository,
    settings: Settings,
    *,
    co_entidade: str,
) -> LocationResponse:
    """Geolocalização dedicada da escola (`A3`).

    404 **somente** quando a escola não existe no recorte MG (consulta de
    existência com projeção mínima). Escola existente sem linha/coordenada na
    dimensão geo é `200` com os campos em `null` e `is_geolocalizada=false`:
    ausência de coordenada não é 404 e jamais vira `0`.
    """
    if not repository.school_exists(co_entidade):
        raise not_found(f"escola {co_entidade} não encontrada no recorte MG")

    data = _location(repository.get_school_location(co_entidade), co_entidade=co_entidade)
    meta = build_meta(
        contract_version=settings.contract_version,
        ano_referencia=data.ano_endereco_origem,
        etapa="bas",
        universo=UNIVERSO_ESCOLAS_MG,
        tabela=TABELA_GEOLOCALIZACAO,
    )
    return LocationResponse(data=data, meta=meta)
