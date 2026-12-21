"""Schema de `GET /v1/schools/{co_entidade}/enem` (card `t_1a065e57`).

Lista plana das **18** colunas de `mart_escola_resultado`, na ordem do schema
esperado (`EXPECTED_COLUMNS`), um item por linha do mart — grão
`(co_entidade, nu_ano_censo)` (escola × ano), anos 2024 e 2025. Nada é
calculado na API:

* sem média geral composta (só as 5 áreas publicadas: CN, CH, LC, MT, Redação);
* sem arredondamento (o valor do mart chega com a precisão publicada);
* sem `COALESCE`: `NULL` sai `null` e nunca vira `0`.

O piso N ≥ 10 e as flags são do mart: a rota **não** reaplica a regra — repassa
`is_abaixo_n_minimo`, `is_sem_participante_enem`, as contagens `qt_nota_*` e as
médias já condicionadas.
"""

from __future__ import annotations

from pydantic import BaseModel, Field

from panorama_api.schemas.common import Envelope


class EnemItem(BaseModel):
    """Linha de `mart_escola_resultado`: escola × ano censitário.

    As colunas saem com o nome e o tipo do serving (pass-through 1:1).
    """

    nu_ano_censo: int = Field(
        description="Ano censitário do resultado (cobertura 2024–2025)."
    )
    co_entidade: str = Field(description="Código INEP da escola (8 dígitos, string).")
    sg_uf: str | None = Field(description="UF da escola; recorte literal `MG`.")
    co_municipio: str | None = Field(description="Código IBGE do município (MG).")
    no_entidade: str | None = Field(description="Nome da escola no censo do ano.")
    qt_participantes: int | None = Field(
        description=(
            "Participantes da escola no ENEM do ano. `0` é zero observado "
            "(escola sem participante — `is_sem_participante_enem=true`), nunca "
            "ausência; no mart a coluna nunca é NULL. Participante ≠ matriculado."
        )
    )
    is_sem_participante_enem: bool | None = Field(
        description=(
            "`true` quando a escola do universo não tem participante no ano: "
            "ausência explícita de participante (`qt_participantes=0`, médias "
            "`null`) — distinta de ano sem fonte e de nota zero."
        )
    )
    is_abaixo_n_minimo: bool | None = Field(
        description=(
            "`true` quando `qt_participantes < 10` (piso N ≥ 10 do mart). A "
            "linha é publicada com o N e as médias `null`; a rota não reaplica "
            "a regra."
        )
    )
    qt_nota_cn: int | None = Field(
        description="N de notas de Ciências da Natureza presentes na escola no ano."
    )
    qt_nota_ch: int | None = Field(
        description="N de notas de Ciências Humanas presentes na escola no ano."
    )
    qt_nota_lc: int | None = Field(
        description="N de notas de Linguagens presentes na escola no ano."
    )
    qt_nota_mt: int | None = Field(
        description="N de notas de Matemática presentes na escola no ano."
    )
    qt_nota_redacao: int | None = Field(
        description="N de notas de Redação presentes na escola no ano."
    )
    media_cn: float | None = Field(
        description=(
            "Média dos participantes em Ciências da Natureza, como publicada "
            "pelo mart (piso N ≥ 10 de notas na área). `null` quando o N de "
            "notas da área é < 10 ou não há participante — nunca 0."
        )
    )
    media_ch: float | None = Field(
        description=(
            "Média dos participantes em Ciências Humanas, como publicada pelo "
            "mart (piso N ≥ 10 de notas na área). `null` quando o N de notas "
            "da área é < 10 ou não há participante — nunca 0."
        )
    )
    media_lc: float | None = Field(
        description=(
            "Média dos participantes em Linguagens, como publicada pelo mart "
            "(piso N ≥ 10 de notas na área). `null` quando o N de notas da "
            "área é < 10 ou não há participante — nunca 0."
        )
    )
    media_mt: float | None = Field(
        description=(
            "Média dos participantes em Matemática, como publicada pelo mart "
            "(piso N ≥ 10 de notas na área). `null` quando o N de notas da "
            "área é < 10 ou não há participante — nunca 0."
        )
    )
    media_redacao: float | None = Field(
        description=(
            "Média dos participantes em Redação, como publicada pelo mart "
            "(piso N ≥ 10 de notas na área). `null` quando o N de notas da "
            "área é < 10 ou não há participante — nunca 0."
        )
    )


class EnemResponse(Envelope[list[EnemItem]]):
    """Lista plana (sem `page`): uma linha por ano, ordenada por `nu_ano_censo` ASC."""
