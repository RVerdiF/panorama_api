"""Textos e rótulos das telas — fonte única das regras de exibição (plano §1).

Nada aqui fala com o repositório: são apenas decisões de vocabulário. Rótulo de
métrica, tradução de `meta.avisos`, nome de etapa e a definição da comparação
municipal vivem neste módulo para que todas as telas digam a mesma coisa.

Proibições que este módulo materializa:

* `retencao_liquida_proxy_pct` **nunca** é "evasão": o rótulo diz explicitamente
  que não é taxa de evasão (`docs/escopo-adiado-v1.md`);
* a comparação é **municipal** — "raio", "próximos" e "na região" não existem.
"""

from __future__ import annotations

from typing import Mapping, Sequence

from panorama_api.contract import (
    DEFINICAO_RETENCAO,
    NOTAS_EFICIENCIA,
    UNIVERSO_ESCOLAS_ATIVAS_MG,
    UNIVERSO_ESCOLAS_MG,
    UNIVERSO_PRIVADAS_ATIVAS_MG,
    Etapa,
)
from panorama_api.web.dados import DEFINICAO_SIGILO
from panorama_api.web.dados import DESCRICAO_COMPETIDORES

#: Rótulos canônicos do proxy de retenção (contrato 2b R4). A métrica se chama
#: "proxy de retenção líquida"; o complemento existe para impedir que o número
#: seja lido como taxa de evasão.
ROTULO_RETENCAO = "Proxy de retenção líquida (não é taxa de evasão)"

#: Posições de **crescimento** da série (`rank_crec_municipio`/`rank_crec_mg`).
#: `crec` é abreviação de *crescimento* (`crescimento_yoy_pct`), não de creche —
#: lida como "creche", a linha exibia posição de creche para escola sem creche
#: nenhuma (escola 31005371, `qt_mat_creche = 0`). Literais do protótipo 15/12
#: (`app.js` do design): o sentido "1.º = maior crescimento" vive no `<small>`
#: de cada linha, não no rótulo.
ROTULO_POSICAO_CRESCIMENTO_MUNICIPIO = (
    "Posição por crescimento anual da matrícula no município"
)
ROTULO_POSICAO_CRESCIMENTO_MG = (
    "Posição por crescimento anual da matrícula em Minas Gerais"
)

#: Definição visível da concorrência na ficha, literal ao protótipo
#: (`panorama-escola-escola.html:114`): mesma unidade geográfica (município) e
#: mesmo ano. A forma longa (`DESCRICAO_COMPETIDORES`, com "censitário (MG)")
#: é a da metodologia/contrato e não aparece na ficha.
DEFINICAO_CONCORRENCIA = "escolas privadas ativas no mesmo município e ano."

#: Universo de cada resposta do contrato, traduzido para leitura humana
#: (contrato 2b R1). Compartilhado entre a metodologia e as telas que exibem
#: `meta.universo` — a mesma string, sem duas cópias que possam divergir.
UNIVERSOS: Mapping[str, str] = {
    UNIVERSO_ESCOLAS_MG: "Todas as escolas do recorte (inclui inativas).",
    UNIVERSO_PRIVADAS_ATIVAS_MG: "Escolas privadas ativas no ano de referência.",
    UNIVERSO_ESCOLAS_ATIVAS_MG: "Escolas ativas no ano de referência.",
}

#: Título único da seção que não existe para a escola consultada (página 200).
NAO_SE_APLICA = "Não se aplica"
#: Motivo da seção ENEM fora do universo (copy do card `t_0d13e89c`).
MOTIVO_SECAO_ENEM = (
    "Não se aplica — o resultado do ENEM por escola só é publicado para "
    "escolas privadas ativas com ensino médio."
)
#: Aviso quando a consulta do ENEM falha: a ficha continua 200 com o aviso.
AVISO_SECAO_ENEM = (
    "Não foi possível consultar o resultado do ENEM por escola nesta "
    "requisição; o restante da ficha segue disponível."
)
#: Motivo da seção quando a escola está fora do universo de privadas ativas.
MOTIVO_FORA_DO_UNIVERSO_PRIVADO = (
    "Indicadores e comparação municipal existem apenas para escolas privadas "
    "ativas (universo privadas_ativas_mg)."
)
#: Motivo quando a escola É privada ativa mas a mart não tem a linha do ano
#: (o `/v1` responde 404 nesse caso — ausência de dado, nunca zero).
MOTIVO_SECAO_INDICADORES = (
    "Os indicadores só existem para escolas privadas ativas com matrícula da "
    "educação básica observada no ano de referência."
)
MOTIVO_SECAO_COMPETIDORES = (
    "A comparação municipal só existe para escolas privadas ativas com "
    "matrícula da educação básica observada no município e ano."
)

#: Rótulo do item de visão geral no subnav de seções.
ROTULO_VISAO_GERAL = "Visão geral"
#: Item do subnav que ancora a seção "Eficiência por etapa" (V9-E2). A âncora
#: só existe porque a seção nasce com a ficha; a ordem é a do protótipo
#: (depois de Visão geral).
ROTULO_EFICIENCIA = "Eficiência"
#: Item do subnav que ancora a seção "Mudanças ao longo do tempo" (V9-E3).
ROTULO_MUDANCAS = "Mudanças"
#: Item do subnav que ancora a seção "Localização" (V9-E4), entre Mudanças e
#: o mercado, como no protótipo 15/12.
ROTULO_LOCALIZACAO = "Localização"
#: Item do subnav que ancora a seção "Detalhe cadastral" (V9-E5), entre
#: Localização e o mercado, como no protótipo 15/12.
ROTULO_CADASTRO = "Cadastro"

#: Flag de mudança tri-estado do painel `#mudancas` (V9-E3): campo do
#: contrato + rótulo da coluna, na ordem do protótipo 15/12.
EVOLUCAO_FLAGS: tuple[tuple[str, str], ...] = (
    ("flg_nome_mudou", "Nome"),
    ("flg_municipio_mudou", "Município"),
    ("flg_mantenedora_mudou", "Mantenedora"),
    ("flg_categoria_mudou", "Categoria"),
    ("flg_situacao_mudou", "Situação"),
    ("flg_oferta_mudou", "Oferta"),
)
#: Estado → (marca, texto) literais do protótipo (`panorama-escola-escola.html:189-193`).
MUDANCA_ESTADOS: dict[str, tuple[str, str]] = {
    "mudou": ("●", "mudou"),
    "igual": ("○", "igual"),
    "sem-base": ("—", "sem base"),
}
#: `title` do estado `sem-base` (padrão da ficha): explica por que não há comparação.
TITULO_SEM_BASE = (
    "sem baseline: primeiro ano da série, retorno após lacuna ou oferta "
    "desconhecida em um dos anos"
)
#: Motivo da seção quando a escola não tem série de evolução (404 do `/evolution`).
MOTIVO_SEM_EVOLUCAO = (
    "não há série de mudanças de atributo para esta escola no recorte de Minas Gerais."
)

#: Etapas do painel "Eficiência por etapa", na ordem do protótipo 15/12
#: (`dados.js` → `eficiencia.etapas`): total oficial + as cinco subetapas.
ETAPAS_EFICIENCIA: tuple[tuple[str, str], ...] = (
    ("bas", "Educação básica"),
    ("creche", "Creche"),
    ("pre", "Pré-escola"),
    ("fund_ai", "Ensino fundamental I"),
    ("fund_af", "Ensino fundamental II"),
    ("med", "Ensino médio"),
)

#: Indicadores de presença do Censo (tri-estado `possui_*`): chave, nome e
#: campo do `/v1`. `None` = não avaliado/desconhecido — nunca 0.
PRESENCA_INDICADORES: tuple[tuple[str, str, str], ...] = (
    ("atu", "ATU", "possui_atu"),
    ("had", "HAD", "possui_had"),
    ("dsu", "DSU", "possui_dsu"),
)

#: Texto e `title` literais do protótipo (`app.js` do design, tri-estado).
PRESENCA_TEXTO: dict[str, str] = {
    "sim": "publicado",
    "nao": "não publicado",
    "desconhecido": "desconhecido",
}
PRESENCA_TITULO: dict[str, str] = {
    "sim": "possui_* = true: o INEP publica o indicador para a escola",
    "nao": "possui_* = false: o indicador não é publicado para a escola",
    "desconhecido": "possui_* = null: o Censo não informa se o indicador existe",
}

#: Marca e texto literal de cada estado de ausência do painel de eficiência
#: (`ROTULOS_ESTADO` do `app.js` do protótipo). ``valor`` tem texto próprio.
ESTADOS_AUSENCIA: dict[str, tuple[str, str]] = {
    "sem-dado": ("∅", "sem dado"),
    "nao-aplicavel": ("—", "não se aplica"),
    "inconsistente": ("!", "inconsistente"),
    "abaixo-porte": ("<10", "abaixo do porte"),
    # Sigilo agregado (I3) do mercado (D0 do protótipo): a marca é o `§` e o
    # texto do estado leva o `n` da linha (`sigilo (n = 2)`), montado em
    # `web/mercado.py`. Estado próprio: nunca se confunde com `sem-dado`.
    "sigilo": ("§", "sigilo"),
}

#: Motivos e textos do bloco `#razao-agregada` do mercado — literais do
#: protótipo (`panorama-escola-mercado.html` pós-D0). O `title` do valor traz o
#: número integral; o do sigilo leva o `n` que explica a supressão.
MOTIVO_SIGILO_AGREGADO = (
    "sigilo estatístico (I3): n_escolas_razao = {n} < 3 (mínimo de 3 escolas "
    "para publicar o agregado) — valor suprimido; não é zero"
)
TEXTO_SIGILO_AGREGADO = "sigilo (n = {n})"
MOTIVO_RAZAO_AGREGADA_VALOR = (
    "{valor} — Σ matrícula / Σ docentes; razão por vínculo (n = {n})"
)
#: Subetapas (o protótipo pós-D0 não repete "Σ matrícula / Σ docentes" fora do total).
MOTIVO_RAZAO_AGREGADA_VALOR_ETAPA = "{valor} — razão por vínculo (n = {n})"
MOTIVO_RAZAO_AGREGADA_NAO_APLICAVEL = (
    "etapa sem indicador de razão alunos/docente (prof/eja/esp)"
)
MOTIVO_RAZAO_AGREGADA_SEM_DADO = (
    "valor ausente na fonte sem flag de sigilo"
)

#: Motivos (vão no `title` da célula) — literais do protótipo quando existem,
#: e o nome da flag de origem para que a ausência seja rastreável.
MOTIVO_EFICIENCIA_BAS_ATU_HAD = (
    "ATU, HAD e DSU são publicados por etapa; não há publicação oficial para o "
    "total da educação básica."
)
MOTIVO_EFICIENCIA_BAS_DSU = "Não há DSU para o total; o indicador é por etapa."
MOTIVO_EFICIENCIA_VALOR_AUSENTE = "valor ausente"
MOTIVO_RAZAO_BAS_VALOR = (
    "Matrícula BAS ÷ docentes BAS — razão exata do contrato (por vínculo)."
)
MOTIVO_RAZAO_BAS_MISSING = (
    "is_razao_alunos_docente_missing — numerador ou denominador ausente na fonte."
)
MOTIVO_RAZAO_BAS_NAO_APLICAVEL = (
    "is_razao_alunos_docente_nao_aplicavel — escola não oferta a etapa (0 ÷ 0)."
)
MOTIVO_RAZAO_BAS_INCONSISTENTE = (
    "is_razao_alunos_docente_inconsistente — denominador 0 com numerador maior que 0."
)
MOTIVO_RAZAO_BAS_ABAIXO_PORTE = (
    "is_razao_alunos_docente_abaixo_porte — matrícula da etapa abaixo do porte "
    "mínimo (10)."
)
#: Razão alunos/docente **aproximada** por etapa (`fato_escola_etapa_ano`):
#: o valor e a ausência seguem as mesmas 4 flags D3 exclusivas do BAS (mesma
#: precedência); o nome da flag de origem vai no `title` com a etapa (ex.:
#: `is_razao_alunos_docente_aprox_creche_missing`).
MOTIVO_RAZAO_ETAPA_VALOR = (
    "Matrícula da etapa ÷ docentes da etapa — razão aproximada "
    "(eficiencia_etapa_aproximacao: o docente que leciona em várias etapas é "
    "contado em cada uma)."
)
MOTIVO_RAZAO_ETAPA_MISSING = (
    "is_razao_alunos_docente_aprox_{etapa}_missing — numerador ou denominador "
    "ausente na fonte."
)
MOTIVO_RAZAO_ETAPA_NAO_APLICAVEL = (
    "is_razao_alunos_docente_aprox_{etapa}_nao_aplicavel — escola não oferta a "
    "etapa (0 ÷ 0)."
)
MOTIVO_RAZAO_ETAPA_INCONSISTENTE = (
    "is_razao_alunos_docente_aprox_{etapa}_inconsistente — denominador 0 com "
    "numerador maior que 0."
)
MOTIVO_RAZAO_ETAPA_ABAIXO_PORTE = (
    "is_razao_alunos_docente_aprox_{etapa}_abaixo_porte — matrícula da etapa "
    "abaixo do porte mínimo (10)."
)
#: Linha de orientação por âncoras dentro da própria página (sem JS).
TEXTO_NESTA_PAGINA = "Nesta página:"

#: Nota da Visão geral quando a seção de indicadores não existe para a escola.
#: A decisão é tomada sem consulta, pelo item mais recente da série de `history`.
MOTIVO_SECAO_ESCOLA_PUBLICA = (
    "Indicadores e concorrência: não se aplica a escola pública."
)
MOTIVO_SECAO_ESCOLA_INATIVA = (
    "Indicadores e concorrência: não se aplica a escola inativa."
)

#: Comparação municipal ausente no **ano dos indicadores**: a seção mostra "sem
#: dado" com este motivo, nunca 0 (AGENTS.md §6).
MOTIVO_SEM_COMPARACAO = "sem linha de comparação municipal para {ano}"

#: Título da página de comparação entre duas escolas (card C4) e do link de
#: entrada na ficha. O texto é o mesmo nas duas pontas: o leitor reconhece o
#: destino pelo rótulo.
TITULO_COMPARACAO = "Comparação entre escolas"
ROTULO_COMPARAR_ENTRADA = "Comparar com outra escola"
ROTULO_COMPARAR_COM_ESTA = "Comparar com esta"

#: Escolas de municípios diferentes são permitidas na comparação lado a lado,
#: mas a leitura municipal (participação e posição) não vale para o par.
MOTIVO_MUNICIPIOS_DIFERENTES = (
    "As escolas estão em municípios diferentes: a comparação municipal "
    "(participação no mercado e posição) não se aplica a este par."
)

#: Sem ano censitário em comum, a oferta por etapa não tem ano de referência
#: comum — dizer "não se aplica" é mais honesto que escolher o ano de uma delas.
MOTIVO_SEM_ANO_COMUM = (
    "As duas escolas não têm ano censitário em comum na série: a oferta e a "
    "matrícula por etapa não podem ser comparadas no mesmo ano."
)

#: Estado legítimo da tela de mercado: a mart não tem linha de share para a
#: etapa, ou seja, nenhuma escola privada do recorte tem matrícula observada.
#: **Não** é ausência de mercado nem share de 0% para as escolas ausentes.
MOTIVO_SEM_PRIVADAS = "mercado sem escolas privadas com matrícula"

#: Página da lista de share além do fim (`offset > 0` com `items: []`). O
#: contrato não tem `total`, então página vazia **não** prova ausência de
#: mercado: só prova que não há mais linhas naquele offset. A tela oferece a
#: volta à 1ª página em vez de afirmar que o município não tem escolas privadas
#: (achado C2 do card `t_3ea9454f`).
MOTIVO_ALEM_DO_FIM = "Não há mais escolas nesta página."

#: `n_escolas_entraram`/`n_escolas_ativas_com_baseline`/`n_escolas_sairam` são
#: NULL no primeiro ano da série (não há baseline anterior). Ausência de dado,
#: nunca zero.
MOTIVO_ENTRADA_SAIDA = (
    "No primeiro ano da série não há baseline anterior: entrada, base comparável "
    "e saída de escolas aparecem como sem dado — nunca como zero."
)

#: Motivo da linha de um ano que existe no intervalo da série mas não tem
#: registro na fonte (a mart não traz a linha daquele ano censitário). O ano
#: continua visível para que a lacuna não desapareça da tabela.
MOTIVO_ANO_AUSENTE = "ano ausente na fonte"

#: Texto curto da oferta desconhecida (marcador inline de célula/lista). O
#: nome é o mesmo do estado tri-estado ("Desconhecido"); a flag interna
#: `is_oferta_desconhecida` nunca é exibida.
TEXTO_OFERTA_DESCONHECIDA = "Oferta desconhecida"

#: Explicação completa da oferta desconhecida, usada na ficha e na metodologia.
EXPLICACAO_OFERTA_DESCONHECIDA = (
    "Oferta desconhecida significa que a base não informou a oferta daquela "
    "etapa no ano. Leia essas células como ausência de informação, não como "
    "ausência de oferta."
)

#: Texto curto do porte mínimo de comparabilidade (célula de lista/tabela).
TEXTO_ABAIXO_PORTE = "abaixo do porte mínimo de comparabilidade"

#: Explicação completa do porte mínimo, usada na ficha e na metodologia.
EXPLICACAO_ABAIXO_PORTE = (
    "A escola está abaixo do porte mínimo de comparabilidade: os indicadores "
    "comparativos existem, mas devem ser lidos com cautela."
)

#: Código do aviso de metodologia não comparável — o que aparece hoje nas
#: fichas. É o único código que a metodologia exibe: é por ele que o usuário
#: reconhece, na ficha, o aviso explicado lá.
AVISO_METODOLOGIA_CODIGO = "METODOLOGIA_INCOMPARAVEL_2025"

#: Por que a série de uma etapa deixa de ser comparável. Vem da macro
#: `inep_metodologia_incomparavel` do dbt (educação profissional e EJA a partir
#: de 2025): o aviso existe para que a comparação ano a ano não seja feita às
#: cegas.
EXPLICACAO_METODOLOGIA_INCOMPARAVEL = (
    "Educação profissional e EJA mudaram a metodologia de coleta do Censo "
    "Escolar a partir de 2025 (a matrícula passou a ser subdividida). A série "
    "dessas duas etapas não é diretamente comparável entre 2024 e 2025: "
    "compare 2020–2024 entre si e leia 2025 em diante como um novo patamar. "
    "As demais etapas não são afetadas."
)

#: Nome de exibição da etapa que o seletor mostra quando não foi informada:
#: `bas` é o total oficial do Censo (a leitura municipal padrão), não a soma das
#: subetapas (`docs/api-v1.md`).
ETAPA_PADRAO_MERCADO = "bas"

#: Municípios da marquise da landing, por código IBGE (plano `landing-d2.md`
#: §5). São nomes reais da lista versionada — o template nunca escreve o nome,
#: e um teste garante que todo código existe em `municipios_mg()`. Nada de
#: número: a marquise é decorativa (`aria-hidden`) e não afirma dado nenhum.
MARQUISE_MUNICIPIOS: tuple[str, ...] = (
    "3106200",  # Belo Horizonte
    "3170206",  # Uberlândia
    "3136702",  # Juiz de Fora
    "3118601",  # Contagem
    "3106705",  # Betim
    "3143302",  # Montes Claros
    "3170107",  # Uberaba
    "3127701",  # Governador Valadares
    "3131307",  # Ipatinga
    "3167202",  # Sete Lagoas
    "3122306",  # Divinópolis
    "3157807",  # Santa Luzia
    "3151800",  # Poços de Caldas
    "3170701",  # Varginha
    "3148004",  # Patos de Minas
)

#: Nome de exibição de cada etapa. `bas` é o total oficial, não a soma das
#: subetapas (`docs/api-v1.md`).
ETAPAS_ROTULOS: dict[Etapa, str] = {
    "bas": "Educação básica (total)",
    "creche": "Creche",
    "pre": "Pré-escola",
    "fund_ai": "Ensino fundamental — anos iniciais",
    "fund_af": "Ensino fundamental — anos finais",
    "med": "Ensino médio",
    "prof": "Educação profissional",
    "eja": "EJA",
    "esp": "Educação especial",
}

#: Filtros da busca `/app/` (card `t_6a9f6b6f`): rótulos literais do protótipo
#: (`panorama-escola-busca.html:71-99`) e o código que a rota aceita. A
#: allowlist que vale é a do SQL (`queries.ETAPAS_RECORTE`/`SITUACOES_RECORTE`);
#: um teste trava as duas listas juntas.
OPCOES_ETAPA_BUSCA: tuple[tuple[str, str], ...] = (
    ("creche", "Creche"),
    ("pre", "Pré-escola"),
    ("fund_ai", "Ensino fundamental I"),
    ("fund_af", "Ensino fundamental II"),
    ("med", "Ensino médio"),
)
OPCOES_SITUACAO_BUSCA: tuple[tuple[str, str], ...] = (
    ("1", "Em atividade"),
    ("2", "Paralisada"),
)

#: Grupos semânticos da tabela "Oferta e matrícula por etapa" (card F11). As
#: nove linhas têm naturezas diferentes: listadas como etapas irmãs, somavam
#: 2.061 alunos numa escola de 680 (total oficial 680 + ensino médio 680 +
#: educação profissional 680 + educação especial 21). Cada grupo diz, no
#: próprio título e na nota, se soma ou não ao total.
#: Títulos e `small` dos grupos de oferta, literais ao protótipo (`app.js`
#: 684-692).
TITULO_GRUPO_TOTAL = "Total"
NOTA_GRUPO_TOTAL = (
    "educação básica — total oficial do Censo, não é a soma das subetapas"
)
TITULO_GRUPO_ETAPAS = "Etapas aditivas"
NOTA_GRUPO_ETAPAS = "somam ao total quando não há lacuna"
TITULO_GRUPO_MODALIDADES = "Modalidades e subconjuntos"
NOTA_GRUPO_MODALIDADES = "não somam ao total — se sobrepõem às etapas"

#: Definições publicadas em `meta.definicoes` e reexibidas na metodologia.
#: As 4 notas de eficiência são cópia literal do contrato (`NOTAS_EFICIENCIA`
#: é a fonte única — os textos não são recopiados aqui); a igualdade com o
#: `marts_contract.json` é travada por `tests/unit/test_notas_eficiencia.py`.
#: Aparecem na metodologia e nos blocos que as citam.
DEFINICOES: dict[str, str] = {
    "retencao_liquida_proxy_pct": DEFINICAO_RETENCAO,
    "competidores": DESCRICAO_COMPETIDORES,
    **NOTAS_EFICIENCIA,
    "sigilo_agregado": DEFINICAO_SIGILO,
}

#: Tradução dos códigos de `meta.avisos` para texto de tela, em português.
#: Nenhum código interno do contrato aparece como texto de aviso: o leitor vê a
#: explicação (a conferência com o JSON fica na metodologia).
_AVISOS: dict[str, str] = {
    "IS_ABAIXO_PORTE": "Escola abaixo do porte mínimo de comparabilidade",
    "SIGILO_AGREGADO": (
        "Há célula sigilosa neste recorte: parte dos indicadores não é "
        "publicada por sigilo estatístico"
    ),
}
_AVISO_METODOLOGIA = "Etapas com metodologia não comparável em {ano}"
_PREFIXO_METODOLOGIA = "METODOLOGIA_INCOMPARAVEL_"


def rotulo_etapa(etapa: str | None) -> str:
    """Nome de exibição da etapa; `None` = resposta cobre as 9 etapas."""
    if etapa is None:
        return "Todas as etapas"
    return ETAPAS_ROTULOS.get(etapa, etapa)  # type: ignore[arg-type]


def anos_publicados(anos: Sequence[int]) -> str:
    """Anos do Censo como o painel do recorte os exibe (spec §4).

    Lista contínua vira faixa com meia-risca (``2021–2025``): diz o mesmo que os
    cinco anos e ocupa menos na coluna do painel. Um buraco na lista força os
    anos separados por vírgula — a faixa prometeria um ano não publicado.
    """
    if len(anos) > 1 and all(
        seguinte - atual == 1 for atual, seguinte in zip(anos, anos[1:])
    ):
        return f"{anos[0]}–{anos[-1]}"
    return ", ".join(str(ano) for ano in anos)


def traduzir_aviso(codigo: str) -> str:
    """Traduz um código de `meta.avisos`; código desconhecido é exibido cru."""
    if codigo in _AVISOS:
        return _AVISOS[codigo]
    if codigo.startswith(_PREFIXO_METODOLOGIA):
        ano = codigo[len(_PREFIXO_METODOLOGIA) :]
        if ano.isascii() and ano.isdigit():
            return f"{_AVISO_METODOLOGIA.format(ano=ano)} ({codigo})"
    return codigo


def traduzir_avisos(codigos: list[str] | None) -> list[str]:
    """Traduz a lista de `meta.avisos` preservando a ordem e removendo vazios."""
    return [traduzir_aviso(codigo) for codigo in (codigos or ())]


#: Avisos de `meta.avisos` que a metodologia explica. O rótulo é a leitura
#: humana; o código do contrato aparece só na entrada de metodologia, porque é
#: ele que a ficha exibe hoje (o usuário precisa reconhecê-lo).
AVISOS_METODOLOGIA: tuple[tuple[str, str], ...] = (
    ("Porte mínimo de comparabilidade", EXPLICACAO_ABAIXO_PORTE),
    (
        f"Metodologia não comparável ({AVISO_METODOLOGIA_CODIGO})",
        EXPLICACAO_METODOLOGIA_INCOMPARAVEL,
    ),
)


__all__ = [
    "OPCOES_ETAPA_BUSCA",
    "OPCOES_SITUACAO_BUSCA",
    "AVISOS_METODOLOGIA",
    "AVISO_METODOLOGIA_CODIGO",
    "DEFINICAO_CONCORRENCIA",
    "DEFINICOES",
    "ESTADOS_AUSENCIA",
    "EVOLUCAO_FLAGS",
    "ETAPAS_EFICIENCIA",
    "ETAPAS_ROTULOS",
    "ETAPA_PADRAO_MERCADO",
    "MOTIVO_EFICIENCIA_BAS_ATU_HAD",
    "MOTIVO_EFICIENCIA_BAS_DSU",
    "MOTIVO_EFICIENCIA_VALOR_AUSENTE",
    "MOTIVO_RAZAO_BAS_ABAIXO_PORTE",
    "MOTIVO_RAZAO_BAS_INCONSISTENTE",
    "MOTIVO_RAZAO_BAS_MISSING",
    "MOTIVO_RAZAO_BAS_NAO_APLICAVEL",
    "MOTIVO_RAZAO_BAS_VALOR",
    "MOTIVO_RAZAO_ETAPA_ABAIXO_PORTE",
    "MOTIVO_RAZAO_ETAPA_INCONSISTENTE",
    "MOTIVO_RAZAO_ETAPA_MISSING",
    "MOTIVO_RAZAO_ETAPA_NAO_APLICAVEL",
    "MOTIVO_RAZAO_ETAPA_VALOR",
    "MOTIVO_RAZAO_AGREGADA_NAO_APLICAVEL",
    "MOTIVO_RAZAO_AGREGADA_SEM_DADO",
    "MOTIVO_RAZAO_AGREGADA_VALOR",
    "MOTIVO_RAZAO_AGREGADA_VALOR_ETAPA",
    "AVISO_SECAO_ENEM",
    "MOTIVO_SECAO_ENEM",
    "MOTIVO_SIGILO_AGREGADO",
    "TEXTO_SIGILO_AGREGADO",
    "PRESENCA_INDICADORES",
    "PRESENCA_TEXTO",
    "PRESENCA_TITULO",
    "MOTIVO_SEM_EVOLUCAO",
    "MUDANCA_ESTADOS",
    "ROTULO_CADASTRO",
    "ROTULO_EFICIENCIA",
    "ROTULO_LOCALIZACAO",
    "ROTULO_MUDANCAS",
    "TITULO_SEM_BASE",
    "EXPLICACAO_ABAIXO_PORTE",
    "EXPLICACAO_METODOLOGIA_INCOMPARAVEL",
    "EXPLICACAO_OFERTA_DESCONHECIDA",
    "MOTIVO_ANO_AUSENTE",
    "MOTIVO_ENTRADA_SAIDA",
    "MOTIVO_ALEM_DO_FIM",
    "MOTIVO_FORA_DO_UNIVERSO_PRIVADO",
    "MOTIVO_MUNICIPIOS_DIFERENTES",
    "MOTIVO_SECAO_COMPETIDORES",
    "MOTIVO_SECAO_ESCOLA_INATIVA",
    "MOTIVO_SECAO_ESCOLA_PUBLICA",
    "MOTIVO_SECAO_INDICADORES",
    "MOTIVO_SEM_ANO_COMUM",
    "MOTIVO_SEM_COMPARACAO",
    "MOTIVO_SEM_PRIVADAS",
    "MARQUISE_MUNICIPIOS",
    "NAO_SE_APLICA",
    "NOTA_GRUPO_ETAPAS",
    "NOTA_GRUPO_MODALIDADES",
    "NOTA_GRUPO_TOTAL",
    "ROTULO_COMPARAR_COM_ESTA",
    "ROTULO_COMPARAR_ENTRADA",
    "ROTULO_POSICAO_CRESCIMENTO_MG",
    "ROTULO_POSICAO_CRESCIMENTO_MUNICIPIO",
    "ROTULO_RETENCAO",
    "ROTULO_VISAO_GERAL",
    "TEXTO_ABAIXO_PORTE",
    "TEXTO_NESTA_PAGINA",
    "TEXTO_OFERTA_DESCONHECIDA",
    "TITULO_COMPARACAO",
    "TITULO_GRUPO_ETAPAS",
    "TITULO_GRUPO_MODALIDADES",
    "TITULO_GRUPO_TOTAL",
    "UNIVERSOS",
    "anos_publicados",
    "rotulo_etapa",
    "traduzir_aviso",
    "traduzir_avisos",
]
