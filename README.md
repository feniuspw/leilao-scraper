# leilao-scraper

Scraper modular em Python para o LeiloesBR, operando por categoria nativa do site.

## Stack

- Python 3.12
- httpx
- BeautifulSoup
- Postgres
- RabbitMQ
- Grafana + Loki + Promtail

## Bootstrap

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Edite o `.env` antes de rodar qualquer comando e preencha no mínimo:

- `DATABASE_URL`
- `RABBITMQ_URL`
- `POSTGRES_PASSWORD`
- `RABBITMQ_DEFAULT_USER`
- `RABBITMQ_DEFAULT_PASS`
- `GRAFANA_ADMIN_PASSWORD`

Exemplo de valores locais para desenvolvimento:

```dotenv
DATABASE_URL=postgresql://app:change-me-postgres@localhost:55432/leilao_scraper
RABBITMQ_URL=amqp://app:change-me-rabbitmq@localhost:56730/%2F
```

Depois:

```bash
python3 -m app.cli init-db
python3 -m app.cli import-categorias --file categories.json
```

## Operação

Front pages para todas as categorias:

```bash
python3 -m app.cli queue-front-pages --all --max-pages 4
python3 -m app.cli route-worker
python3 -m app.cli update-worker
python3 -m app.cli detail-worker
python3 -m app.cli persist-worker
```

Novos leilões para todas as categorias:

```bash
python3 -m app.cli queue-new-auctions --all
python3 -m app.cli route-worker
python3 -m app.cli update-worker
python3 -m app.cli detail-worker
python3 -m app.cli persist-worker
```

Executar só uma categoria:

```bash
python3 -m app.cli queue-front-pages --slug livros__literatura-brasileira --max-pages 4
python3 -m app.cli queue-new-auctions --slug livros__literatura-brasileira
```

## Catálogo de categorias

```bash
python3 -m app.cli list-categorias
python3 -m app.cli toggle-categoria --slug livros__literatura-brasileira --disable
python3 -m app.cli toggle-categoria --slug livros__literatura-brasileira --enable
```

## Inspeção operacional

```bash
python3 -m app.cli queue-stats
python3 -m app.cli heartbeat-status
python3 -m app.cli health-snapshot
python3 -m app.cli requeue-dlq --queue classify --limit 10
```

## Observabilidade

Subir stack local:

```bash
docker compose up -d leilao-postgres leilao-rabbitmq loki grafana
```

O `docker-compose.yml` lê credenciais do `.env`. Use senhas locais não reutilizadas.

Promtail ficou fora do caminho padrão porque monta `docker.sock` e `/var/lib/docker/containers`. Ative apenas em ambiente local confiável:

```bash
docker compose --profile host-observability up -d promtail
```

Grafana: `http://localhost:3001` com as credenciais definidas por `GRAFANA_ADMIN_USER` e `GRAFANA_ADMIN_PASSWORD`.

## Testes

```bash
python3 -m pytest -m "not smoke"
python3 -m pytest -m e2e
```
