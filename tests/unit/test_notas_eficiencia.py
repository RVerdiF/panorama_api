"""Notas metodológicas de eficiência e aviso de sigilo agregado (t_2f334dcc).

Os literais abaixo foram copiados de `publish/marts_contract.json` →
`notas_metodologicas` (`origin/main` de `panorama_escola`, serving `mvp-5`).
A API não lê o repositório de dados em runtime: estes literais são a única
cópia do contrato no lado da API e existem para detectar edição acidental do
texto metodológico. Se um teste falhar, **não** ajustar a expectativa — a
divergência é entre a API e o contrato publicado, e o contrato é a fonte.
"""

from __future__ import annotations

import pytest

from panorama_api.contract import NOTAS_EFICIENCIA
from panorama_api.schemas.common import aviso_sigilo_agregado

#: Texto exato de `publish/marts_contract.json` → `notas_metodologicas` (mvp-5).
NOTAS_CONTRATO = {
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


def test_notas_eficiencia_tem_exatamente_as_quatro_chaves() -> None:
    assert set(NOTAS_EFICIENCIA) == set(NOTAS_CONTRATO)
    assert len(NOTAS_EFICIENCIA) == 4


@pytest.mark.parametrize(("chave", "texto"), sorted(NOTAS_CONTRATO.items()))
def test_nota_eficiencia_e_identica_ao_contrato(chave: str, texto: str) -> None:
    assert chave in NOTAS_EFICIENCIA
    assert NOTAS_EFICIENCIA[chave] == texto


@pytest.mark.parametrize(("chave", "texto"), sorted(NOTAS_CONTRATO.items()))
def test_nota_eficiencia_nao_tem_espaco_ou_quebra_sobrando(chave: str, texto: str) -> None:
    # Erro clássico de concatenação de literais longos: espaço a mais antes da
    # vírgula/ponto ou quebra de linha vazando para o texto servido.
    valor = NOTAS_EFICIENCIA[chave]
    assert valor == texto
    assert valor.strip() == valor
    assert "\n" not in valor
    assert "  " not in valor


# ---------------------------------------------------------------- sigilo


def test_sigilo_em_uma_de_varias_linhas_vira_aviso() -> None:
    rows = [
        {"is_sigilo_agregado": False},
        {"is_sigilo_agregado": True},
        {"is_sigilo_agregado": False},
    ]
    assert aviso_sigilo_agregado(rows) == ["SIGILO_AGREGADO"]


def test_sigilo_em_todas_as_linhas_vira_aviso_uma_unica_vez() -> None:
    rows = [{"is_sigilo_agregado": True}, {"is_sigilo_agregado": True}]
    assert aviso_sigilo_agregado(rows) == ["SIGILO_AGREGADO"]


def test_sem_sigilo_nao_gera_aviso() -> None:
    assert aviso_sigilo_agregado([{"is_sigilo_agregado": False}]) == []


def test_sigilo_nulo_nao_gera_aviso() -> None:
    assert aviso_sigilo_agregado([{"is_sigilo_agregado": None}]) == []


def test_campo_ausente_nao_gera_aviso() -> None:
    assert aviso_sigilo_agregado([{"outra_coluna": 1}]) == []


def test_lista_vazia_nao_gera_aviso() -> None:
    assert aviso_sigilo_agregado([]) == []


def test_campo_configuravel() -> None:
    rows = [{"sigilo_x": True}]
    assert aviso_sigilo_agregado(rows, campo="sigilo_x") == ["SIGILO_AGREGADO"]
    assert aviso_sigilo_agregado(rows) == []


def test_nao_muta_as_linhas_recebidas() -> None:
    rows = [{"is_sigilo_agregado": True, "outra": 1}]
    antes = [dict(row) for row in rows]
    aviso_sigilo_agregado(rows)
    assert rows == antes
