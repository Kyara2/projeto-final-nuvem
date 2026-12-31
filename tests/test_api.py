import json

import pytest

from app import app

# Exemplo do relatorio de IA: 31/03, das 7h25 as 7h55
LEITURAS = [
    (f"2026-03-31 07:{minuto}", temp, luz, 0) for minuto, temp, luz in [
        (25, 22.74, 124.9), (30, 22.75, 124.7), (35, 22.68, 146.7), (40, 22.66, 159.4),
        (45, 22.78, 159.9), (50, 22.86, 213.0), (55, 22.94, 248.0)]]


@pytest.fixture
def cliente(tmp_path):
    app.config["RESUMO"] = str(tmp_path / "resumo.json")
    return app.test_client()


@pytest.fixture
def janela():
    campos = ("timestamp", "temperatura_c", "luminosidade_lux", "movimento")
    return {"leituras": [dict(zip(campos, x)) for x in LEITURAS]}


def test_health_identifica_o_aluno(cliente):
    resp = cliente.get("/health")
    assert resp.status_code == 200
    assert resp.get_json()["aluno_id"] == "aluno-7876"


def test_resumo_404_antes_de_processar_e_200_depois(cliente):
    assert cliente.get("/resumo").status_code == 404
    with open(app.config["RESUMO"], "w") as f:
        json.dump({"eventos_validos": 36}, f)
    resp = cliente.get("/resumo")
    assert resp.status_code == 200
    assert resp.get_json()["eventos_validos"] == 36


def test_previsao_igual_a_do_relatorio_de_ia(cliente, janela):
    resp = cliente.post("/temperatura", json=janela)
    assert resp.status_code == 200
    assert resp.get_json() == {"previsao_c": 25.25, "valida_para": "2026-03-31 08:55",
                               "ligar_ar": True, "versao_modelo": "temp1h-gb-1.0"}


def test_leitura_incompleta_lista_todos_os_erros(cliente, janela):
    del janela["leituras"][3]["luminosidade_lux"]
    janela["leituras"][5]["movimento"] = "sim"
    resp = cliente.post("/temperatura", json=janela)
    assert resp.status_code == 400
    assert resp.get_json()["erros"] == ["item 4: falta luminosidade_lux",
                                        "item 6: movimento precisa ser número"]


def test_temperatura_absurda_retorna_400(cliente, janela):
    janela["leituras"][6]["temperatura_c"] = 900
    resp = cliente.post("/temperatura", json=janela)
    assert resp.status_code == 400
    assert resp.get_json()["erros"] == ["item 7: temperatura_c = 900, aceito de -10 a 60"]


def test_leituras_fora_de_ordem_ou_faltando_retornam_400(cliente, janela):
    janela["leituras"].reverse()
    assert cliente.post("/temperatura", json=janela).status_code == 400
    assert cliente.post("/temperatura", json={"leituras": []}).status_code == 400
    assert cliente.post("/temperatura", data="nao e json").status_code == 400


def test_metodo_errado_retorna_405(cliente):
    assert cliente.get("/temperatura").status_code == 405
