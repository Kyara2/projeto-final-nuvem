"""API REST stateless: nenhuma rota guarda dados na memoria do processo."""
import json
import os
from pathlib import Path

from flask import Flask, jsonify, request

from contrato import erros_da_janela
from modelo import VERSAO, prever

ALUNO_ID = "aluno-7876"

app = Flask(__name__)
app.json.ensure_ascii = False
app.config["MAX_CONTENT_LENGTH"] = 16 * 1024
# No Compose, aponta para o volume do consumidor; na nuvem, para o resumo da imagem
app.config["RESUMO"] = os.environ.get("RESUMO", str(Path(__file__).parent / "publicado/resumo.json"))


@app.get("/")
def inicio():
    return jsonify({"aluno_id": ALUNO_ID,
                    "rotas": ["GET /health", "GET /resumo", "POST /temperatura"]}), 200


@app.get("/health")
def health():
    return jsonify({"status": "ok", "aluno_id": ALUNO_ID, "versao_modelo": VERSAO}), 200


@app.get("/resumo")
def resumo():
    arquivo = Path(app.config["RESUMO"])
    if not arquivo.exists():
        return jsonify({"erro": "resumo ainda não processado"}), 404
    return jsonify(json.loads(arquivo.read_text())), 200


@app.post("/temperatura")
def temperatura():
    corpo = request.get_json(silent=True)
    erros = erros_da_janela(corpo)
    if erros:
        return jsonify({"erros": erros, "versao_modelo": VERSAO}), 400
    return jsonify(prever(corpo["leituras"])), 200


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 8080)))
