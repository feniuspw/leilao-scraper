-- =============================================
-- Taxonomia nativa do leiloesbr
-- =============================================
CREATE TABLE IF NOT EXISTS categorias (
    id           SERIAL PRIMARY KEY,
    source       TEXT NOT NULL,
    segmento     TEXT NOT NULL,
    nome         TEXT NOT NULL,
    slug         TEXT NOT NULL,
    tp_hex       TEXT NOT NULL,
    enabled      BOOLEAN NOT NULL DEFAULT TRUE,
    priority     INT NOT NULL DEFAULT 100,
    last_seen_at TIMESTAMPTZ,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (source, tp_hex),
    UNIQUE (source, slug)
);

CREATE INDEX IF NOT EXISTS idx_categorias_next
    ON categorias (enabled, last_seen_at NULLS FIRST, priority);
CREATE INDEX IF NOT EXISTS idx_categorias_segmento
    ON categorias (segmento);

-- =============================================
-- Itens de leilão
-- =============================================
CREATE TABLE IF NOT EXISTS auction_items (
    id                            BIGSERIAL PRIMARY KEY,
    source                        TEXT NOT NULL,
    auction_id                    TEXT NOT NULL,
    item_id                       TEXT NOT NULL,
    url                           TEXT NOT NULL,
    title                         TEXT NOT NULL,
    description                   TEXT,
    price                         NUMERIC(14, 2) NOT NULL,
    bid_count                     INTEGER,
    auction_date                  DATE NOT NULL,
    auction_time                  TEXT NOT NULL,
    state                         TEXT NOT NULL,
    auctioneer_name               TEXT NOT NULL,
    -- taxonomia nativa do site (scraper)
    categoria_id                  INT REFERENCES categorias(id) ON DELETE SET NULL,
    -- imagens
    thumb_url                     TEXT,
    gallery_urls                  TEXT[],
    -- diff barato p/ idempotência
    content_hash                  TEXT,
    -- classificação LLM (fora de escopo desta refatoração, mantido como está)
    category                      TEXT,
    subcategory                   TEXT,
    attributes_json               JSONB,
    classification_error_code     TEXT,
    classification_error_message  TEXT,
    classification_error_context  JSONB,
    classification_attempted_at   TIMESTAMPTZ,
    classification_attempts       INTEGER NOT NULL DEFAULT 0,
    classification_status         TEXT NOT NULL DEFAULT 'pending'
        CHECK (classification_status IN ('pending', 'classified', 'error')),
    -- timestamps
    created_at                    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at                    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    last_seen_at                  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (source, auction_id, item_id)
);

CREATE INDEX IF NOT EXISTS idx_auction_items_source          ON auction_items (source);
CREATE INDEX IF NOT EXISTS idx_auction_items_auction_date    ON auction_items (auction_date);
CREATE INDEX IF NOT EXISTS idx_auction_items_last_seen_at    ON auction_items (last_seen_at DESC);
CREATE INDEX IF NOT EXISTS idx_auction_items_classification_status
    ON auction_items (classification_status);
CREATE INDEX IF NOT EXISTS idx_auction_items_categoria_id    ON auction_items (categoria_id);
CREATE INDEX IF NOT EXISTS idx_auction_items_content_hash    ON auction_items (content_hash);

-- =============================================
-- Histórico de preços
-- =============================================
CREATE TABLE IF NOT EXISTS auction_item_price_history (
    id              BIGSERIAL PRIMARY KEY,
    auction_item_id BIGINT NOT NULL REFERENCES auction_items (id) ON DELETE CASCADE,
    price           NUMERIC(14, 2) NOT NULL,
    bid_count       INTEGER,
    observed_at     TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_price_history_item_time
    ON auction_item_price_history (auction_item_id, observed_at DESC);

-- =============================================
-- Heartbeats de serviços
-- =============================================
CREATE TABLE IF NOT EXISTS service_heartbeats (
    service_name       TEXT PRIMARY KEY,
    component_type     TEXT NOT NULL,
    status             TEXT NOT NULL CHECK (status IN ('ok', 'warning', 'error')),
    last_success_at    TIMESTAMPTZ,
    last_error_at      TIMESTAMPTZ,
    last_error_code    TEXT,
    last_error_message TEXT,
    updated_at         TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    metadata_json      JSONB
);

CREATE INDEX IF NOT EXISTS idx_service_heartbeats_status
    ON service_heartbeats (status, updated_at DESC);
