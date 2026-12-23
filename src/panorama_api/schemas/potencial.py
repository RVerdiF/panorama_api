"""Schema de `GET /v1/schools/{co_entidade}/potencial` (card `t_1a424fa7`).

Estimativa de gasto potencial por aluno e na escola, derivada no mart
`mart_potencial_escola` (contrato `mvp-8`, grão `co_entidade × nu_ano_censo`).
Pass-through puro das 14 colunas de resposta — sem cálculo, sem `COALESCE`,
sem arredondamento, sem `0` implícito: ausência de estimativa é `null`, nunca
zero, e o estado vem discriminado em `status_estimativa`.

Os 6 estados de `status_estimativa` (precedência do mart, falha fechado):

1. `sem_coordenada` — escola sem coordenada utilizável;
2. `precisao_insuficiente` — coordenada de município/distrito;
3. `ticket_implicito_nulo` — há anel, sem base de cálculo;
4. `matricula_nao_informada` — `qt_mat_bas` nulo/missing (tem por aluno, sem
   estimativa na escola);
5. `sem_matricula` — `qt_mat_bas = 0` (tem por aluno, sem estimativa na escola);
6. `ok` — tem estimativa por aluno e na escola.
"""

from __future__ import annotations

from pydantic import BaseModel, Field

from panorama_api.schemas.common import Envelope

#: Os 6 valores publicados de `status_estimativa` (contrato `mvp-8`).
STATUS_ESTIMATIVA: tuple[str, ...] = (
    "sem_coordenada",
    "precisao_insuficiente",
    "ticket_implicito_nulo",
    "matricula_nao_informada",
    "sem_matricula",
    "ok",
)


class PotencialItem(BaseModel):
    """Linha de `mart_potencial_escola`: escola × ano censitário.

    As 14 colunas de resposta saem com o nome e o tipo do serving
    (pass-through 1:1); `is_geocode_utilizavel` e `co_entidade` são
    respectivamente redundante com `status_estimativa` e chave do `data`.
    """

    nu_ano_censo: int = Field(description="Ano censitário da estimativa (2020–2025).")
    status_estimativa: str = Field(
        description=(
            "Estado da estimativa no ano, um dos 6 valores do mart: "
            "`sem_coordenada`, `precisao_insuficiente`, `ticket_implicito_nulo`, "
            "`matricula_nao_informada`, `sem_matricula`, `ok`."
        )
    )
    motivo_sem_raio: str | None = Field(
        description=(
            "Motivo de não haver raio: `sem_coordenada`, `precisao_insuficiente` "
            "ou `null` quando há anel."
        )
    )
    ticket_implicito_min: float | None = Field(
        description=(
            "Menor `ticket_implicito` (R$/mês por aluno) entre os três anéis "
            "1,5/3/5 km, como publicado pelo mart. `null` sem anel/ticket."
        )
    )
    ticket_implicito_max: float | None = Field(
        description=(
            "Maior `ticket_implicito` (R$/mês por aluno) entre os três anéis "
            "1,5/3/5 km, como publicado pelo mart. `null` sem anel/ticket."
        )
    )
    ticket_implicito_anel_1_5: float | None = Field(
        description="`ticket_implicito` (R$/mês por aluno) do anel de 1,5 km; `null` sem anel."
    )
    ticket_implicito_anel_3: float | None = Field(
        description="`ticket_implicito` (R$/mês por aluno) do anel de 3 km; `null` sem anel."
    )
    ticket_implicito_anel_5: float | None = Field(
        description="`ticket_implicito` (R$/mês por aluno) do anel de 5 km; `null` sem anel."
    )
    razao_ticket_aneis: float | None = Field(
        description="Razão entre o maior e o menor ticket dos anéis; `null` sem anel."
    )
    flg_divergencia_ticket_anel: bool | None = Field(
        description=(
            "`true` quando os três anéis divergem mais de 30% entre si; `null` "
            "sem anel (nunca `false` implícito)."
        )
    )
    qt_mat_bas: int | None = Field(
        description=(
            "Total oficial de alunos da escola (`QT_MAT_BAS`, nunca soma de "
            "subetapas) no ano. `0` é zero observado (`sem_matricula`); `null` "
            "é matrícula não informada — nunca vira `0`."
        )
    )
    is_qt_mat_bas_missing: bool | None = Field(
        description="`true` quando a matrícula total (`QT_MAT_BAS`) não foi informada no ano."
    )
    estimativa_gasto_escola_min_mensal: float | None = Field(
        description=(
            "Estimativa de gasto potencial mensal na escola, limite inferior "
            "(`ticket_implicito_min × qt_mat_bas`), como publicada pelo mart. "
            "`null` sem estimativa — nunca `0`."
        )
    )
    estimativa_gasto_escola_max_mensal: float | None = Field(
        description=(
            "Estimativa de gasto potencial mensal na escola, limite superior "
            "(`ticket_implicito_max × qt_mat_bas`), como publicada pelo mart. "
            "`null` sem estimativa — nunca `0`."
        )
    )


class Potencial(BaseModel):
    """Série anual da escola (até 6 itens, `nu_ano_censo` ASC)."""

    co_entidade: str = Field(description="Código INEP da escola (8 dígitos, string).")
    items: list[PotencialItem] = Field(
        description="Uma linha por ano, ordenada por `nu_ano_censo` ASC."
    )


class PotencialResponse(Envelope[Potencial]):
    """Envelope `{data, meta}` — sem `page`: a série é limitada pelos anos do contrato."""
