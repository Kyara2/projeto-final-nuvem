#!/usr/bin/env bash
# Coleta as evidencias do projeto final, sem editar as saidas.
#   1) bash coletar_evidencias.sh local            sobe tudo com Compose e registra
#   2) bash coletar_evidencias.sh publicado URL    consulta a API na nuvem
set -euo pipefail
cd "$(dirname "$0")"
IMAGEM=$(docker compose config --images | grep nuvem | sort -u)
echo "[info] pasta:  $PWD"
echo "[info] imagem: $IMAGEM"

# Mostra o comando e, embaixo, a saida dele sem nenhum corte
rodar() { echo "\$ $*"; "$@" 2>&1; echo; }
chamadas() {
  rodar curl -v --no-progress-meter -H "X-Aluno: aluno-7876" "$1/health"
  for exemplo in valida invalida; do
    rodar cat "exemplos/$exemplo.json"
    rodar curl -v --no-progress-meter "$1/temperatura" -H "Content-Type: application/json" \
      -H "X-Aluno: aluno-7876" -d "@exemplos/$exemplo.json"
  done
  rodar curl -v --no-progress-meter "$1/resumo"
}

case "${1:-}" in
  local)
    SAIDA=evidencias-local-7876.txt
    echo "[info] apagando conteineres e volume de execucoes anteriores DESTE projeto"
    docker compose down -v
    if curl -s -o /dev/null http://localhost:8080/; then
      echo "[erro] ja existe algo na porta 8080. Pare esse processo e rode de novo."; exit 1
    fi
    echo "[info] rodando: docker compose up -d --build"
    docker compose up -d --build
    echo "[info] esperando o processamento das 38 mensagens"
    for _ in $(seq 60); do
      curl -s http://localhost:8080/resumo | grep -q '"mensagens_recebidas":38' && break; sleep 1
    done
    curl -s http://localhost:8080/resumo | grep -q '"mensagens_recebidas":38' || {
      echo "[erro] o pipeline nao terminou. Logs:"; docker compose logs; exit 1; }
    {
      rodar date
      rodar docker compose ps -a
      rodar docker compose logs --no-log-prefix simulador
      rodar docker compose logs --no-log-prefix consumidor
      echo "# Mensagens isoladas na DLQ"
      rodar docker compose exec -T fila redis-cli XRANGE telemetria-dlq - +
      echo "# Mensagens entregues e ainda sem ACK (esperado: 0)"
      rodar docker compose exec -T fila redis-cli XPENDING telemetria processadores
      chamadas http://localhost:8080
      rodar docker history "$IMAGEM"
      rodar docker exec api-7876 whoami
      rodar docker exec consumidor-7876 whoami
    } | tee "$SAIDA"
    docker compose cp api:/dados/resumo.json publicado/resumo.json
    echo "[info] resumo copiado para publicado/resumo.json (e o que a nuvem vai mostrar)"
    echo "[info] desligando os conteineres"
    docker compose down
    ;;
  publicado)
    SAIDA=evidencias-publicado-7876.txt
    URL="${2:-}"; URL="${URL%/}"
    [[ "$URL" == http* ]] || { echo "[erro] faltou a URL, ex.: https://NOME.onrender.com"; exit 1; }
    echo "[info] acordando a API (no plano gratuito pode levar 1 minuto): $URL/health"
    curl -sS -f --max-time 180 -o /dev/null "$URL/health"
    echo "[info] comparando $URL/resumo com publicado/resumo.json"
    curl -sS -f "$URL/resumo" | python3 -c 'import json,sys; sys.exit(json.load(sys.stdin) != json.load(open("publicado/resumo.json")))' || {
      echo "[erro] o resumo publicado nao e o desta execucao. Confira o git push e o deploy."; exit 1; }
    echo "[ok] sao iguais"
    { rodar date; chamadas "$URL"; } | tee "$SAIDA"
    ;;
  *) echo "Uso: bash coletar_evidencias.sh local | publicado URL"; exit 1;;
esac
echo "[info] pronto: $PWD/$SAIDA"
