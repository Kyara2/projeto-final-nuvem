import json
import sqlite3

import pytest

import consumidor
from simulador_iot import gerar_lote


class FilaFalsa:
    """Guarda o que o consumidor confirmou e o que mandou para a DLQ."""

    def __init__(self):
        self.confirmadas, self.dlq = [], []

    def xack(self, _fila, _grupo, msg_id):
        self.confirmadas.append(msg_id)

    def xadd(self, nome, campos):
        assert nome == consumidor.DLQ
        self.dlq.append(campos)


@pytest.fixture
def fila():
    return FilaFalsa()


@pytest.fixture
def db():
    conexao = sqlite3.connect(":memory:")
    conexao.executescript(consumidor.TABELAS)
    return conexao


@pytest.fixture
def evento():
    return json.dumps(gerar_lote()[0][1])


def test_lote_completo_conta_cada_evento_uma_vez(fila, db):
    lote = gerar_lote()
    for n, (_, e) in enumerate(lote):
        consumidor.processar(fila, db, f"{n}-0", json.dumps(e))
    resumo = consumidor.montar_resumo(db)
    assert resumo["mensagens_recebidas"] == 38
    assert resumo["eventos_validos"] == 36
    assert resumo["duplicados_ignorados"] == 1
    assert resumo["invalidos_na_dlq"] == 1
    assert len(fila.confirmadas) == 38
    assert resumo["ia"]["previsoes"] == 30  # as 6 primeiras leituras nao completam a janela
    assert resumo["ia"]["erro_medio_c"] < 0.5


def test_reentrega_da_mesma_mensagem_nao_altera_o_resumo(fila, db, evento):
    consumidor.processar(fila, db, "1-0", evento)
    consumidor.processar(fila, db, "1-0", evento, tentativa=2)
    resumo = consumidor.montar_resumo(db)
    assert (resumo["eventos_validos"], resumo["duplicados_ignorados"]) == (1, 0)


def test_falha_no_banco_nao_confirma_a_mensagem(fila, db, evento):
    db.execute("ALTER TABLE eventos RENAME TO fora_do_ar")
    assert consumidor.processar(fila, db, "1-0", evento) is False
    assert fila.confirmadas == []
    db.execute("ALTER TABLE fora_do_ar RENAME TO eventos")
    assert consumidor.processar(fila, db, "1-0", evento, tentativa=2) is True
    assert fila.confirmadas == ["1-0"]


@pytest.mark.parametrize("conteudo, tentativa", [("{quebrado", 1), ('{"a": 1}', 1), ("{}", 4)])
def test_invalido_ou_esgotado_vai_para_a_dlq(fila, db, conteudo, tentativa):
    consumidor.processar(fila, db, "1-0", conteudo, tentativa)
    assert len(fila.dlq) == 1
    assert fila.confirmadas == ["1-0"]
    assert consumidor.montar_resumo(db)["eventos_validos"] == 0
