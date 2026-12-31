"""Usa o modelo treinado no modulo de IA (notebooks/temperatura_sala_1h.ipynb).

Recebe 7 leituras ja conferidas e preve a temperatura da sala uma hora a frente.
"""
import warnings
from datetime import timedelta
from pathlib import Path
from statistics import mean

import joblib
import numpy as np

from contrato import FORMATO, ler_horario

PACOTE = joblib.load(Path(__file__).parent / "modelo.joblib")
VERSAO, LIMIAR = PACOTE["versao"], PACOTE["limiar"]
HORIZONTE = timedelta(hours=1)
# O treino usou uma tabela com nomes; aqui os atributos vao na mesma ordem, sem os nomes
warnings.filterwarnings("ignore", message="X does not have valid feature names")


def atributos(leituras, alvo):
    """Os mesmos seis atributos do treino, na ordem de PACOTE['features']."""
    temp = [x["temperatura_c"] for x in leituras]
    luz = [x["luminosidade_lux"] for x in leituras]
    movimento = [x["movimento"] for x in leituras]
    return [mean(temp[-3:]), temp[-1] - temp[0], mean(luz[-3:]), mean(movimento[-6:]),
            alvo.hour + alvo.minute / 60, int(alvo.weekday() < 5)]


def prever(leituras):
    alvo = ler_horario(leituras[-1]["timestamp"]) + HORIZONTE
    previsao = float(PACOTE["modelo"].predict(np.array([atributos(leituras, alvo)]))[0])
    return {"previsao_c": round(previsao, 2), "valida_para": alvo.strftime(FORMATO),
            "ligar_ar": previsao >= LIMIAR, "versao_modelo": VERSAO}
