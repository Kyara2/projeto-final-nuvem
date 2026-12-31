"""Contrato de uma leitura do sensor, usado pela API e pelo consumidor."""
import math
from datetime import datetime, timedelta

FORMATO = "%Y-%m-%d %H:%M"
PASSO = timedelta(minutes=5)
N_LEITURAS = 7  # a variacao de 30 min compara a ultima leitura com a de 6 passos atras
LIMITES = {"temperatura_c": (-10, 60), "luminosidade_lux": (0, 100000), "movimento": (0, 1)}


def ler_horario(texto):
    try:
        return datetime.strptime(texto, FORMATO)
    except (ValueError, TypeError):
        return None


def erros_da_leitura(leitura):
    """Lista todos os problemas de uma leitura. Lista vazia quer dizer que ela e valida."""
    if not isinstance(leitura, dict):
        return ["precisa ser um objeto"]
    erros = []
    if ler_horario(leitura.get("timestamp")) is None:
        erros.append("timestamp ausente ou fora do formato AAAA-MM-DD HH:MM")
    for campo, (minimo, maximo) in LIMITES.items():
        valor = leitura.get(campo)
        if valor is None:
            erros.append(f"falta {campo}")
        elif isinstance(valor, bool) or not isinstance(valor, (int, float)) or not math.isfinite(valor):
            erros.append(f"{campo} precisa ser número")
        elif not minimo <= valor <= maximo or (campo == "movimento" and valor not in (0, 1)):
            erros.append(f"{campo} = {valor}, aceito de {minimo} a {maximo}")
    return erros


def em_sequencia(leituras):
    """As leituras estao em ordem, de 5 em 5 minutos?"""
    horarios = [ler_horario(x["timestamp"]) for x in leituras]
    return all(b - a == PASSO for a, b in zip(horarios, horarios[1:]))


def erros_da_janela(corpo):
    """Confere o corpo do POST /temperatura: 7 leituras validas e seguidas."""
    leituras = corpo.get("leituras") if isinstance(corpo, dict) else None
    if not isinstance(leituras, list) or len(leituras) != N_LEITURAS:
        return [f'envie "leituras" com exatamente {N_LEITURAS} itens']
    erros = [f"item {i}: {erro}" for i, x in enumerate(leituras, 1) for erro in erros_da_leitura(x)]
    if not erros and not em_sequencia(leituras):
        erros.append("as leituras precisam estar em ordem, de 5 em 5 minutos")
    return erros
