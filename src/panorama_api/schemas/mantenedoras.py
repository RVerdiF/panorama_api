"""Schemas de `/v1/mantenedoras/{cnpj_raiz}`, `.../share` e `.../resumo`.

`A1` (dimensão), `A2` (market share da rede) e `V7-D R1` (resumo da rede).
"""

from __future__ import annotations

from pydantic import BaseModel, Field

from panorama_api.contract import Etapa
from panorama_api.schemas.common import Envelope, PagedEnvelope
from panorama_api.schemas.markets import ShareItem


class Mantenedora(BaseModel):
    """Linha de `dim_mantenedora` — as 6 colunas publicadas, sem agregação."""

    cnpj_raiz_mantenedora: str = Field(description="Raiz do CNPJ (8 dígitos, string)")
    no_grupo: str | None = Field(
        description=(
            "Rótulo estável do censo (`'Rede CNPJ <raiz>'`). **Não** é a razão "
            "social da empresa; é o fallback de exibição quando `razao_social` "
            "é `null`."
        )
    )
    razao_social: str | None = Field(
        description=(
            "Razão social da mantenedora na Receita Federal (dados abertos do "
            "CNPJ, competência do arquivo publicado), repassada de "
            "`dim_mantenedora.razao_social`. `null` quando a raiz não tem "
            "empresa na RFB — nunca um rótulo fabricado."
        )
    )
    no_municipio_principal: str | None
    cnpj_completo_amostra: str | None = Field(
        description="CNPJ completo de uma escola da rede (amostra), nunca da matriz."
    )
    nu_ano_ultimo_registro: int | None = Field(
        description="Ano do último registro de escola da rede no censo."
    )


class MantenedoraShareItem(ShareItem):
    """Item de share por CNPJ raiz: mesmos campos de `ShareItem` + a geografia.

    Os campos de `ShareItem` vêm da mart **como estão** (nunca recalculados); o
    grão `co_municipio × nu_ano_censo × etapa` sai explícito porque nesta rota
    não há um município/etapa no envelope.
    """

    co_municipio: str
    nu_ano_censo: int
    etapa: Etapa


class MantenedoraShare(BaseModel):
    cnpj_raiz: str
    items: list[MantenedoraShareItem] = Field(
        description=(
            "Uma linha por `co_municipio × nu_ano_censo × etapa`. Lista vazia "
            "significa ausência de linha no recorte, **não** share zero."
        )
    )


class MantenedoraResponse(Envelope[Mantenedora]):
    pass


class MantenedoraShareResponse(PagedEnvelope[MantenedoraShare]):
    pass


# -- Rede (`V7-D R1`): `GET /v1/mantenedoras/{cnpj_raiz}/resumo` ----------------


class RedeMunicipioMaior(BaseModel):
    """Município de maior matrícula agregada da rede no ano (`municipio_maior`)."""

    co_municipio: str
    no_municipio: str | None
    mat_rede: float | None = Field(
        description=(
            "Σ `qt_mat_bas` da rede no município no ano; `null` se todas as "
            "matrículas forem nulas — nunca 0."
        )
    )


class RedeSerieItem(BaseModel):
    """Ponto da série anual da rede: campos comuns e calculados no serviço."""

    nu_ano_censo: int
    mat_rede: float | None = Field(
        description=(
            "Σ `qt_mat_bas` das unidades da rede no ano. `null` quando nenhuma "
            "unidade tem matrícula publicada — nunca 0."
        )
    )
    n_unid: int
    n_unid_com_mat: int
    n_unid_missing: int
    share_privado_pct: float | None = Field(
        description=(
            "Share calculado pela regra 3.3 de `rede.md` (piso de porte 10): "
            "municipal = `mat_rede / qt_mat_privada`; estadual = "
            "`mat_rede_coberta / qt_mat_privada_mg`. `null` sem numerador ou "
            "denominador, com denominador ≤ 0 ou numerador abaixo do porte — "
            "nunca 0."
        )
    )
    variacao_pct: float | None = Field(
        description=(
            "Variação anual (%) sobre `mat_rede`: `100 × (t − t−1) ÷ t−1`, sem "
            "clamp. `null` sem o ano anterior na série, com base 0 ou matrícula "
            "do ano abaixo do porte — nunca 0."
        )
    )


class RedeSerieMunicipalItem(RedeSerieItem):
    """Ponto da série no recorte municipal (`co_municipio`)."""

    qt_mat_privada: float | None
    n_escolas_privadas: int | None


class RedeSerieEstadualItem(RedeSerieItem):
    """Ponto da série no recorte estadual (MG)."""

    mat_rede_coberta: float | None = Field(
        description=(
            "Σ `qt_mat_bas` da rede nos municípios com `qt_mat_privada` "
            "publicado; numerador do share estadual. `null` se todas as "
            "matrículas cobertas forem nulas — nunca 0."
        )
    )
    n_mun: int
    qt_mat_privada_mg: float | None = Field(
        description=(
            "Σ `qt_mat_privada` dos municípios com total publicado; denominador "
            "do share estadual."
        )
    )
    n_mun_denominador_nulo: int = Field(
        description=(
            "Municípios com escola privada no ano e `qt_mat_privada` nulo; "
            "ficam fora do numerador e do denominador do share."
        )
    )
    municipio_maior: RedeMunicipioMaior | None


class RedeUnidadeItem(BaseModel):
    """Unidade da rede no ano de referência (ordem `qt_mat_bas DESC NULLS LAST,
    co_entidade ASC`)."""

    co_entidade: str
    no_entidade: str | None
    co_municipio: str | None
    no_municipio: str | None
    qt_mat_bas: int | None
    is_qt_mat_bas_missing: bool | None
    crescimento_yoy_pct: float | None
    share_privado_pct: float | None = Field(
        description=(
            "Share da unidade como publicado em `mart_escola_indicadores` "
            "(não recalculado)."
        )
    )
    is_abaixo_porte: bool | None
    rank_mat_municipio: int | None
    of_creche: bool | None
    of_pre: bool | None
    of_fund_ai: bool | None
    of_fund_af: bool | None
    of_med: bool | None
    of_prof: bool | None
    of_esp: bool | None
    is_oferta_desconhecida: bool | None = Field(
        description=(
            "Oferta desconhecida de `mart_escola` (tri-estado). `null` também "
            "quando a unidade não tem linha na mart no ano — nunca convertida em "
            "`false`."
        )
    )


class RedeResumo(BaseModel):
    """`data` de `GET /v1/mantenedoras/{cnpj_raiz}/resumo`."""

    cnpj_raiz_mantenedora: str
    razao_social: str | None = Field(
        description=(
            "Razão social da mantenedora na Receita Federal (dados abertos do "
            "CNPJ), de `dim_mantenedora.razao_social` via `LEFT JOIN` na série. "
            "`null` quando a raiz não tem empresa na RFB — nunca um rótulo "
            "fabricado; a web usa `no_grupo`/`Rede CNPJ <raiz>` como fallback "
            "de exibição."
        )
    )
    co_municipio: str | None = Field(
        description="Código IBGE do recorte municipal; `null` no recorte estadual (MG)."
    )
    ano_referencia: int
    serie: list[RedeSerieMunicipalItem | RedeSerieEstadualItem] = Field(
        description=(
            "1 item por `nu_ano_censo` em que a rede tem escola privada ativa "
            "em MG, ascendente."
        )
    )
    unidades: list[RedeUnidadeItem] = Field(
        description=(
            "Unidades do `ano_referencia`; `[]` quando a rede não tem unidade "
            "no ano (ausência ≠ zero)."
        )
    )


class RedeResumoResponse(Envelope[RedeResumo]):
    pass
