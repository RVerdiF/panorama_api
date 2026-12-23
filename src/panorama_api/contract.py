"""Constantes do contrato de serving (`serving-marts` / `mvp-5`).

Fonte: `panorama_escola/publish/marts_contract.json` (o repositório de dados não é
deployado junto com a API, então o par contrato/versão é fixado aqui — único ponto
do código — e pode ser sobrescrito por `API_CONTRACT_VERSION`).

A versão declarada aqui **não** é a verdade de runtime: quem prova que o dataset
corresponde ao contrato é a validação de schema do startup
(`repositories/expected_schema.py` + `core/startup.py`). O que está publicado
(run, geração, anos) vem de `meta_publicacao` (`GET /v1/meta`).
"""

from __future__ import annotations

from typing import Final, Literal, Mapping

CONTRACT: Final = "serving-marts"
CONTRACT_VERSION_DEFAULT: Final = "mvp-5"

#: `fonte` de todo payload de dados (2b R1).
FONTE_ORGAO: Final = "INEP"
FONTE_BASE: Final = "Censo Escolar"

#: `fonte` dos marts de contexto (`serving-marts/mvp-5`): população e renda vêm
#: do IBGE, não do Censo Escolar. `FONTE_ORGAO`/`FONTE_BASE` continuam sendo o
#: default de `build_meta`; os marts de contexto declaram a fonte por parâmetro.
FONTE_ORGAO_IBGE: Final = "IBGE"
FONTE_BASE_CENSO_DEMOGRAFICO_2022: Final = "Censo Demográfico 2022"
FONTE_BASE_POF: Final = "POF"
#: `fonte` do ENEM por escola (`GET /v1/schools/{co_entidade}/enem`): a fonte é
#: o microdado do ENEM (INEP), não o Censo Escolar — decisão 2 do card
#: `t_1a065e57`. `orgao` continua `INEP`.
FONTE_BASE_MICRODADOS_ENEM: Final = "microdados do ENEM"

Etapa = Literal[
    "bas",
    "creche",
    "pre",
    "fund_ai",
    "fund_af",
    "med",
    "prof",
    "eja",
    "esp",
]

#: 9 etapas servidas por `mart_mercado` (não somar subetapas para obter `bas`).
ETAPAS: Final[tuple[Etapa, ...]] = (
    "bas",
    "creche",
    "pre",
    "fund_ai",
    "fund_af",
    "med",
    "prof",
    "eja",
    "esp",
)

#: Etapas cujo `of_<etapa>` existe em `dim_escola`/`mart_escola`.
OFERTA_ETAPAS: Final[tuple[Etapa, ...]] = ETAPAS

#: Etapas com razão alunos/docente **aproximada** (`fato_escola_etapa_ano`):
#: creche, pré-escola, fund. I, fund. II e médio. `prof`/`eja` e `esp` não têm
#: razão (por isso não entram na leitura por etapa); `bas` é a razão exata de
#: `mart_escola_indicadores` e não muda.
ETAPAS_RAZAO_APROX: Final[tuple[str, ...]] = (
    "creche",
    "pre",
    "fund_ai",
    "fund_af",
    "med",
)

EntidadeTipo = Literal["escola", "mantenedora"]
ENTIDADES_TIPO: Final[tuple[EntidadeTipo, ...]] = ("escola", "mantenedora")

#: `meta.universo` (2b R1 + extensão para `dim_escola`, que inclui inativas).
UNIVERSO_ESCOLAS_MG: Final = "escolas_mg"
#: `meta.universo` de `mart_contexto_municipio` (todos os municípios de MG) e de
#: `dim_razao_educacao` (classes de renda da POF, recorte Brasil).
UNIVERSO_MUNICIPIOS_MG: Final = "municipios_mg"
UNIVERSO_POF_BRASIL: Final = "pof_brasil"
UNIVERSO_PRIVADAS_ATIVAS_MG: Final = "privadas_ativas_mg"
UNIVERSO_ESCOLAS_ATIVAS_MG: Final = "escolas_ativas_mg"
#: `meta.universo` do ENEM por escola (`mart_escola_resultado`): o recorte é
#: mais estreito que `privadas_ativas_mg` — só privadas ativas **com ensino
#: médio** em MG — e o card `t_1a065e57` fixa este literal (decisão 2).
UNIVERSO_ESCOLAS_PRIVADAS_ATIVAS_EM_MG: Final = "escolas_privadas_ativas_em_mg"
#: `meta.universo` do potencial do entorno (`mart_potencial_escola`, card
#: `t_1a424fa7`, decisão 3): literal fixado pelo card/plano — privadas ativas
#: de MG com estimativa de gasto potencial (não é o `privadas_ativas_mg` de
#: `/indicators` nem o `escolas_privadas_ativas_em_mg` do ENEM).
UNIVERSO_ESCOLAS_PRIVADAS_ATIVAS_MG: Final = "escolas_privadas_ativas_mg"
#: `meta.universo` do `GET /v1/meta`: a resposta não é recorte de escolas, ela
#: descreve a **publicação** (`meta_publicacao`, 1 linha). Nenhum endpoint de
#: dados usa este valor.
UNIVERSO_PUBLICACAO: Final = "publicacao"

#: Definição publicada em `meta.definicoes` e no OpenAPI (2b R4:
#: `retencao_liquida_proxy_pct` nunca é "evasão").
DEFINICAO_RETENCAO: Final = (
    "Proxy de retenção líquida (saldo de série): mat_t / mat_{t-1} × 100. "
    "Não é taxa de evasão."
)

#: Notas metodológicas estáticas das 41 colunas de eficiência publicadas no
#: serving (`mvp-5`). Vão em `meta.definicoes` — nota estática **não** é aviso
#: (`meta.avisos` só recebe código de condição dinâmica).
#:
#: Cópia literal de `publish/marts_contract.json` → `notas_metodologicas` de
#: `panorama_escola`. O texto é contrato: qualquer edição precisa acontecer no
#: repo de dados primeiro, e `tests/unit/test_notas_eficiencia.py` guarda a
#: igualdade exata.
NOTAS_EFICIENCIA: Final[Mapping[str, str]] = {
    "eficiencia_vinculo": (
        "Alunos por docente conta cada docente uma vez em cada escola em que leciona "
        "(vínculo). Em agregados, o mesmo professor pode ser contado em mais de uma "
        "escola (no Brasil 2025, ~1,24 vínculo por docente)."
    ),
    "eficiencia_etapa_aproximacao": (
        "Por etapa é aproximação: o docente que leciona em várias etapas é contado em "
        "cada uma."
    ),
    "eficiencia_sem_carga_horaria": (
        "Não considera carga horária. Mede intensidade de pessoal, não qualidade."
    ),
    "indicadores_oficiais_inep": (
        "ATU/HAD/DSU: valor oficial INEP (Indicadores Educacionais), sem recálculo — "
        "https://www.gov.br/inep/pt-br/acesso-a-informacao/dados-abertos/"
        "indicadores-educacionais. HAD: a coleta de horário passou a ser por turma em "
        "2025 (Resumo Técnico 2025)."
    ),
}
