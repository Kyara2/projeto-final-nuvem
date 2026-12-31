# Temperatura da sala A1: IoT, IA e nuvem

Quantos graus vai fazer na sala daqui a uma hora? Um sensor envia temperatura, luz e movimento a cada 5 minutos. O sistema processa cada leitura uma única vez, prevê a temperatura de uma hora à frente e avisa se já é hora de ligar o ar. O resumo fica em uma API pública.

O projeto leva para a nuvem o modelo que treinei no módulo de IA (`notebooks/temperatura_sala_1h.ipynb`). Identificação: `aluno-7876`.

```
simulador_iot.py -> fila (Redis Streams) -> consumidor.py -> SQLite -> resumo.json -> app.py (API)
                                              |      |
                                 DLQ (inválidos)    modelo.joblib (previsão de 1 hora)
```

## API

| Método | Rota | Resposta |
|---|---|---|
| GET | `/health` | 200 |
| GET | `/resumo` | 200 com o resumo processado, ou 404 se ele ainda não existe |
| POST | `/temperatura` | 200 com a previsão, ou 400 com a lista de todos os erros da entrada |

`POST /temperatura` recebe 7 leituras seguidas, de 5 em 5 minutos:

```bash
curl http://localhost:8080/temperatura -H "Content-Type: application/json" -d @exemplos/valida.json
```

## Como rodar

```bash
docker compose up -d --build
docker compose logs simulador consumidor
curl http://localhost:8080/resumo
docker compose down -v
```

O simulador publica 38 mensagens: 36 leituras válidas de 31/03, 1 duplicada e 1 inválida (900 °C).

## Testes

```bash
python3 -m venv venv && source venv/bin/activate
pip install -r requirements-dev.txt
pytest -v
```

O GitHub Actions roda os testes em cada pull request e em cada push na `main`. Depois sobe a solução inteira com Compose e confere o resumo. A tag Git `v1.0.0` publica a imagem `ghcr.io/kyara2/projeto-final-nuvem:7876-v1.0.0`.

## Decisões

- **ACK só depois de gravar:** se o consumidor cair no meio, a fila entrega a mensagem de novo.
- **`event_id` como chave primária:** a mensagem repetida não conta duas vezes.
- **DLQ:** o evento inválido fica separado, com o motivo, sem travar os demais.
- **API stateless:** nenhuma rota guarda dados na memória do processo.
- **Publicação:** a nuvem roda só a API, com o resumo da última execução dentro da imagem. A fila e o consumidor rodam no Compose.

## Limites

- Os dados são simulados e cobrem 30 dias de uma sala, sem registro de quando o ar estava ligado.
- O erro médio do resumo vem de poucas previsões de um único dia. A avaliação completa está no notebook: 0,161 °C no teste.
- Para uma hora à frente, uma tabela com a média de cada horário erra um pouco menos (0,154 °C). O modelo ganha em horizontes de até uns 15 minutos.

## Custos e segurança

Tudo usa planos gratuitos: Cloud Shell, GitHub Actions, GHCR e Render. O repositório não tem credenciais, e o `.gitignore` bloqueia `.env` e arquivos de chave.
