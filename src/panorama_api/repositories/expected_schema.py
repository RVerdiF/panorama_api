"""Colunas e tipos esperados nas views do contrato mvp-5 (evidência: BQ `tables.get`).

Validação de startup: nome + tipo das colunas usadas pela API. Falha fechada —
o app não sobe se a view mudar de forma que a consulta deixe de ser correta.
Somente as colunas efetivamente usadas (SELECT ou filtro/ordenação) são exigidas;
colunas novas em versões seguintes do contrato não derrubam o startup.
"""

from __future__ import annotations

from typing import Final

STRING: Final = "STRING"
INTEGER: Final = "INTEGER"
FLOAT: Final = "FLOAT"
BOOLEAN: Final = "BOOLEAN"
#: `geom` é `GEOGRAPHY` no serving (POINT, SRID 4326). O tipo é exigido como os
#: demais — a API converte para GeoJSON em Python, nunca devolve o objeto do client.
GEOGRAPHY: Final = "GEOGRAPHY"
TIMESTAMP: Final = "TIMESTAMP"
#: `INFORMATION_SCHEMA.COLUMNS` reporta o array já expandido nesse vocabulário
#: (`ARRAY<INT64>`); `normalize_type` só traduz escalares, então o tipo esperado
#: de uma coluna-array é esta string literal. Não afrouxa nenhuma outra checagem:
#: um `ARRAY<STRING>` continua divergente.
ARRAY_INT64: Final = "ARRAY<INT64>"

_OFERTA: Final[dict[str, str]] = {
    "of_bas": INTEGER,
    "of_creche": INTEGER,
    "of_pre": INTEGER,
    "of_fund_ai": INTEGER,
    "of_fund_af": INTEGER,
    "of_med": INTEGER,
    "of_prof": INTEGER,
    "of_eja": INTEGER,
    "of_esp": INTEGER,
}

_MATRICULA_ETAPAS: Final[dict[str, str]] = {
    name: tipo
    for etapa in ("creche", "pre", "fund_ai", "fund_af", "med", "prof", "eja", "esp")
    for name, tipo in (
        (f"qt_mat_{etapa}", INTEGER),
        (f"is_qt_mat_{etapa}_missing", BOOLEAN),
    )
}

_TX: Final[dict[str, str]] = {
    # Taxas por etapa (4 recortes).
    "tx_aprov_fund_t": FLOAT,
    "tx_aprov_fund_ai": FLOAT,
    "tx_aprov_fund_af": FLOAT,
    "tx_aprov_med_t": FLOAT,
    "tx_reprov_fund_t": FLOAT,
    "tx_reprov_fund_ai": FLOAT,
    "tx_reprov_fund_af": FLOAT,
    "tx_reprov_med_t": FLOAT,
    "tx_aband_fund_t": FLOAT,
    "tx_aband_fund_ai": FLOAT,
    "tx_aband_fund_af": FLOAT,
    "tx_aband_med_t": FLOAT,
    # Flags de missing: o mart só publica estas 6 (não é 1:1 com as taxas).
    "is_tx_aprov_fund_t_missing": BOOLEAN,
    "is_tx_aprov_fund_ai_missing": BOOLEAN,
    "is_tx_aprov_fund_af_missing": BOOLEAN,
    "is_tx_aprov_med_t_missing": BOOLEAN,
    "is_tx_reprov_fund_t_missing": BOOLEAN,
    "is_tx_aband_fund_t_missing": BOOLEAN,
}

_DIM_ESCOLA: Final[dict[str, str]] = {
    # 32 colunas servidas por `dim_escola` (INFORMATION_SCHEMA de
    # `panorama-escola-staging.panorama_serving`): as 31 de resposta
    # (`t_eed1c14b`) mais `no_escola_busca`, coluna de filtro da busca
    # (`t_b69acec0`) que não é campo de resposta.
    "co_entidade": STRING,
    "no_entidade": STRING,
    "sg_uf": STRING,
    "co_uf": STRING,
    "co_municipio": STRING,
    "no_municipio": STRING,
    "co_distrito": STRING,
    "tp_dependencia": STRING,
    "tp_categoria_escola_privada": STRING,
    "tp_localizacao": STRING,
    "tp_localizacao_diferenciada": STRING,
    "tp_situacao_funcionamento": STRING,
    "nu_cnpj_escola_privada": STRING,
    "cnpj_completo_mantenedora": STRING,
    "cnpj_raiz_mantenedora": STRING,
    "is_cnpj_generic": BOOLEAN,
    "is_cnpj_mantenedora_missing": BOOLEAN,
    "is_oferta_desconhecida": BOOLEAN,
    "nu_ano_ultimo_registro": INTEGER,
    "n_anos_serie": INTEGER,
    "ano_primeiro_registro": INTEGER,
    "ano_ultimo_registro": INTEGER,
    **_OFERTA,
    # Forma normalizada de `no_entidade` publicada pelo serving (contrato
    # mvp-4, macro dbt `no_escola_busca`). Fail-closed: se o serving não a
    # publicar, o startup falha em vez de a busca degradar silenciosamente.
    "no_escola_busca": STRING,
}

#: Flags de mudança de atributo entre anos consecutivos (`A5`, publicadas no
#: `mvp-4`). Tri-estado no mart: `NULL` = sem baseline (primeiro ano da escola,
#: início da série 2020 ou retorno após lacuna) **ou** oferta desconhecida em
#: algum dos dois anos; `FALSE` = comparado e igual; `TRUE` = mudou.
FLAGS_MUDANCA: Final[tuple[str, ...]] = (
    "flg_nome_mudou",
    "flg_mantenedora_mudou",
    "flg_situacao_mudou",
    "flg_categoria_mudou",
    "flg_municipio_mudou",
    "flg_oferta_mudou",
)

_MART_ESCOLA: Final[dict[str, str]] = {
    "nu_ano_censo": INTEGER,
    "co_entidade": STRING,
    "no_entidade": STRING,
    "co_municipio": STRING,
    "no_municipio": STRING,
    "is_mg": BOOLEAN,
    "tp_dependencia": STRING,
    "tp_categoria_escola_privada": STRING,
    "tp_localizacao": STRING,
    "tp_situacao_funcionamento": STRING,
    "cnpj_raiz_mantenedora": STRING,
    "is_cnpj_generic": BOOLEAN,
    "is_oferta_desconhecida": BOOLEAN,
    "qt_mat_bas": INTEGER,
    "is_qt_mat_bas_missing": BOOLEAN,
    "n_etapas_metodologia_incomparavel": INTEGER,
    "latitude": FLOAT,
    "longitude": FLOAT,
    "geocode_precision": STRING,
    "confidence_score": FLOAT,
    "needs_review": INTEGER,
    **_OFERTA,
    **_MATRICULA_ETAPAS,
    **_TX,
    **{nome: BOOLEAN for nome in FLAGS_MUDANCA},
}

#: Etapas com ATU/HAD/DSU oficiais do INEP no pivô de `mart_escola_indicadores`.
_ETAPAS_EFICIENCIA: Final[tuple[str, ...]] = (
    "creche",
    "pre",
    "fund_ai",
    "fund_af",
    "med",
)

#: 38 colunas de eficiência publicadas no `mvp-5`: 16 valores DOUBLE (razão BAS +
#: ATU/HAD/DSU por etapa) e 22 flags BOOLEAN (3 `possui_*`, 15 `_missing` e as 4
#: flags D3 da razão). Todas entram na projeção via `_columns(table)` — a API
#: repassa valor e flag crus, sem cálculo.
_EFICIENCIA: Final[dict[str, str]] = {
    "razao_alunos_docente": FLOAT,
    "possui_atu": BOOLEAN,
    "possui_had": BOOLEAN,
    "possui_dsu": BOOLEAN,
    **{
        name: tipo
        for etapa in _ETAPAS_EFICIENCIA
        for name, tipo in (
            (f"atu_media_alunos_turma_{etapa}", FLOAT),
            (f"is_atu_media_alunos_turma_{etapa}_missing", BOOLEAN),
            (f"had_media_horas_aula_{etapa}", FLOAT),
            (f"is_had_media_horas_aula_{etapa}_missing", BOOLEAN),
            (f"dsu_pct_docentes_superior_{etapa}", FLOAT),
            (f"is_dsu_pct_docentes_superior_{etapa}_missing", BOOLEAN),
        )
    },
    "is_razao_alunos_docente_missing": BOOLEAN,
    "is_razao_alunos_docente_nao_aplicavel": BOOLEAN,
    "is_razao_alunos_docente_inconsistente": BOOLEAN,
    "is_razao_alunos_docente_abaixo_porte": BOOLEAN,
}

_MART_ESCOLA_INDICADORES: Final[dict[str, str]] = {
    "co_entidade": STRING,
    "nu_ano_censo": INTEGER,
    "no_entidade": STRING,
    "co_municipio": STRING,
    "no_municipio": STRING,
    "cnpj_raiz_mantenedora": STRING,
    "is_cnpj_generic": BOOLEAN,
    "is_oferta_desconhecida": BOOLEAN,
    "qt_mat_bas": INTEGER,
    "is_qt_mat_bas_missing": BOOLEAN,
    "qt_mat_creche": INTEGER,
    "qt_mat_pre": INTEGER,
    "qt_mat_fund_ai": INTEGER,
    "qt_mat_fund_af": INTEGER,
    "qt_mat_med": INTEGER,
    "qt_mat_prof": INTEGER,
    "qt_mat_eja": INTEGER,
    "qt_mat_esp": INTEGER,
    "prev_qt_mat_bas": INTEGER,
    "crescimento_yoy_pct": FLOAT,
    "saldo_serie_matriculas": INTEGER,
    "retencao_liquida_proxy_pct": FLOAT,
    "cagr_pct": FLOAT,
    "ano_ini_cagr": INTEGER,
    "ano_fim_cagr": INTEGER,
    "tx_aprov_fund_t": FLOAT,
    "tx_reprov_fund_t": FLOAT,
    "tx_aband_fund_t": FLOAT,
    "tx_aprov_med_t": FLOAT,
    "tx_reprov_med_t": FLOAT,
    "tx_aband_med_t": FLOAT,
    "is_tx_aprov_fund_t_missing": BOOLEAN,
    "is_tx_aprov_med_t_missing": BOOLEAN,
    "is_tx_reprov_fund_t_missing": BOOLEAN,
    "is_tx_aband_fund_t_missing": BOOLEAN,
    "share_privado_pct": FLOAT,
    "share_total_pct": FLOAT,
    "is_abaixo_porte": BOOLEAN,
    "hhi_municipio_priv_escola_bas": FLOAT,
    "rank_mat_municipio": INTEGER,
    "rank_crec_municipio": INTEGER,
    "rank_crec_mg": INTEGER,
    "flg_entrou_mercado": BOOLEAN,
    "n_etapas_metodologia_incomparavel": INTEGER,
    **_EFICIENCIA,
}

_MART_COMPETIDORES: Final[dict[str, str]] = {
    "nu_ano_censo": INTEGER,
    "co_entidade": STRING,
    "no_entidade": STRING,
    "co_municipio": STRING,
    "qt_mat_bas": INTEGER,
    "rank_mat_bas_municipio": INTEGER,
    "n_concorrentes_privados_municipio": INTEGER,
    "n_concorrentes_com_matricula_bas": INTEGER,
    "n_concorrentes_creche_xself": INTEGER,
    "n_concorrentes_pre_xself": INTEGER,
    "n_concorrentes_fund_ai_xself": INTEGER,
    "n_concorrentes_fund_af_xself": INTEGER,
    "n_concorrentes_med_xself": INTEGER,
    "lider_no_entidade": STRING,
    "lider_qt_mat_bas": INTEGER,
    "gap_mat_bas_para_lider": INTEGER,
}

_MART_MERCADO: Final[dict[str, str]] = {
    "co_municipio": STRING,
    "nu_ano_censo": INTEGER,
    "etapa": STRING,
    "n_escolas_ativas": INTEGER,
    "n_escolas_publicas": INTEGER,
    "n_escolas_privadas": INTEGER,
    "n_escolas_mat_linha_missing": INTEGER,
    "n_escolas_mat_valor_missing": INTEGER,
    "n_escolas_mat_missing": INTEGER,
    "n_escolas_com_linha_matricula": INTEGER,
    "qt_mat_total": FLOAT,
    "qt_mat_publica": FLOAT,
    "qt_mat_privada": FLOAT,
    "pct_privada_no_total_pct": FLOAT,
    "n_escolas_entraram": FLOAT,
    "n_escolas_ativas_com_baseline": FLOAT,
    "n_escolas_sairam": INTEGER,
    # Eficiência agregada (`mvp-5`, card `t_f9b7b7d0`): o contrato declara
    # `BIGINT` para `n_escolas_razao`, mas o `INFORMATION_SCHEMA` reporta
    # `INT64` e `normalize_type` só traduz `INT64→INTEGER` — declarar `BIGINT`
    # quebraria o startup (fail-closed).
    "n_escolas_razao": INTEGER,
    "razao_alunos_docente_vinculo": FLOAT,
    "is_sigilo_agregado": BOOLEAN,
}

_MART_CONCENTRACAO: Final[dict[str, str]] = {
    "co_municipio": STRING,
    "nu_ano_censo": INTEGER,
    "etapa": STRING,
    "recorte": STRING,
    "nivel": STRING,
    "n_competidores": INTEGER,
    "hhi": FLOAT,
    "share_lider_pct": FLOAT,
    "c4_pct": FLOAT,
    "soma_share_pct": FLOAT,
}

_MART_MARKET_SHARE: Final[dict[str, str]] = {
    "co_municipio": STRING,
    "nu_ano_censo": INTEGER,
    "etapa": STRING,
    "entidade_tipo": STRING,
    "id_entidade": STRING,
    "no_entidade": STRING,
    "n_unidades": INTEGER,
    "mat_entidade": FLOAT,
    "n_escolas_privadas": INTEGER,
    "n_escolas_ativas": INTEGER,
    "qt_mat_privada": FLOAT,
    "qt_mat_total": FLOAT,
    "share_privado_pct": FLOAT,
    "share_total_pct": FLOAT,
    "is_abaixo_porte": BOOLEAN,
}

_DIM_GEOGRAFIA: Final[dict[str, str]] = {
    "co_municipio": STRING,
    "no_municipio": STRING,
    "co_uf": STRING,
    "sg_uf": STRING,
    "is_mg": BOOLEAN,
}

#: `dim_mantenedora` (`serving-marts/mvp-7`, card `t_91a67e85`): 6 colunas
#: publicadas. `razao_social` é a razão social da empresa na Receita Federal
#: (dados abertos do CNPJ) — `NULL` quando a raiz não tem empresa na RFB;
#: `no_grupo` continua sendo o rótulo do Censo (`'Rede CNPJ <raiz>'`).
_DIM_MANTENEDORA: Final[dict[str, str]] = {
    "cnpj_raiz_mantenedora": STRING,
    "cnpj_completo_amostra": STRING,
    "no_municipio_principal": STRING,
    "nu_ano_ultimo_registro": INTEGER,
    "no_grupo": STRING,
    "razao_social": STRING,
}

#: Dimensão corrente da geolocalização da escola (`A3` do plano). 13 colunas, com
#: os tipos reportados por `INFORMATION_SCHEMA.COLUMNS` do serving — `geom` é
#: `GEOGRAPHY` e `geocoded_at` é `STRING` (não TIMESTAMP). `address_hash` e
#: `is_current` existem aqui para a validação fechar as 13, mas não são expostos
#: pela API (auditoria interna / constante da dimensão corrente).
_DIM_ESCOLA_GEOLOCALIZACAO: Final[dict[str, str]] = {
    "co_entidade": STRING,
    "endereco_origem": STRING,
    "ano_endereco_origem": INTEGER,
    "latitude": FLOAT,
    "longitude": FLOAT,
    "geom": GEOGRAPHY,
    "geocoder": STRING,
    "geocode_precision": STRING,
    "confidence_score": FLOAT,
    "geocoded_at": STRING,
    "address_hash": STRING,
    "is_current": INTEGER,
    "needs_review": INTEGER,
}

#: View de publicação (adicionada no `mvp-2`, derivada de `__publish_pointer`):
#: 1 linha com o run ativo. É a **única** fonte de versão/anos em runtime — a API
#: nunca lê o ponteiro cru (decisão D2 do card `t_a47b53c7`).
_META_PUBLICACAO: Final[dict[str, str]] = {
    "active_run_id": STRING,
    "generation": INTEGER,
    "published_at": TIMESTAMP,
    "anos_disponiveis": ARRAY_INT64,
    "ano_mais_recente": INTEGER,
}

#: `mart_contexto_municipio` (`serving-marts/mvp-5`): uma linha por município de
#: MG com população por faixa etária (Censo Demográfico 2022), renda do
#: responsável e estimativa populacional (DPP). Tipos conforme
#: `INFORMATION_SCHEMA.COLUMNS` de `panorama-escola-staging.panorama_serving`
#: (consulta em 2026-12-06, ordem `ordinal_position`, 29 colunas). Todas as
#: colunas entram: a projeção dos endpoints é `_columns(table)`, derivada deste
#: dict — não existe allowlist paralela de resposta que valide só um subconjunto.
_MART_CONTEXTO_MUNICIPIO: Final[dict[str, str]] = {
    "co_municipio": STRING,
    "nu_ano_referencia": INTEGER,
    "pop_total": INTEGER,
    "pop_0_4": INTEGER,
    "pop_5_9": INTEGER,
    "pop_10_14": INTEGER,
    "pop_15_19": INTEGER,
    "pop_20_24": INTEGER,
    "pop_25_29": INTEGER,
    "pop_30_39": INTEGER,
    "pop_40_49": INTEGER,
    "pop_50_59": INTEGER,
    "pop_60_69": INTEGER,
    "pop_70_mais": INTEGER,
    "pop_5_14": INTEGER,
    "qt_responsaveis_dpp": INTEGER,
    "renda_responsavel_media": FLOAT,
    "renda_responsavel_mediana": FLOAT,
    "pop_estimada": INTEGER,
    "nu_ano_estimativa": INTEGER,
    "fonte_edicao_demografia": STRING,
    "fonte_arquivo_demografia": STRING,
    "sha256_insumo_demografia": STRING,
    "fonte_edicao_renda": STRING,
    "fonte_arquivo_renda": STRING,
    "sha256_insumo_renda": STRING,
    "fonte_edicao_pop": STRING,
    "fonte_arquivo_pop": STRING,
    "sha256_insumo_pop": STRING,
}

#: `dim_razao_educacao` (`serving-marts/mvp-5`): classes de renda da POF com a
#: razão despesa-educação/renda e os limites equivalentes no Censo 2022. Tipos
#: conforme `INFORMATION_SCHEMA.COLUMNS` de
#: `panorama-escola-staging.panorama_serving` (consulta em 2026-12-06, ordem
#: `ordinal_position`, 31 colunas). `data_referencia_precos` é **STRING** no
#: serving (não DATE) e `qt_familias_expandida`/`qt_ucs_amostra` são INTEGER.
#: Todas as colunas entram pela mesma razão do mart de contexto: a projeção é
#: `_columns(table)`, sem allowlist paralela.
_DIM_RAZAO_EDUCACAO: Final[dict[str, str]] = {
    "edicao": STRING,
    "fl_edicao_calibracao": BOOLEAN,
    "classe_ordem": INTEGER,
    "classe_rotulo": STRING,
    "renda_lim_inf_brl": FLOAT,
    "renda_lim_sup_brl": FLOAT,
    "renda_media_mensal_brl": FLOAT,
    "despesa_educacao_media_mensal_brl": FLOAT,
    "razao_educacao_renda": FLOAT,
    "qt_familias_expandida": INTEGER,
    "qt_ucs_amostra": INTEGER,
    "data_referencia_precos": STRING,
    "faixa_censo_id": STRING,
    "censo_lim_inf_brl": FLOAT,
    "censo_lim_sup_brl": FLOAT,
    "sm_ref_pof_brl": FLOAT,
    "sm_ref_censo_brl": FLOAT,
    # Proveniência dos três insumos da POF publicados no serving.
    "fonte_despesa_url": STRING,
    "fonte_despesa_membro": STRING,
    "fonte_despesa_aba": STRING,
    "sha256_despesa_zip": STRING,
    "sha256_despesa_membro": STRING,
    "fonte_renda_url": STRING,
    "fonte_renda_membro": STRING,
    "fonte_renda_aba": STRING,
    "sha256_renda_zip": STRING,
    "sha256_renda_membro": STRING,
    "fonte_microdados_url": STRING,
    "fonte_microdados_membro": STRING,
    "sha256_microdados_zip": STRING,
    "sha256_microdados_membro": STRING,
}

#: `fato_escola_etapa_ano` (grão escola × ano × etapa): só as colunas que a
#: razão por etapa (`GET /v1/schools/{co_entidade}/indicators`) usa — valor
#: aproximado (`razao_alunos_docente_aprox`, NULL em `bas`), a flag `tem_*` e as
#: 4 flags D3 exclusivas. A view tem 43 colunas; projetar todas infla o custo
#: (o teto por consulta é 256 MB) e não há uso para as demais. Tipos conferidos
#: no `INFORMATION_SCHEMA` de `panorama-escola-staging.panorama_serving`.
_FATO_ESCOLA_ETAPA_ANO: Final[dict[str, str]] = {
    "nu_ano_censo": INTEGER,
    "co_entidade": STRING,
    "etapa": STRING,
    "razao_alunos_docente_aprox": FLOAT,
    "tem_razao_alunos_docente": BOOLEAN,
    "is_razao_alunos_docente_missing": BOOLEAN,
    "is_razao_alunos_docente_nao_aplicavel": BOOLEAN,
    "is_razao_alunos_docente_inconsistente": BOOLEAN,
    "is_razao_alunos_docente_abaixo_porte": BOOLEAN,
}

#: `mart_escola_resultado` (contrato `mvp-6`, card `t_1a065e57`): resultado do
#: ENEM por escola (MG, 2024–2025), grão `(co_entidade, nu_ano_censo)`. As 18
#: colunas publicadas, tipos conforme `INFORMATION_SCHEMA.COLUMNS` de
#: `panorama-escola-staging.panorama_serving` (consulta em 2026-12-21). Todas
#: entram: a projeção da rota é `_columns(table)`, derivada deste dict.
_MART_ESCOLA_RESULTADO: Final[dict[str, str]] = {
    "nu_ano_censo": INTEGER,
    "co_entidade": STRING,
    "sg_uf": STRING,
    "co_municipio": STRING,
    "no_entidade": STRING,
    "qt_participantes": INTEGER,
    "is_sem_participante_enem": BOOLEAN,
    "is_abaixo_n_minimo": BOOLEAN,
    "qt_nota_cn": INTEGER,
    "qt_nota_ch": INTEGER,
    "qt_nota_lc": INTEGER,
    "qt_nota_mt": INTEGER,
    "qt_nota_redacao": INTEGER,
    "media_cn": FLOAT,
    "media_ch": FLOAT,
    "media_lc": FLOAT,
    "media_mt": FLOAT,
    "media_redacao": FLOAT,
}

#: `mart_potencial_escola` (contrato `mvp-8`, card `t_1a424fa7`): estimativa de
#: gasto potencial por aluno e na escola (min–max entre os anéis 1,5/3/5 km),
#: grão `(co_entidade, nu_ano_censo)`. As **16** colunas publicadas, tipos
#: conforme `INFORMATION_SCHEMA.COLUMNS` de
#: `panorama-escola-staging.panorama_serving` (consulta em 2026-12-23). Todas
#: entram aqui (validação fail-closed no boot); a projeção da rota é
#: `_columns(table, exclude=...)` — `is_geocode_utilizavel` é redundante com
#: `status_estimativa` e não é campo de resposta.
_MART_POTENCIAL_ESCOLA: Final[dict[str, str]] = {
    "co_entidade": STRING,
    "nu_ano_censo": INTEGER,
    "is_geocode_utilizavel": BOOLEAN,
    "motivo_sem_raio": STRING,
    "ticket_implicito_min": FLOAT,
    "ticket_implicito_max": FLOAT,
    "ticket_implicito_anel_1_5": FLOAT,
    "ticket_implicito_anel_3": FLOAT,
    "ticket_implicito_anel_5": FLOAT,
    "razao_ticket_aneis": FLOAT,
    "flg_divergencia_ticket_anel": BOOLEAN,
    "qt_mat_bas": INTEGER,
    "is_qt_mat_bas_missing": BOOLEAN,
    "estimativa_gasto_escola_min_mensal": FLOAT,
    "estimativa_gasto_escola_max_mensal": FLOAT,
    "status_estimativa": STRING,
}

#: tabela -> {coluna: tipo}. Só tabelas usadas pela v1.
EXPECTED_COLUMNS: Final[dict[str, dict[str, str]]] = {
    "dim_escola": _DIM_ESCOLA,
    "fato_escola_etapa_ano": _FATO_ESCOLA_ETAPA_ANO,
    "dim_escola_geolocalizacao": _DIM_ESCOLA_GEOLOCALIZACAO,
    "dim_geografia": _DIM_GEOGRAFIA,
    "dim_mantenedora": _DIM_MANTENEDORA,
    "dim_razao_educacao": _DIM_RAZAO_EDUCACAO,
    "mart_contexto_municipio": _MART_CONTEXTO_MUNICIPIO,
    "mart_escola": _MART_ESCOLA,
    "mart_escola_indicadores": _MART_ESCOLA_INDICADORES,
    "mart_escola_resultado": _MART_ESCOLA_RESULTADO,
    "mart_competidores": _MART_COMPETIDORES,
    "mart_mercado": _MART_MERCADO,
    "mart_concentracao": _MART_CONCENTRACAO,
    "mart_market_share": _MART_MARKET_SHARE,
    "mart_potencial_escola": _MART_POTENCIAL_ESCOLA,
    "meta_publicacao": _META_PUBLICACAO,
}
