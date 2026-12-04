"""Schemas de `/v1/schools` e `/v1/schools/{co_entidade}/history`."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from panorama_api.schemas.common import Envelope, PagedEnvelope


class Oferta(BaseModel):
    """Oferta tri-estado: `true` = matrícula > 0, `false` = zero declarado,
    `null` = desconhecido. `null` **não** significa "sem oferta".
    """

    bas: bool | None = None
    creche: bool | None = None
    pre: bool | None = None
    fund_ai: bool | None = None
    fund_af: bool | None = None
    med: bool | None = None
    prof: bool | None = None
    eja: bool | None = None
    esp: bool | None = None


class School(BaseModel):
    """Linha de `dim_escola` (1 linha por escola; último ano observado)."""

    co_entidade: str
    no_entidade: str | None
    co_municipio: str | None
    no_municipio: str | None
    sg_uf: str | None
    tp_dependencia: str | None
    tp_categoria_escola_privada: str | None
    tp_localizacao: str | None
    tp_situacao_funcionamento: str | None
    cnpj_raiz_mantenedora: str | None
    is_cnpj_generic: bool | None
    oferta: Oferta
    is_oferta_desconhecida: bool | None
    nu_ano_ultimo_registro: int | None
    n_anos_serie: int | None
    ano_primeiro_registro: int | None
    ano_ultimo_registro: int | None


class SchoolDetail(School):
    """Detalhe da escola (`GET /v1/schools/{co_entidade}`).

    O mesmo `School` de `/v1/schools` mais os 6 campos que `dim_escola` já
    publica e a lista não expõe. `co_distrito` é o código do distrito
    (concatenação `co_municipio` + distrito; 9 dígitos) e
    `tp_localizacao_diferenciada` é o código INEP cru (`0` = não se aplica).
    CNPJ `null` significa **não informado**, nunca "sem mantenedora": a flag
    real que explica a ausência vem junto (`is_cnpj_mantenedora_missing`,
    mais `is_cnpj_generic` herdado de `School`).
    """

    co_uf: str | None
    co_distrito: str | None
    tp_localizacao_diferenciada: str | None
    nu_cnpj_escola_privada: str | None = Field(
        description="CNPJ de 14 dígitos da escola quando ela é pessoa jurídica própria."
    )
    cnpj_completo_mantenedora: str | None = Field(
        description="CNPJ de 14 dígitos da mantenedora; `null` = não informado (ver flag)."
    )
    is_cnpj_mantenedora_missing: bool | None


class HistoryItem(BaseModel):
    """Uma linha de `mart_escola` (grão `co_entidade × nu_ano_censo`), sem `geom`."""

    nu_ano_censo: int
    tp_dependencia: str | None
    tp_categoria_escola_privada: str | None
    tp_localizacao: str | None
    tp_situacao_funcionamento: str | None
    cnpj_raiz_mantenedora: str | None
    is_cnpj_generic: bool | None

    oferta: Oferta
    is_oferta_desconhecida: bool | None

    # matrícula (NULL preservado + flag real)
    qt_mat_bas: int | None
    is_qt_mat_bas_missing: bool | None
    qt_mat_creche: int | None
    is_qt_mat_creche_missing: bool | None
    qt_mat_pre: int | None
    is_qt_mat_pre_missing: bool | None
    qt_mat_fund_ai: int | None
    is_qt_mat_fund_ai_missing: bool | None
    qt_mat_fund_af: int | None
    is_qt_mat_fund_af_missing: bool | None
    qt_mat_med: int | None
    is_qt_mat_med_missing: bool | None
    qt_mat_prof: int | None
    is_qt_mat_prof_missing: bool | None
    qt_mat_eja: int | None
    is_qt_mat_eja_missing: bool | None
    qt_mat_esp: int | None
    is_qt_mat_esp_missing: bool | None
    n_etapas_metodologia_incomparavel: int | None

    # rendimento (taxa de abandono; nunca "evasão")
    tx_aprov_fund_t: float | None
    tx_aprov_fund_ai: float | None
    tx_aprov_fund_af: float | None
    tx_aprov_med_t: float | None
    tx_reprov_fund_t: float | None
    tx_reprov_fund_ai: float | None
    tx_reprov_fund_af: float | None
    tx_reprov_med_t: float | None
    tx_aband_fund_t: float | None
    tx_aband_fund_ai: float | None
    tx_aband_fund_af: float | None
    tx_aband_med_t: float | None
    is_tx_aprov_fund_t_missing: bool | None
    is_tx_aprov_fund_ai_missing: bool | None
    is_tx_aprov_fund_af_missing: bool | None
    is_tx_aprov_med_t_missing: bool | None
    is_tx_reprov_fund_t_missing: bool | None
    is_tx_aband_fund_t_missing: bool | None

    # geolocalização (dimensão corrente, repete por ano)
    latitude: float | None
    longitude: float | None
    geocode_precision: str | None
    confidence_score: float | None
    needs_review: int | None


class History(BaseModel):
    """Série histórica da escola. Cabeçalho vem do ano mais recente da resposta."""

    co_entidade: str
    no_entidade: str | None
    co_municipio: str | None
    no_municipio: str | None
    items: list[HistoryItem] = Field(description="Ordenado por nu_ano_censo ASC.")


class SchoolsResponse(PagedEnvelope[list[School]]):
    pass


class SchoolDetailResponse(Envelope[SchoolDetail]):
    pass


class HistoryResponse(Envelope[History]):
    pass


class EvolutionItem(BaseModel):
    """Um ano da série de mudanças de atributo (`mart_escola`).

    As 6 flags são **tri-estado** e `null` ≠ `false`: `null` = sem baseline
    (primeiro ano da escola, início da série ou retorno após lacuna) ou oferta
    desconhecida em algum dos dois anos; `false` = comparado e igual; `true` =
    mudou. Nenhum campo recebe default `false`.
    """

    nu_ano_censo: int
    flg_nome_mudou: bool | None
    flg_mantenedora_mudou: bool | None
    flg_situacao_mudou: bool | None
    flg_categoria_mudou: bool | None
    flg_municipio_mudou: bool | None
    flg_oferta_mudou: bool | None


class Evolution(BaseModel):
    """Série de flags de mudança da escola, um item por ano do contrato."""

    co_entidade: str
    items: list[EvolutionItem] = Field(description="Ordenado por nu_ano_censo ASC.")


class EvolutionResponse(Envelope[Evolution]):
    pass


class GeoPoint(BaseModel):
    """`geom` como GeoJSON Point — `coordinates` em `[longitude, latitude]`."""

    type: Literal["Point"] = "Point"
    coordinates: list[float] = Field(
        min_length=2,
        max_length=2,
        description="[longitude, latitude] (ordem GeoJSON, não [lat, lon])",
    )


class SchoolLocation(BaseModel):
    """Geolocalização corrente da escola (`dim_escola_geolocalizacao`, 1 linha).

    Escola em MG sem linha/coordenada na dimensão é `200`: `latitude`,
    `longitude` e `geom` vêm `null` e `is_geolocalizada=false` — nunca `0`
    (R2: latitude 0 é o Golfo da Guiné) e nunca 404. `needs_review` é o inteiro
    cru do serving (0/1), sem tradução.
    """

    co_entidade: str
    endereco_origem: str | None
    ano_endereco_origem: int | None = Field(
        description="Ano do endereço que originou a coordenada (não é ano censitário)."
    )
    latitude: float | None
    longitude: float | None
    geom: GeoPoint | None
    geocoder: str | None
    geocode_precision: str | None
    confidence_score: float | None
    geocoded_at: str | None
    needs_review: int | None
    is_geolocalizada: bool = Field(
        description="Derivado: `true` somente quando latitude e longitude existem."
    )


class LocationResponse(Envelope[SchoolLocation]):
    pass
