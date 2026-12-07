"""Schema de `GET /v1/referencias/razao-educacao` (`t_38ccca44`).

As **31** colunas de `dim_razao_educacao`, na ordem do schema esperado
(`EXPECTED_COLUMNS`). Nada é derivado na API: a razão despesa-educação/renda,
os limites equivalentes em SM e as famílias expandidas vêm como publicados.

D3 do card:

* `data_referencia_precos` é **STRING** no serving e sai como `str | None` em
  ISO `YYYY-MM-DD` — sem converter para `date` e sem default. A edição
  `2024-2025` publica `null` (data de referência não confirmada em fonte
  oficial) e a API não inventa uma;
* as colunas de proveniência (`fonte_*`, `sha256_*`) saem **planas, com o nome
  do serving**, sem `COALESCE` e sem agrupar em objeto: são os pinos
  auditáveis (URL/membro/aba e SHA-256) de que o número não foi recalculado.

NULL ≠ 0: campo sem dado sai `null`, nunca 0, e não existe default numérico.
"""

from __future__ import annotations

from pydantic import BaseModel, Field

from panorama_api.schemas.common import Envelope


class RazaoEducacaoItem(BaseModel):
    """Linha de `dim_razao_educacao`: grão `(edicao, classe_ordem)`.

    A tabela é **nacional** (POF/Brasil), não municipal: `edicao` é o
    identificador da pesquisa e `classe_ordem` ordena as 7 classes de renda.
    """

    edicao: str = Field(
        description="Edição da POF que originou a linha (ex.: `2024-2025`).",
        examples=["2024-2025"],
    )
    fl_edicao_calibracao: bool | None = Field(
        description=(
            "`true` na edição de calibração/padrão do estudo (`2024-2025`); "
            "`false` na edição de referência histórica (`2017-2018`)."
        )
    )
    classe_ordem: int = Field(
        description="Posição da classe de renda dentro da edição (1 = menor renda)."
    )
    classe_rotulo: str | None = Field(description="Rótulo publicado da classe de renda.")
    renda_lim_inf_brl: float | None
    renda_lim_sup_brl: float | None
    renda_media_mensal_brl: float | None = Field(
        description=(
            "Rendimento total médio mensal da unidade de consumo, em reais da "
            "edição. Inclui rendimento não monetário e variação patrimonial."
        )
    )
    despesa_educacao_media_mensal_brl: float | None = Field(
        description="Despesa média mensal com Educação da unidade de consumo."
    )
    razao_educacao_renda: float | None = Field(
        description=(
            "Despesa média mensal com Educação ÷ rendimento total médio mensal. "
            "`null` quando algum termo é `null` ou a renda é ≤ 0 — nunca 0."
        )
    )
    qt_familias_expandida: int | None = Field(
        description="Famílias da classe, expandidas pelo peso amostral da POF."
    )
    qt_ucs_amostra: int | None = Field(
        description="Unidades de consumo na amostra da POF para a classe."
    )
    data_referencia_precos: str | None = Field(
        description=(
            "Data de referência dos preços, ISO `YYYY-MM-DD`, como publicada "
            "(STRING no serving). `null` quando a edição não teve a data "
            "confirmada em fonte oficial — a API não preenche nem converte."
        ),
        examples=["2018-01-15"],
    )
    faixa_censo_id: str | None = Field(
        description=(
            "Faixa de renda equivalente no Censo 2022, pelo mapeamento "
            "versionado `ingestion/pof_mapeamento_censo.csv`."
        )
    )
    censo_lim_inf_brl: float | None
    censo_lim_sup_brl: float | None
    sm_ref_pof_brl: float | None = Field(
        description="Salário mínimo de referência usado nos cortes da POF."
    )
    sm_ref_censo_brl: float | None = Field(
        description="Salário mínimo de referência usado nos cortes do Censo 2022."
    )
    # Proveniência dos três insumos da POF (planas, como no serving).
    fonte_despesa_url: str | None
    fonte_despesa_membro: str | None
    fonte_despesa_aba: str | None
    sha256_despesa_zip: str | None
    sha256_despesa_membro: str | None
    fonte_renda_url: str | None
    fonte_renda_membro: str | None
    fonte_renda_aba: str | None
    sha256_renda_zip: str | None
    sha256_renda_membro: str | None
    fonte_microdados_url: str | None
    fonte_microdados_membro: str | None
    sha256_microdados_zip: str | None
    sha256_microdados_membro: str | None


class RazaoEducacaoResponse(Envelope[list[RazaoEducacaoItem]]):
    """Lista plana (sem `page`): 14 linhas no grão `(edicao, classe_ordem)`."""
