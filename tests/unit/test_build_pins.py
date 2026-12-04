"""Invariante de build: dependência sem teto volta a quebrar produção (t_7183cea7).

Incidente de 2026-12-04: `opentelemetry-api==1.46.0` tornou
``opentelemetry._logs.get_logger()`` monádico, mas o FastAPI chama com 3
argumentos em ``fastapi/telemetry/_asgi.py``. Sem teto na dependência
transitiva, o build do dia resolveu 1.46.0 e **toda requisição** passou a
responder 500 — a revisão subiu "saudável" no Cloud Run.

Medições que fixam o diagnóstico:

- fastapi 0.165.0 + otel 1.46.0 -> falha
- fastapi 0.165.1 + otel 1.46.0 -> falha
- fastapi 0.165.1 + otel 1.45.3 -> **passa**

Logo o teto pertence ao ``opentelemetry-api``, não ao fastapi: um FastAPI
futuro que exija otel>=1.46 falha na resolução do build (fail-fast) em vez de
quebrar em runtime.

O erro não aparece em import nem em teste de import: só em runtime, na primeira
requisição. Por isso a proteção é estática, no manifesto.

Hermético: lê `pyproject.toml`, não importa nem resolve dependências.
"""

from __future__ import annotations

import pathlib
import tomllib

PYPROJECT = pathlib.Path(__file__).resolve().parents[2] / "pyproject.toml"

#: Dependências cujo piso sem teto já produziu imagem que não atende request.
#: Cada entrada: nome -> versão proibida que o teto precisa excluir.
DEPS_COM_TETO_OBRIGATORIO = {
    "opentelemetry-api": "1.46",
}


def _dependencias() -> list[str]:
    dados = tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))
    return list(dados["project"]["dependencies"])


def _specifier(nome: str) -> str:
    for dep in _dependencias():
        if dep.split("=")[0].split(">")[0].split("<")[0].strip() == nome:
            return dep
    raise AssertionError(f"dependência {nome!r} não declarada em pyproject.toml")


def test_opentelemetry_api_tem_teto_de_versao():
    spec = _specifier("opentelemetry-api")
    assert "<" in spec, (
        f"{spec!r} sem teto superior: o build do dia resolve a versão mais "
        "recente e uma quebra incompatível em runtime derruba toda requisição "
        "(ver tests/unit/test_build_pins.py)"
    )


def test_teto_do_opentelemetry_exclui_a_versao_quebrada():
    """1.46.0 tornou `_logs.get_logger()` monádico; o FastAPI chama com 3 args."""
    spec = _specifier("opentelemetry-api")
    assert "<1.46" in spec.replace(" ", ""), (
        f"{spec!r}: o teto precisa excluir >=1.46, versão em que "
        "opentelemetry._logs.get_logger() deixou de aceitar os 3 argumentos "
        "que o FastAPI usa"
    )


def test_todas_as_deps_com_historico_de_quebra_tem_teto():
    for nome, proibida in DEPS_COM_TETO_OBRIGATORIO.items():
        spec = _specifier(nome)
        assert "<" in spec, (
            f"{nome!r} sem teto superior ({spec!r}): o build do dia resolve a "
            "versão mais recente e uma quebra incompatível em runtime derruba "
            "toda requisição"
        )
        assert f"<{proibida}" in spec.replace(" ", ""), (
            f"{nome!r}: o teto precisa excluir >={proibida} ({spec!r})"
        )
