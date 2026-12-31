"""Processamento em Streaming: le a fila, valida, grava e so entao confirma (ACK).

- Se algo falhar antes do ACK, a fila entrega a mensagem de novo.
- Como a mensagem pode chegar mais de uma vez, o event_id e chave primaria:
  o mesmo evento nunca conta duas vezes (consumidor idempotente).
- Evento invalido, ou que falhou MAX_TENTATIVAS vezes, vai para a DLQ.
- Com 7 leituras seguidas, o modelo de IA preve a temperatura uma hora a frente.
"""
import json
import os
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path

import redis

from contrato import N_LEITURAS, em_sequencia, erros_da_leitura
from modelo import VERSAO, prever

FILA, DLQ, GRUPO, NOME = "telemetria", "telemetria-dlq", "processadores", "consumidor-7876"
MAX_TENTATIVAS = 3
ESPERA_REENTREGA_MS = 2000

TABELAS = """
CREATE TABLE IF NOT EXISTS eventos (
    event_id TEXT PRIMARY KEY, msg_id TEXT, device_id TEXT, timestamp TEXT,
    temperatura_c REAL, luminosidade_lux REAL, movimento INTEGER);
CREATE TABLE IF NOT EXISTS previsoes (
    event_id TEXT PRIMARY KEY, device_id TEXT, valida_para TEXT, previsao_c REAL, ligar_ar INTEGER);
CREATE TABLE IF NOT EXISTS descartes (msg_id TEXT PRIMARY KEY, tipo TEXT, motivo TEXT);
"""


def log(texto):
    print(f"[PROCESSAMENTO] {texto}", flush=True)


def total(db):
    return db.execute("SELECT COUNT(*) FROM eventos").fetchone()[0]


def motivo_invalido(evento):
    """Um evento e uma leitura com identificacao. Devolve None se ele for valido."""
    erros = erros_da_leitura(evento)
    if isinstance(evento, dict):
        erros += [f"falta {campo}" for campo in ("event_id", "device_id")
                  if not isinstance(evento.get(campo), str) or not evento[campo]]
    return "; ".join(erros) or None


def isolar_na_dlq(fila, db, msg_id, conteudo, motivo):
    fila.xadd(DLQ, {"msg_id": msg_id, "motivo": motivo, "dados": conteudo})
    with db:
        db.execute("INSERT OR IGNORE INTO descartes VALUES (?, 'invalido', ?)", (msg_id, motivo))
    return f"INVALIDO  -> isolado na DLQ ({motivo})"


def prever_se_der(db, e):
    """Preve com as 7 ultimas leituras do sensor, se elas forem seguidas."""
    linhas = db.execute(
        "SELECT timestamp, temperatura_c, luminosidade_lux, movimento FROM eventos"
        " WHERE device_id = ? AND timestamp <= ? ORDER BY timestamp DESC LIMIT ?",
        (e["device_id"], e["timestamp"], N_LEITURAS)).fetchall()
    campos = ("timestamp", "temperatura_c", "luminosidade_lux", "movimento")
    leituras = [dict(zip(campos, linha)) for linha in reversed(linhas)]
    if len(leituras) < N_LEITURAS or not em_sequencia(leituras):
        return "sem previsao (faltam leituras seguidas)"
    p = prever(leituras)
    db.execute("INSERT INTO previsoes VALUES (?, ?, ?, ?, ?)",
               (e["event_id"], e["device_id"], p["valida_para"], p["previsao_c"], p["ligar_ar"]))
    return f"IA: {p['previsao_c']} C as {p['valida_para'][-5:]}{', LIGAR O AR' if p['ligar_ar'] else ''}"


def gravar(db, msg_id, e):
    """Grava o evento uma unica vez e faz a previsao. Devolve o texto do log."""
    with db:  # transacao: ou grava tudo, ou nada
        novo = db.execute(
            "INSERT OR IGNORE INTO eventos VALUES (?, ?, ?, ?, ?, ?, ?)",
            (e["event_id"], msg_id, e["device_id"], e["timestamp"], e["temperatura_c"],
             e["luminosidade_lux"], e["movimento"])).rowcount
        if novo:
            return f"OK        -> gravado, event_id {e['event_id']}, {prever_se_der(db, e)}"
        original = db.execute("SELECT msg_id FROM eventos WHERE event_id = ?",
                              (e["event_id"],)).fetchone()[0]
        if original == msg_id:
            return f"REENTREGA -> ja estava gravado, event_id {e['event_id']}"
        db.execute("INSERT OR IGNORE INTO descartes VALUES (?, 'duplicado', ?)",
                   (msg_id, e["event_id"]))
        return f"DUPLICADO -> ignorado, event_id {e['event_id']} ja processado"


def processar(fila, db, msg_id, conteudo, tentativa=1):
    """Processa uma mensagem e so confirma (ACK) no fim. Devolve True se confirmou."""
    try:
        if tentativa > MAX_TENTATIVAS:
            resultado = isolar_na_dlq(fila, db, msg_id, conteudo, f"falhou {MAX_TENTATIVAS} vezes")
        else:
            try:
                evento = json.loads(conteudo)
                motivo = motivo_invalido(evento)
            except json.JSONDecodeError:
                evento, motivo = None, "JSON malformado"
            if motivo:
                resultado = isolar_na_dlq(fila, db, msg_id, conteudo, motivo)
            else:
                resultado = gravar(db, msg_id, evento)
    except sqlite3.Error as erro:
        log(f"{msg_id} FALHA na tentativa {tentativa}, sem ACK: {erro}")
        return False
    fila.xack(FILA, GRUPO, msg_id)
    log(f"{msg_id} {resultado} | ACK | total valido: {total(db)}")
    return True


def proximas(fila):
    """Primeiro as mensagens sem ACK (reentrega), depois as novas."""
    for p in fila.xpending_range(FILA, GRUPO, min="-", max="+", count=10):
        if p["time_since_delivered"] >= ESPERA_REENTREGA_MS:
            for msg_id, campos in fila.xclaim(FILA, GRUPO, NOME, ESPERA_REENTREGA_MS,
                                              [p["message_id"]]):
                yield msg_id, campos["dados"], p["times_delivered"] + 1
    for _, mensagens in fila.xreadgroup(GRUPO, NOME, {FILA: ">"}, count=10, block=1000) or []:
        for msg_id, campos in mensagens:
            yield msg_id, campos["dados"], 1


def montar_resumo(db):
    media, minima, maxima, inicio, fim = db.execute(
        "SELECT ROUND(AVG(temperatura_c), 2), MIN(temperatura_c), MAX(temperatura_c),"
        " MIN(timestamp), MAX(timestamp) FROM eventos").fetchone()
    previsoes, avisos = db.execute(
        "SELECT COUNT(*), COALESCE(SUM(ligar_ar), 0) FROM previsoes").fetchone()
    # Uma hora depois, o sensor mostra a temperatura certa: da para medir o erro do modelo
    conferidas, erro = db.execute(
        "SELECT COUNT(*), ROUND(AVG(ABS(p.previsao_c - e.temperatura_c)), 3) FROM previsoes p"
        " JOIN eventos e ON e.device_id = p.device_id AND e.timestamp = p.valida_para").fetchone()
    descartes = dict(db.execute("SELECT tipo, COUNT(*) FROM descartes GROUP BY tipo"))
    duplicados, invalidos = descartes.get("duplicado", 0), descartes.get("invalido", 0)
    return {
        "aluno_id": "aluno-7876",
        "devices": [d for (d,) in db.execute("SELECT DISTINCT device_id FROM eventos")],
        "processado_em": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "mensagens_recebidas": total(db) + duplicados + invalidos,
        "eventos_validos": total(db),
        "duplicados_ignorados": duplicados,
        "invalidos_na_dlq": invalidos,
        "periodo": {"inicio": inicio, "fim": fim},
        "temperatura_c": {"media": media, "minima": minima, "maxima": maxima},
        "ia": {"versao_modelo": VERSAO, "previsoes": previsoes, "avisos_ligar_ar": avisos,
               "previsoes_conferidas": conferidas, "erro_medio_c": erro},
    }


def publicar_resumo(db, destino):
    """Troca o arquivo de uma vez, para a API nunca ler um resumo pela metade."""
    temporario = destino.with_suffix(".tmp")
    temporario.write_text(json.dumps(montar_resumo(db), indent=2) + "\n")
    temporario.replace(destino)


def main():
    pasta = Path(os.environ.get("DADOS", "dados"))
    pasta.mkdir(exist_ok=True)
    db = sqlite3.connect(pasta / "eventos.db")
    db.executescript(TABELAS)
    fila = redis.Redis.from_url(os.environ.get("REDIS_URL", "redis://localhost:6379"),
                                decode_responses=True)
    try:
        fila.xgroup_create(FILA, GRUPO, id="0", mkstream=True)
    except redis.ResponseError as erro:
        if "BUSYGROUP" not in str(erro):  # o grupo ja existe: segue normalmente
            raise
    log(f"{NOME} aguardando mensagens em '{FILA}'")
    while True:
        try:
            confirmadas = [processar(fila, db, *m) for m in proximas(fila)]
            if any(confirmadas):
                publicar_resumo(db, pasta / "resumo.json")
        except redis.ConnectionError as erro:
            log(f"fila indisponivel, tentando de novo: {erro}")
            time.sleep(2)


if __name__ == "__main__":
    main()
