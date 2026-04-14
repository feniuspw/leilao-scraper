# Backlog

## Classificação de lotes precisa preservar plataforma

Problema atual:
- itens classificados como `category = "lot"` e subcategorias como `games_lot`, `console_lot` ou `mixed_lot` nem sempre preservam corretamente a informação de plataforma em `attributes_json.platform`
- na prática, isso dificulta distinguir lotes de `playstation_2`, `playstation_3`, `nintendo_wii` etc.

Impacto:
- consultas futuras por plataforma ficam piores
- perguntas estatísticas e filtros por console/plataforma perdem precisão
- o dado fica bom para dizer "é lote", mas incompleto para dizer "lote de qual plataforma"

Objetivo:
- melhorar a classificação para que lotes de jogos, lotes de consoles e lotes mistos preservem a melhor plataforma possível em `attributes_json.platform`

Regra desejada:
- se o lote for claramente de uma única plataforma, gravar essa plataforma
- se o lote servir explicitamente para várias plataformas compatíveis, usar `multi_platform`
- se o lote misturar plataformas diferentes sem predominância clara, usar `mixed`
- se a informação realmente não existir, usar `unknown`

Casos importantes:
- `Lote com 12 jogos de Playstation 2` -> `lot / games_lot / platform = playstation_2`
- `Lote com jogos de PS2 e PS3` -> `lot / games_lot / platform = mixed`
- `Lote com acessórios para Xbox 360` -> `lot / accessories_lot / platform = xbox_360`
- `Lote variado de videogames` sem detalhe -> `lot / mixed_lot / platform = unknown`

Possíveis ações futuras:
- reforçar prompt e exemplos para lotes
- adicionar mais exemplos curtos específicos de `games_lot`, `console_lot`, `accessories_lot` e `mixed_lot`
- revisar pós-validação para lotes, sem quebrar a taxonomia atual

## Observabilidade completa do pipeline e custo de classificação

Problema atual:
- hoje existe logging e healthcheck básicos, mas ainda falta uma visão operacional consolidada do pipeline
- não está fácil medir, de forma confiável e contínua:
  - quantos itens entram em cada fila
  - quantos itens são atualizados vs inseridos
  - quantos itens são classificados com sucesso
  - quantos itens caem em erro ou DLQ
  - quantos itens foram processados por backend (`gemini` vs `claude`)
  - qual é o custo aproximado de tokens/uso por lote de classificação

Impacto:
- difícil mensurar custo real da classificação
- difícil comparar `batch_size = 1` vs `batch_size = 10`
- difícil saber throughput por hora/dia
- difícil detectar gargalo em `route`, `update`, `detail`, `persist` e `classify`
- difícil responder rapidamente "quanto estamos gastando por item classificado?"

Objetivo:
- criar observabilidade operacional completa para scraping, filas, persistência e classificação
- permitir leitura rápida de:
  - volume por fila
  - throughput por worker
  - taxa de sucesso/erro
  - uso de backend de classificação
  - custo aproximado por item, lote e janela de tempo

Estudo/proposta de implementação:

1. Métricas persistidas por execução
- criar uma tabela de métricas agregadas por execução/job, por exemplo `pipeline_runs` ou `worker_runs`
- salvar por execução:
  - `component_name`
  - `started_at`
  - `finished_at`
  - `duration_ms`
  - `items_received`
  - `items_processed`
  - `items_inserted`
  - `items_updated`
  - `items_classified`
  - `items_errored`
  - `items_sent_to_dlq`
  - `classifier_backend`
  - `batch_size`
- isso permite histórico operacional sem depender só de log textual

2. Métricas por item de classificação
- adicionar rastreabilidade por item classificado:
  - `classification_backend_used`
  - `classification_batch_size`
  - `classification_duration_ms`
  - `classification_prompt_chars`
  - opcionalmente `classification_prompt_estimated_tokens`
- isso ajudaria a medir custo real por item e por backend

3. Snapshot operacional por fila
- expor em CLI e/ou endpoint um snapshot consolidado com:
  - `discovered`
  - `route`
  - `update`
  - `insert`
  - `persist`
  - `classify`
  - todas as DLQs
- idealmente incluir também:
  - total classificado hoje
  - total erro hoje
  - total enviado para classificação hoje

4. Métricas de classificação por backend
- registrar contadores agregados:
  - `gemini_success_count`
  - `gemini_error_count`
  - `claude_success_count`
  - `claude_error_count`
  - `fallback_activations`
  - `rate_limit_events`
- isso permitiria entender se o `Gemini` está compensando ou se o fallback está sendo usado demais

5. Estimativa de custo/tokens
- como CLI local nem sempre expõe custo/token de forma direta, criar uma estimativa operacional com base em:
  - tamanho do prompt em caracteres
  - tamanho da resposta em caracteres
  - número de itens por batch
  - backend usado
- mesmo que não seja custo monetário exato, já ajuda a comparar eficiência relativa entre estratégias

6. Logs estruturados com eventos contáveis
- padronizar eventos para fácil parsing:
  - `classification_batch_start`
  - `classification_batch_finish`
  - `classification_batch_error`
  - `classification_item_success`
  - `classification_item_error`
  - `queue_snapshot`
- isso facilita mandar logs depois para Loki, Elastic, Datadog ou outra stack

7. Dashboard futuro
- opção simples:
  - endpoint JSON consolidado
  - script/CLI de snapshot
- opção completa:
  - Prometheus + Grafana
- painéis desejados:
  - tamanho das filas ao longo do tempo
  - itens classificados por hora
  - sucesso vs erro por hora
  - `Gemini` vs `Claude`
  - custo estimado por 100 itens

Indicação pragmática de implementação:
- fase 1:
  - salvar métricas agregadas no Postgres
  - criar CLI `metrics-snapshot`
  - enriquecer logs do `classify-worker`
- fase 2:
  - criar endpoint HTTP para snapshot operacional
  - criar contadores por backend
- fase 3:
  - Prometheus/Grafana ou outra stack de observabilidade

Resultado esperado:
- saber exatamente quantos itens estão sendo processados
- saber quantos estão sendo classificados por backend
- saber quantos caem em erro e DLQ
- estimar custo/uso por lote para mensurar gasto de tokens e decidir melhor estratégia de classificação
