"""Ingestao: o sensor da sala A1 publica leituras na fila (Redis Streams).

Reenvia 36 leituras simuladas de 31/03/2026 (6h as 8h55), de um dia que o modelo nao
viu no treino, e injeta 1 evento duplicado e 1 invalido.
"""
import csv
import json
import os
import time
import uuid

import redis

DEVICE_ID = "sensor-7876"
FILA = "telemetria"
ARQUIVO = "leituras_sala_a1.csv"


def gerar_lote():
    with open(ARQUIVO) as f:
        lote = [("normal", {
            "event_id": str(uuid.uuid4()),
            "device_id": DEVICE_ID,
            "timestamp": linha["timestamp"][:16],
            "temperatura_c": float(linha["temperatura_c"]),
            "luminosidade_lux": float(linha["luminosidade_lux"]),
            "movimento": int(float(linha["movimento"])),
        }) for linha in csv.DictReader(f)]
    repetido = lote[2][1]  # o gateway reenvia o mesmo pacote
    invalido = {**lote[9][1], "event_id": str(uuid.uuid4()), "temperatura_c": 900}  # pico de falha
    lote.insert(5, ("DUPLICADO", repetido))
    lote.insert(10, ("INVALIDO", invalido))
    return lote


def main():
    fila = redis.Redis.from_url(os.environ.get("REDIS_URL", "redis://localhost:6379"))
    lote = gerar_lote()
    for n, (tipo, evento) in enumerate(lote, 1):
        fila.xadd(FILA, {"dados": json.dumps(evento)})
        print(f"[INGESTAO] {n}/{len(lote)} {tipo}: {json.dumps(evento)}", flush=True)
        time.sleep(0.2)


if __name__ == "__main__":
    main()
