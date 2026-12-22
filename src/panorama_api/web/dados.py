"""Seam de dados do front: **único** caminho por onde o `/app` lê dados.

Toda tela do front (busca, escola, mercado) chama ``dados.*`` e **nunca**
``panorama_api.services`` diretamente. As funções aqui são repasse fino:

1. validam a entrada com :mod:`panorama_api.core.validation` (a mesma validação
   das rotas `/v1`, sem regra nova);
2. delegam ao caso de uso de :mod:`panorama_api.services`;
3. devolvem o mesmo envelope Pydantic que `/v1` devolve.

Por isso uma tela não pode divergir do contrato sem quebrar teste, e a extração
do front para `panorama_web` (ver ``docs/desacoplamento-web.md``) consiste em
**trocar este módulo** por um cliente HTTP do `/v1` — sem tocar em tela, filtro
ou template.

Proibido neste pacote: ``panorama_api.repositories``, ``panorama_api.api``,
``google.cloud``/BigQuery. Quem consulta o BigQuery é o repositório, injetado em
``request.app.state.repo``; a fachada só o repassa.
"""

from __future__ import annotations

from typing import Any

from fastapi import Request

from panorama_api.config import Settings
from panorama_api.core import validation
from panorama_api.core.errors import bad_request, invalid
from panorama_api.schemas.enem import EnemResponse
from panorama_api.schemas.competitors import CompetitorsResponse
from panorama_api.schemas.indicators import IndicatorsResponse
from panorama_api.schemas.mantenedoras import RedeResumoResponse
from panorama_api.schemas.markets import MarketsResponse, ShareResponse
from panorama_api.schemas.schools import (
    EvolutionResponse,
    HistoryResponse,
    LocationResponse,
    SchoolDetailResponse,
    SchoolsResponse,
)
from panorama_api.services import markets as service_markets
from panorama_api.services import schools as service_schools
from panorama_api.services import indice as service_indice
from panorama_api.services import mantenedoras as service_mantenedoras
from panorama_api.services import recorte as service_recorte
from panorama_api.services.indice import IndiceMunicipios
from panorama_api.services.mantenedoras import IndiceRedes
from panorama_api.services.meta import AnosResolvidos, anos_do_env
from panorama_api.services.recorte import LinhaRecorte, RecorteEscolas
from panorama_api.services.markets import DEFINICAO_SIGILO
from panorama_api.services.schools import DESCRICAO_COMPETIDORES
from panorama_api.core.http_cache import LruCache

#: Allowlists da busca web (reexport: `routes.py` não importa `services`).
ORDEM_PADRAO_RECORTE = service_recorte.ORDEM_PADRAO
DIRECAO_PADRAO_RECORTE = service_recorte.DIRECAO_PADRAO
#: LRU do recorte da busca (decisão a do V6-P4: pelo menos 64 entradas).
CAPACIDADE_CACHE_RECORTE = 256

#: Reexport (abaixo em `__all__`) do texto servido em `meta.definicoes.competidores`
#: pelo `/v1`: as telas (rótulos em `conteudo.py`) não importam `services` direto.
#: `DEFINICAO_SIGILO` (`meta.definicoes.sigilo_agregado` em `/v1/markets`) segue o
#: mesmo caminho.

#: Máximos de paginação de cada tela do front. São os mesmos limites do `/v1`
#: (busca: `limit<=100`, share: `limit<=200`); o front usa 20 e 50 por página.
LIMITE_BUSCA_PADRAO = 20
LIMITE_BUSCA_MAXIMO = 100
LIMITE_SHARE_PADRAO = 50
LIMITE_SHARE_MAXIMO = 200


def fonte(request: Request) -> tuple[Any, Settings]:
    """Resolve ``(repositório, settings)`` injetados em ``create_app``.

    Ponto único de acoplamento com o processo da API. Na extração do front, este
    helper (e não as telas) vira a construção do cliente HTTP do `/v1`.
    """
    return request.app.state.repo, request.app.state.settings


def anos(request: Request) -> AnosResolvidos:
    """Anos do seletor: snapshot publicado > `APP_ANOS_DISPONIVEIS`.

    Vem do mesmo `MetaRuntime` do `/v1/meta`, então a tela e a API não divergem
    sobre o que está publicado. Quando o snapshot não existe (ou não traz a
    lista), a resposta é a do ambiente e o consumidor publica
    `meta.avisos = ["ANOS_DE_FALLBACK_ENV"]`.
    """
    runtime = getattr(request.app.state, "meta", None)
    _, settings = fonte(request)
    if runtime is None:  # pragma: no cover - app sem MetaRuntime (testes antigos)
        return anos_do_env(settings)
    return runtime.anos()


def buscar_escolas(
    request: Request,
    *,
    q: str | None = None,
    co_entidade: str | None = None,
    co_municipio: str | None = None,
    tp_dependencia: str | None = None,
    apenas_ativas: bool = False,
    limit: int | None = None,
    offset: int | None = None,
) -> SchoolsResponse:
    """Busca de escolas (= ``GET /v1/schools``).

    Ao menos um critério (`q`, `co_entidade` ou `co_municipio`) é obrigatório:
    sem critério a consulta seria um scan da mart inteira (``400``, falha
    fechada). A tela de busca trata a busca vazia **antes** de chamar aqui.
    """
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
    limite = validation.limit(limit, default=LIMITE_BUSCA_PADRAO, maximum=LIMITE_BUSCA_MAXIMO)
    deslocamento = validation.offset(offset)

    if termo is None and entidade is None and municipio is None:
        raise bad_request(
            "informe ao menos um critério de busca: q, co_entidade ou co_municipio",
            loc=("query", "q"),
        )

    repository, settings = fonte(request)
    return service_schools.search_schools(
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


def _cache_recorte(request: Request) -> LruCache[RecorteEscolas]:
    """LRU do recorte, um por app (decisão a do V6-P4: ≥ 64 entradas).

    O cache de páginas já evita refazer a mesma URL, mas o vaivém de
    paginação/ordenação gera URLs novas que caem nele frias; este LRU guarda a
    **resposta de dados** por recorte para que a mesma página nunca refaça a
    consulta de ~71 MB. A chave leva a `DATA_VERSION`: dado novo, chave nova.
    """
    cache = getattr(request.app.state, "cache_recorte", None)
    if not isinstance(cache, LruCache):
        cache = LruCache(max_entries=CAPACIDADE_CACHE_RECORTE)
        request.app.state.cache_recorte = cache
    return cache


def buscar_escolas_recorte(
    request: Request,
    *,
    q: str | None = None,
    co_municipio: str | None = None,
    etapa: str | None = None,
    ano: int | None = None,
    situacao: str | None = None,
    ordem: str | None = None,
    direcao: str | None = None,
    limit: int | None = None,
    offset: int | None = None,
) -> RecorteEscolas:
    """Recorte da busca web `/app/` — **não** espelha o `/v1/schools`.

    Função distinta de :func:`buscar_escolas` (decisão c do V6-P4): lista o
    recorte mesmo sem critério, com filtros de etapa/ano/situação e ordenação
    por coluna no servidor. O `/v1/schools` continua respondendo 400 sem
    critério. Toda entrada é validada aqui, antes de qualquer consulta; valor
    fora da allowlist é 422, nunca ignorado.
    """
    termo = validation.search_term(q)
    municipio = (
        validation.co_municipio(co_municipio, loc="query")
        if co_municipio is not None
        else None
    )
    if etapa is not None and etapa not in service_recorte.ETAPAS:
        raise invalid(
            f"etapa {etapa!r} não pertence a {{{','.join(sorted(service_recorte.ETAPAS))}}}",
            loc=("query", "etapa"),
        )
    if situacao is not None and situacao not in service_recorte.SITUACOES:
        raise invalid(
            f"situacao {situacao!r} não pertence a {{{','.join(sorted(service_recorte.SITUACOES))}}}",
            loc=("query", "situacao"),
        )
    campo = ordem if ordem is not None else service_recorte.ORDEM_PADRAO
    if campo not in service_recorte.ORDENS:
        raise invalid(
            f"ordem {campo!r} não pertence a {{{','.join(sorted(service_recorte.ORDENS))}}}",
            loc=("query", "ordem"),
        )
    sentido = direcao if direcao is not None else service_recorte.DIRECAO_PADRAO
    if sentido not in service_recorte.DIRECOES:
        raise invalid(
            f"direcao {sentido!r} não pertence a {{asc,desc}}",
            loc=("query", "direcao"),
        )
    limite = validation.limit(limit, default=LIMITE_BUSCA_PADRAO, maximum=LIMITE_BUSCA_MAXIMO)
    deslocamento = validation.offset(offset)

    repository, settings = fonte(request)
    resolvidos = anos(request)
    ano_ref = validation.ano(ano)
    if ano_ref is None:
        ano_ref = max(resolvidos.anos)

    chave = repr(
        (
            settings.data_version,
            ano_ref,
            termo,
            municipio,
            etapa,
            situacao,
            campo,
            sentido,
            limite,
            deslocamento,
        )
    )
    cache = _cache_recorte(request)
    guardado = cache.get(chave)
    if guardado is not None:
        return guardado
    resposta = service_recorte.escolas_recorte(
        repository,
        settings,
        ano=ano_ref,
        q=termo,
        co_municipio=municipio,
        etapa=etapa,
        situacao=situacao,
        ordem=campo,
        direcao=sentido,
        limit=limite,
        offset=deslocamento,
        anos=resolvidos,
    )
    cache.put(chave, resposta)
    return resposta


def historico_escola(
    request: Request,
    *,
    co_entidade: str,
    ano_inicio: int | None = None,
    ano_fim: int | None = None,
) -> HistoryResponse:
    """Série histórica da escola (= ``GET /v1/schools/{co_entidade}/history``)."""
    entidade = validation.co_entidade(co_entidade)
    inicio = validation.ano(ano_inicio)
    fim = validation.ano(ano_fim)
    if inicio is not None and fim is not None and inicio > fim:
        raise invalid("ano_inicio não pode ser maior que ano_fim", loc=("query", "ano_inicio"))

    repository, settings = fonte(request)
    return service_schools.school_history(
        repository, settings, co_entidade=entidade, ano_inicio=inicio, ano_fim=fim
    )


def indicadores_escola(
    request: Request,
    *,
    co_entidade: str,
    ano: int | None = None,
) -> IndicatorsResponse:
    """Indicadores da escola privada ativa (= ``GET /v1/schools/{co_entidade}/indicators``)."""
    entidade = validation.co_entidade(co_entidade)
    ano_ref = validation.ano(ano)

    repository, settings = fonte(request)
    return service_schools.school_indicators(
        repository, settings, co_entidade=entidade, ano=ano_ref
    )


def concorrentes_escola(
    request: Request,
    *,
    co_entidade: str,
) -> CompetitorsResponse:
    """Comparação municipal da escola (= ``GET /v1/schools/{co_entidade}/competitors``)."""
    entidade = validation.co_entidade(co_entidade)

    repository, settings = fonte(request)
    return service_schools.school_competitors(
        repository, settings, co_entidade=entidade
    )


def evolucao_escola(
    request: Request,
    *,
    co_entidade: str,
) -> EvolutionResponse:
    """Mudanças de atributo da escola (= ``GET /v1/schools/{id}/evolution``)."""
    entidade = validation.co_entidade(co_entidade)

    repository, settings = fonte(request)
    return service_schools.school_evolution(
        repository, settings, co_entidade=entidade
    )


def localizacao_escola(
    request: Request,
    *,
    co_entidade: str,
) -> LocationResponse:
    """Geolocalização da escola (= ``GET /v1/schools/{id}/location``).

    Duas leituras no repositório: `school_exists` (existência no recorte MG)
    e `get_school_location` (linha da dimensão geo). Escola existente sem
    coordenada é `200` com os campos em `null` — nunca `0`.
    """
    entidade = validation.co_entidade(co_entidade)

    repository, settings = fonte(request)
    return service_schools.school_location(
        repository, settings, co_entidade=entidade
    )


def detalhe_escola(
    request: Request,
    *,
    co_entidade: str,
) -> SchoolDetailResponse:
    """Detalhe cadastral da escola (= ``GET /v1/schools/{id}``).

    Uma leitura: `get_school_detail` (`dim_escola`, 31 colunas de resposta;
    `no_escola_busca` é filtro interno da busca e não é campo de resposta).
    """
    entidade = validation.co_entidade(co_entidade)

    repository, settings = fonte(request)
    return service_schools.school_detail(
        repository, settings, co_entidade=entidade
    )


def enem_escola(
    request: Request,
    *,
    co_entidade: str,
) -> EnemResponse:
    """Resultado do ENEM por escola (= ``GET /v1/schools/{id}/enem``).

    Lista plana (uma linha por ano, 2024–2025), pass-through do mart: o piso
    N ≥ 10 e as flags vêm da API, sem cálculo nem `COALESCE` no front.
    """
    entidade = validation.co_entidade(co_entidade)

    repository, settings = fonte(request)
    return service_schools.school_enem(
        repository, settings, co_entidade=entidade
    )


def mercado(
    request: Request,
    *,
    co_municipio: str,
    ano: int,
    etapa: str | None = None,
) -> MarketsResponse:
    """Recorte municipal por etapa (= ``GET /v1/markets/{co_municipio}``)."""
    municipio = validation.co_municipio(co_municipio)
    ano_ref = validation.ano(ano, required=True)
    etapa_ref = validation.etapa(etapa)

    repository, settings = fonte(request)
    return service_markets.market(
        repository,
        settings,
        co_municipio=municipio,
        ano=ano_ref,
        etapa=etapa_ref,
    )


def share_mercado(
    request: Request,
    *,
    co_municipio: str,
    ano: int,
    etapa: str,
    entidade_tipo: str | None = None,
    limit: int | None = None,
    offset: int | None = None,
) -> ShareResponse:
    """Market share do município (= ``GET /v1/markets/{co_municipio}/share``)."""
    municipio = validation.co_municipio(co_municipio)
    ano_ref = validation.ano(ano, required=True)
    etapa_ref = validation.etapa(etapa, required=True)
    tipo = validation.entidade_tipo(entidade_tipo)
    limite = validation.limit(limit, default=LIMITE_SHARE_PADRAO, maximum=LIMITE_SHARE_MAXIMO)
    deslocamento = validation.offset(offset)

    repository, settings = fonte(request)
    return service_markets.market_share(
        repository,
        settings,
        co_municipio=municipio,
        ano=ano_ref,
        etapa=etapa_ref,
        entidade_tipo=tipo,
        limit=limite,
        offset=deslocamento,
    )


def rede(
    request: Request,
    *,
    cnpj_raiz: str,
    co_municipio: str | None = None,
    ano: int | None = None,
) -> RedeResumoResponse:
    """Resumo da rede (mantenedora) (= ``GET /v1/mantenedoras/{cnpj}/resumo``).

    Repasse fino ao caso de uso da `V7-D R1`: valida `cnpj_raiz` (8 dígitos),
    `co_municipio` (`^31\\d{5}$`, quando presente) e `ano` com
    `core.validation` e devolve o envelope Pydantic do `/v1`. Sem
    `co_municipio` o recorte é estadual (MG); sem `ano` o serviço usa o maior
    ano de `APP_ANOS_DISPONIVEIS`. A coerência `recorte × municipio` é da rota
    (`web/routes.py`), que valida antes de chamar este seam.
    """
    raiz = validation.cnpj_raiz(cnpj_raiz)
    municipio = (
        validation.co_municipio(co_municipio, loc="query")
        if co_municipio is not None
        else None
    )
    ano_ref = validation.ano(ano)

    repository, settings = fonte(request)
    return service_mantenedoras.resumo(
        repository,
        settings,
        cnpj_raiz=raiz,
        co_municipio=municipio,
        ano=ano_ref,
    )


def indice_municipios(request: Request, *, ano: int) -> IndiceMunicipios:
    """Índice de municípios (= 1 linha por município de MG, etapa `bas`)."""
    ano_ref = validation.ano(ano, required=True)

    repository, settings = fonte(request)
    return service_indice.indice_municipios(
        repository, settings, ano=ano_ref, anos=anos(request)
    )


def redes_indice(
    request: Request,
    *,
    ano: int,
    co_municipio: str | None = None,
) -> IndiceRedes:
    """Índice de redes com mais de uma unidade (`V7-D R3`, consulta `09`).

    Repasse fino ao caso de uso: `co_municipio` (`^31\\d{5}$`, quando
    presente) recorta as redes com mais de uma unidade naquele município; sem
    ele a lista é a estadual. `ano` é o do contrato (`APP_ANOS_DISPONIVEIS`),
    validado também no serviço (fora da lista → 404 `ANO_FORA_DO_CONTRATO`).
    """
    municipio = (
        validation.co_municipio(co_municipio, loc="query")
        if co_municipio is not None
        else None
    )
    ano_ref = validation.ano(ano, required=True)

    repository, settings = fonte(request)
    return service_mantenedoras.indice_redes(
        repository,
        settings,
        ano=ano_ref,
        co_municipio=municipio,
    )


__all__ = [
    "CAPACIDADE_CACHE_RECORTE",
    "DEFINICAO_SIGILO",
    "DESCRICAO_COMPETIDORES",
    "DIRECAO_PADRAO_RECORTE",
    "LIMITE_BUSCA_MAXIMO",
    "LIMITE_BUSCA_PADRAO",
    "LIMITE_SHARE_MAXIMO",
    "LIMITE_SHARE_PADRAO",
    "LinhaRecorte",
    "ORDEM_PADRAO_RECORTE",
    "RecorteEscolas",
    "anos",
    "buscar_escolas",
    "buscar_escolas_recorte",
    "concorrentes_escola",
    "detalhe_escola",
    "enem_escola",
    "evolucao_escola",
    "fonte",
    "historico_escola",
    "indicadores_escola",
    "indice_municipios",
    "localizacao_escola",
    "mercado",
    "rede",
    "redes_indice",
    "share_mercado",
]
