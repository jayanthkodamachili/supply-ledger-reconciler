-- PostgreSQL and SQLite3 compatible Bronze-Silver-Gold Medallion schema
-- for bitemporal supply chain inventory reconciliation.

CREATE TABLE IF NOT EXISTS sku_warehouse_lanes (
    sku_id          TEXT NOT NULL,
    warehouse_id    TEXT NOT NULL,
    unit_cost_usd   REAL NOT NULL CHECK (unit_cost_usd > 0),
    opening_qty     INTEGER NOT NULL CHECK (opening_qty >= 0),
    PRIMARY KEY (sku_id, warehouse_id)
);

CREATE TABLE IF NOT EXISTS bronze_events (
    bronze_seq      INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id        TEXT NOT NULL,
    sku_id          TEXT NOT NULL,
    warehouse_id    TEXT NOT NULL,
    event_type      TEXT NOT NULL CHECK (
                        event_type IN ('pos_sale', 'po_receipt', 'backdated_adjustment')
                    ),
    event_day       INTEGER NOT NULL CHECK (event_day >= 0),
    ingest_day      INTEGER NOT NULL CHECK (ingest_day >= event_day),
    qty_delta       INTEGER NOT NULL,
    corruption_tag  TEXT NOT NULL,
    FOREIGN KEY (sku_id, warehouse_id) REFERENCES sku_warehouse_lanes(sku_id, warehouse_id)
);

CREATE INDEX IF NOT EXISTS idx_bronze_event_id ON bronze_events (event_id);
CREATE INDEX IF NOT EXISTS idx_bronze_lane_day ON bronze_events (sku_id, warehouse_id, ingest_day);
