"""Endpoints de escola: busca, histórico e indicadores."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from panorama_api.api.v1.deps import (
    PROBLEM_RESPONSES,
    get_app_settings,
    get_repository,
    unknown_params_guard,
)
from panorama_api.config import Settings
from panorama_api.core import validation
from panorama_api.core.errors import bad_request, invalid
from panorama_api.repositories.serving import ServingRepository
from panorama_api.schemas.competitors import CompetitorsResponse
from panorama_api.schemas.enem import EnemResponse
from panorama_api.schemas.indicators import IndicatorsResponse
from panorama_api.schemas.potencial import PotencialResponse
from panorama_api.schemas.schools import (
    EvolutionResponse,
    HistoryResponse,
    LocationResponse,
    SchoolDetailResponse,
    SchoolsResponse,
)
from panorama_api.services import schools as service
from panorama_api.services.potencial import school_potencial as service_potencial
from panorama_api.services.schools import DESCRICAO_COMPETIDORES

router = APIRouter(tags=["escolas"])

SCHOOLS_PARAMS = frozenset(
    {
        "q",
        "co_entidade",
        "co_municipio",
        "tp_dependencia",
        "apenas_ativas",
        "limit",
        "offset",
    }
)
HISTORY_PARAMS = frozenset({"ano_inicio", "ano_fim"})
EVOLUTION_PARAMS = frozenset()
#: `GET /schools/{co_entidade}` não aceita query string (qualquer uma → 400).
SCHOOL_DETAIL_PARAMS = frozenset()
LOCATION_PARAMS = frozenset()
INDICATORS_PARAMS = frozenset({"ano"})
COMPETITORS_PARAMS = frozenset()
ENEM_PARAMS = frozenset()
POTENCIAL_PARAMS = frozenset({"ano"})


@router.get(
    "/schools",
    response_model=SchoolsResponse,
    responses=PROBLEM_RESPONSES,
    summary="Busca escolas em MG",
    dependencies=[Depends(unknown_params_guard(SCHOOLS_PARAMS))],
)
def list_schools(
    q: str | None = Query(None, description="Nome (contém, case-insensitive), 3–100 chars"),
    co_entidade: str | None = Query(None, description="Código INEP (8 dígitos, string)"),
    co_municipio: str | None = Query(None, description="Código IBGE de MG (^31\\d{5}$)"),
    tp_dependencia: str | None = Query(None, description="Código INEP cru (ex. 4 = privada)"),
    apenas_ativas: bool = Query(False, description="Somente situacao_funcionamento = '1'"),
    limit: int | None = Query(None),
    offset: int | None = Query(None),
    repository: ServingRepository = Depends(get_repository),
    settings: Settings = Depends(get_app_settings),
) -> SchoolsResponse:
    """Ao menos um de `q`, `co_entidade` ou `co_municipio` é obrigatório (senão 400)."""
    termo = validation.search_term(q)
    entidade = (
        validation.co_entidade(co_entidade, loc="query")
        if co_entidade is not None
        else None
    )
    municipio = (
        validation.co_municipio(co_municipio, loc="query")
        if co_municipio is not None
        else None
    )
    dependencia = validation.tp_dependencia(tp_dependencia)
    limite = validation.limit(limit, default=20, maximum=100)
    deslocamento = validation.offset(offset)

    if termo is None and entidade is None and municipio is None:
        raise bad_request(
            "informe ao menos um critério de busca: q, co_entidade ou co_municipio",
            loc=("query", "q"),
        )

    return service.search_schools(
        repository,
        settings,
        q=termo,
        co_entidade=entidade,
        co_municipio=municipio,
        tp_dependencia=dependencia,
        apenas_ativas=apenas_ativas,
        limit=limite,
        offset=deslocamento,
    )


@router.get(
    "/schools/{co_entidade}",
    response_model=SchoolDetailResponse,
    responses=PROBLEM_RESPONSES,
    summary="Detalhe corrente da escola (dim_escola)",
    description=(
        "Detalhe da escola a partir de `dim_escola` (uma linha por escola, último "
        "ano observado): identificação, cadastro, mantenedora, oferta tri-estado e "
        "série resumida. Sem parâmetros de query (qualquer query string → 400) e "
        "sem paginação: envelope `{data, meta}`. Traz os campos que `/schools` não "
        "expõe — `co_uf`, `co_distrito`, `tp_localizacao_diferenciada`, "
        "`nu_cnpj_escola_privada`, `cnpj_completo_mantenedora` e "
        "`is_cnpj_mantenedora_missing`. CNPJ `null` é 'não informado', nunca 'sem "
        "mantenedora': a flag real que explica a ausência vem junto "
        "(`is_cnpj_mantenedora_missing`, `is_cnpj_generic`). String vazia do "
        "serving sai como `null`. Escola ausente ou fora do recorte MG → 404 "
        "`NAO_ENCONTRADO`; não existe 200 com `data` nulo."
    ),
    dependencies=[Depends(unknown_params_guard(SCHOOL_DETAIL_PARAMS))],
)
def school_detail(
    co_entidade: str,
    repository: ServingRepository = Depends(get_repository),
    settings: Settings = Depends(get_app_settings),
) -> SchoolDetailResponse:
    entidade = validation.co_entidade(co_entidade)
    return service.school_detail(repository, settings, co_entidade=entidade)


@router.get(
    "/schools/{co_entidade}/history",
    response_model=HistoryResponse,
    responses=PROBLEM_RESPONSES,
    summary="Série histórica da escola (mart_escola)",
    dependencies=[Depends(unknown_params_guard(HISTORY_PARAMS))],
)
def school_history(
    co_entidade: str,
    ano_inicio: int | None = Query(None),
    ano_fim: int | None = Query(None),
    repository: ServingRepository = Depends(get_repository),
    settings: Settings = Depends(get_app_settings),
) -> HistoryResponse:
    entidade = validation.co_entidade(co_entidade)
    inicio = validation.ano(ano_inicio)
    fim = validation.ano(ano_fim)
    if inicio is not None and fim is not None and inicio > fim:
        raise invalid("ano_inicio não pode ser maior que ano_fim", loc=("query", "ano_inicio"))

    return service.school_history(
        repository, settings, co_entidade=entidade, ano_inicio=inicio, ano_fim=fim
    )


@router.get(
    "/schools/{co_entidade}/evolution",
    response_model=EvolutionResponse,
    responses=PROBLEM_RESPONSES,
    summary="Mudanças de atributo da escola entre anos (mart_escola)",
    description=(
        "Série das 6 flags de descontinuidade histórica (`flg_nome_mudou`, "
        "`flg_mantenedora_mudou`, `flg_situacao_mudou`, `flg_categoria_mudou`, "
        "`flg_municipio_mudou`, `flg_oferta_mudou`), uma linha por "
        "`nu_ano_censo`, ordenada por ano ascendente. Sem parâmetros de query "
        "(qualquer query string → 400) e sem paginação: a série é limitada "
        "pelos anos do contrato. As flags são **tri-estado** — `null` ≠ `false`: "
        "`null` = sem baseline (primeiro ano, início da série ou retorno após "
        "lacuna) ou oferta desconhecida em algum dos dois anos; `false` = "
        "comparado e igual; `true` = mudou. `flg_oferta_mudou` ignora PROF e EJA "
        "na transição 2024→2025 (quebra metodológica INEP). Escola fora do "
        "recorte MG → 404 `NAO_ENCONTRADO`; nunca 200 com lista vazia."
    ),
    dependencies=[Depends(unknown_params_guard(EVOLUTION_PARAMS))],
)
def school_evolution(
    co_entidade: str,
    repository: ServingRepository = Depends(get_repository),
    settings: Settings = Depends(get_app_settings),
) -> EvolutionResponse:
    entidade = validation.co_entidade(co_entidade)
    return service.school_evolution(repository, settings, co_entidade=entidade)


@router.get(
    "/schools/{co_entidade}/location",
    response_model=LocationResponse,
    responses=PROBLEM_RESPONSES,
    summary="Geolocalização corrente da escola (dim_escola_geolocalizacao)",
    description=(
        "Geolocalização corrente da escola (dimensão `dim_escola_geolocalizacao`). "
        "Sem parâmetros de query (qualquer query string → 400) e sem paginação. "
        "`geom` é GeoJSON Point com `coordinates` em `[longitude, latitude]`. "
        "Escola fora do recorte MG → 404 `NAO_ENCONTRADO`; escola em MG sem "
        "coordenada → 200 com `latitude`, `longitude` e `geom` nulos e "
        "`is_geolocalizada=false` — ausência nunca vira `0`. `needs_review` é o "
        "inteiro cru do serving (0/1)."
    ),
    dependencies=[Depends(unknown_params_guard(LOCATION_PARAMS))],
)
def school_location(
    co_entidade: str,
    repository: ServingRepository = Depends(get_repository),
    settings: Settings = Depends(get_app_settings),
) -> LocationResponse:
    entidade = validation.co_entidade(co_entidade)
    return service.school_location(repository, settings, co_entidade=entidade)


@router.get(
    "/schools/{co_entidade}/indicators",
    response_model=IndicatorsResponse,
    responses=PROBLEM_RESPONSES,
    summary="Indicadores da escola privada ativa (mart_escola_indicadores)",
    dependencies=[Depends(unknown_params_guard(INDICATORS_PARAMS))],
)
def school_indicators(
    co_entidade: str,
    ano: int | None = Query(None),
    repository: ServingRepository = Depends(get_repository),
    settings: Settings = Depends(get_app_settings),
) -> IndicatorsResponse:
    entidade = validation.co_entidade(co_entidade)
    ano_ref = validation.ano(ano)
    return service.school_indicators(
        repository, settings, co_entidade=entidade, ano=ano_ref
    )


@router.get(
    "/schools/{co_entidade}/competitors",
    response_model=CompetitorsResponse,
    responses=PROBLEM_RESPONSES,
    summary=DESCRICAO_COMPETIDORES,
    description=(
        f"{DESCRICAO_COMPETIDORES}. Fonte: `mart_competidores`, grão "
        "`co_entidade × nu_ano_censo`, nível BAS. Devolve contagens de concorrentes, "
        "posição da escola no município e o líder local — nunca lista nominal de "
        "escolas. Escola pública, inativa, fora de MG ou sem matrícula BAS "
        "observada não tem linha na mart: 404, jamais zeros."
    ),
    dependencies=[Depends(unknown_params_guard(COMPETITORS_PARAMS))],
)
def school_competitors(
    co_entidade: str,
    repository: ServingRepository = Depends(get_repository),
    settings: Settings = Depends(get_app_settings),
) -> CompetitorsResponse:
    entidade = validation.co_entidade(co_entidade)
    return service.school_competitors(repository, settings, co_entidade=entidade)


@router.get(
    "/schools/{co_entidade}/enem",
    response_model=EnemResponse,
    responses=PROBLEM_RESPONSES,
    summary="Resultado do ENEM por escola (mart_escola_resultado)",
    description=(
        "Resultado do ENEM por escola privada ativa com ensino médio em MG "
        "(2024–2025), fonte `mart_escola_resultado` (grão escola × ano). Lista "
        "plana ordenada por `nu_ano_censo` ASC, uma linha por ano, sem "
        "paginação e sem parâmetros de query (qualquer query string → 400). "
        "**Sem cálculo**: nada de média geral composta e nada de arredondar — "
        "as 5 médias de área (CN, CH, LC, MT, Redação) chegam com a precisão "
        "publicada pelo mart. O piso N ≥ 10 e as flags são do mart: a rota "
        "repassa `qt_participantes`, `is_sem_participante_enem` "
        "(`qt_participantes=0` é zero observado, nunca ausência), "
        "`is_abaixo_n_minimo` (`qt_participantes < 10`, médias `null`), "
        "`qt_nota_*` e as médias já condicionadas. `NULL` nunca vira `0`. "
        "`meta` traz `tabela: mart_escola_resultado`, "
        "`universo: escolas_privadas_ativas_em_mg`, fonte INEP — microdados do "
        "ENEM e as definições metodológicas (piso N ≥ 10; participante ≠ "
        "matriculado; ausência explícita ≠ zero; cobertura 2024–2025). Escola "
        "fora do universo do mart (pública, inativa, sem ensino médio ou fora "
        "de MG) → 404 `NAO_ENCONTRADO` com o universo no detalhe; privada ativa "
        "com EM sem linha no mart → 404. Nunca 200 com lista zerada."
    ),
    dependencies=[Depends(unknown_params_guard(ENEM_PARAMS))],
)
def school_enem(
    co_entidade: str,
    repository: ServingRepository = Depends(get_repository),
    settings: Settings = Depends(get_app_settings),
) -> EnemResponse:
    entidade = validation.co_entidade(co_entidade)
    return service.school_enem(repository, settings, co_entidade=entidade)


@router.get(
    "/schools/{co_entidade}/potencial",
    response_model=PotencialResponse,
    responses=PROBLEM_RESPONSES,
    summary="Estimativa de gasto potencial do entorno (mart_potencial_escola)",
    description=(
        "Estimativa de gasto potencial por aluno e na escola, derivada no mart "
        "`mart_potencial_escola` (contrato `mvp-8`, grão escola × ano): "
        "faixa mín–máx do ticket implícito entre os três anéis de raio "
        "(1,5 / 3 / 5 km), em R$/mês, com o total oficial de alunos "
        "(`QT_MAT_BAS`). `ano` é opcional (mesma validação de `/indicators`): "
        "sem `ano` devolve a série inteira (2020–2025, até 6 itens); com `ano`, "
        "1 item. `data.items[]` ordenado por `nu_ano_censo` ASC, pass-through "
        "puro das 14 colunas de resposta: **sem cálculo**, sem `COALESCE` e sem "
        "arredondar — `NULL` nunca vira `0` e o estado vem em "
        "`status_estimativa` (`sem_coordenada`, `precisao_insuficiente`, "
        "`ticket_implicito_nulo`, `matricula_nao_informada`, `sem_matricula`, "
        "`ok`). `meta`: `etapa=bas`, `universo=escolas_privadas_ativas_mg`, "
        "`fonte.tabela=mart_potencial_escola`, `ano_referencia` = ano do item "
        "mais recente; `meta.avisos` traz `POTENCIAL_RAIO_CENARIO` quando há "
        "item `ok` e `POTENCIAL_RAIO_SEM_COORDENADA` quando há item sem "
        "coordenada utilizável (status 1/2). Escola fora de `dim_escola` MG ou "
        "fora do universo (pública/inativa) → 404 `NAO_ENCONTRADO`; `ano` sem "
        "linha mas com série → 404 `ANO_FORA_DO_CONTRATO`; nunca 200 com lista "
        "vazia."
    ),
    dependencies=[Depends(unknown_params_guard(POTENCIAL_PARAMS))],
)
def school_potencial(
    co_entidade: str,
    ano: int | None = Query(None),
    repository: ServingRepository = Depends(get_repository),
    settings: Settings = Depends(get_app_settings),
) -> PotencialResponse:
    entidade = validation.co_entidade(co_entidade)
    ano_ref = validation.ano(ano)
    return service_potencial(
        repository, settings, co_entidade=entidade, ano=ano_ref
    )
