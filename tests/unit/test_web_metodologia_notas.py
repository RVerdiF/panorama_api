"""Notas de eficiência do contrato mvp-5 na metodologia (`/app/metodologia`).

Cobre, sobre o HTML renderizado de verdade (``TestClient`` + repositório fake,
sem rede/BigQuery):

* ``web.conteudo.DEFINICOES`` contém as 4 notas de ``contract.NOTAS_EFICIENCIA``
  com texto **idêntico** (igualdade exata: impede deriva do contrato) e o
  conjunto de chaves é as 2 antigas + as 4 notas + ``sigilo_agregado``
  (V7-B2, ``DEFINICAO_SIGILO`` da API);
* ``GET /app/metodologia`` responde 200, o ``#definicoes`` tem os 7
  ``<div class="definicao">`` (2 antigos + 4 notas + sigilo) e os ``<code>``
  com o texto do contrato;
* a página continua com 0 consultas ao repositório;
* a página não tem ``<script>`` inline e o ``app.js`` continua o único script,
  com ``defer``.
"""

from __future__ import annotations

import re

import pytest
from fastapi.testclient import TestClient
from markupsafe import escape

from panorama_api.config import Settings
from panorama_api.contract import NOTAS_EFICIENCIA
from panorama_api.main import create_app
from panorama_api.web import PREFIXO_WEB
from panorama_api.web.conteudo import DEFINICOES
from tests.unit.conftest import FakeRepository

METODOLOGIA = f"{PREFIXO_WEB}/metodologia"

#: Os 2 campos que já existiam antes das 4 notas de eficiência.
CHAVES_ANTIGAS = ("retencao_liquida_proxy_pct", "competidores")
#: Definição do sigilo agregado (card V7-B2 `t_5934fff8`): a sétima chave da
#: metodologia, reexportada de `services.markets.DEFINICAO_SIGILO`.
CHAVE_SIGILO = "sigilo_agregado"


def _settings() -> Settings:
    return Settings(
        bq_project="panorama-escola-staging",
        bq_dataset="panorama_serving",
        bq_location="us-central1",
        max_bytes_billed=256 * 1024 * 1024,
        validate_schema_on_startup=False,
        contract_version="mvp-5",
        data_version="dev",
        app_anos_disponiveis="2021,2022,2023,2024,2025",
    )


def _secao_definicoes(html: str) -> str:
    achado = re.search(
        r'<section[^>]*id="definicoes"[^>]*>.*?</section>', html, re.S
    )
    assert achado is not None, "seção #definicoes ausente no HTML"
    return achado.group(0)


def test_definicoes_tem_as_quatro_notas_com_texto_identico_ao_contrato() -> None:
    for chave, texto in NOTAS_EFICIENCIA.items():
        assert chave in DEFINICOES
        assert DEFINICOES[chave] == texto


def test_definicoes_tem_exatamente_as_chaves_antigas_as_notas_e_o_sigilo() -> None:
    assert set(DEFINICOES) == (
        set(CHAVES_ANTIGAS) | set(NOTAS_EFICIENCIA) | {CHAVE_SIGILO}
    )
    assert len(DEFINICOES) == 7


def test_metodologia_renderiza_os_sete_blocos_e_as_quatro_notas() -> None:
    repo = FakeRepository()
    app = create_app(settings=_settings(), repository=repo)
    with TestClient(app) as cliente:
        resposta = cliente.get(METODOLOGIA)

    assert resposta.status_code == 200
    assert resposta.headers["content-type"].startswith("text/html")
    secao = _secao_definicoes(resposta.text)

    assert secao.count('<div class="definicao">') == 7
    for chave in CHAVES_ANTIGAS:
        assert f"<code>{chave}</code>" in secao, chave
    assert f"<code>{CHAVE_SIGILO}</code>" in secao
    for chave, texto in NOTAS_EFICIENCIA.items():
        assert f"<code>{chave}</code>" in secao, chave
        assert f"<strong><code>{chave}</code></strong> {escape(texto)}" in secao, chave
    # A página estática não consulta o repositório.
    assert repo.calls == []


def test_metodologia_continua_sem_script_inline_e_com_app_js_unico() -> None:
    repo = FakeRepository()
    app = create_app(settings=_settings(), repository=repo)
    with TestClient(app) as cliente:
        html = cliente.get(METODOLOGIA).text

    tags = re.findall(r"<script\b[^>]*>", html)
    assert tags, "app.js ausente"
    for tag in tags:
        assert "src=" in tag, f"script inline: {tag}"
        assert "defer" in tag, f"script sem defer: {tag}"
    assert sum("app.js" in tag for tag in tags) == 1
