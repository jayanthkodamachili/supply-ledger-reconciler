-- Gold reconciliation audit comparing:
--   1. True Ground-Truth Gold (all unique clean events, unbounded bitemporal)
--   2. Naive Watermark Gold (drops any event with event_day < ingest_day, and
--      applies cross-batch duplicate replays because dedup is micro-batch local)
--   3. Bounded Bitemporal Gold (respects :lookback_days restatement window)

WITH event_sig AS (
    SELECT
        event_id,
        COUNT(DISTINCT qty_delta) AS distinct_deltas,
        MIN(bronze_seq) AS first_seq
    FROM bronze_events
    GROUP BY event_id
),
clean_truth AS (
    SELECT
        b.sku_id,
        b.warehouse_id,
        SUM(b.qty_delta) AS true_delta_qty
    FROM bronze_events AS b
    INNER JOIN event_sig AS s
        ON s.event_id = b.event_id
       AND s.first_seq = b.bronze_seq
    WHERE s.distinct_deltas = 1
    GROUP BY b.sku_id, b.warehouse_id
),
bounded_silver AS (
    SELECT
        b.sku_id,
        b.warehouse_id,
        SUM(b.qty_delta) AS bounded_delta_qty
    FROM bronze_events AS b
    INNER JOIN event_sig AS s
        ON s.event_id = b.event_id
       AND s.first_seq = b.bronze_seq
    WHERE s.distinct_deltas = 1
      AND (:lookback_days < 0 OR (b.ingest_day - b.event_day) <= :lookback_days)
    GROUP BY b.sku_id, b.warehouse_id
),
naive_watermark AS (
    -- High-water-mark pipeline drops late/backdated events (event_day < ingest_day)
    -- and deduplicates only within (ingest_day, event_id), so cross-day retries double-apply.
    SELECT
        sku_id,
        warehouse_id,
        SUM(qty_delta) AS watermark_delta_qty
    FROM (
        SELECT
            event_id,
            ingest_day,
            sku_id,
            warehouse_id,
            qty_delta,
            ROW_NUMBER() OVER (
                PARTITION BY ingest_day, event_id
                ORDER BY bronze_seq ASC
            ) AS batch_rn
        FROM bronze_events
        WHERE event_day = ingest_day
    )
    WHERE batch_rn = 1
    GROUP BY sku_id, warehouse_id
)
SELECT
    l.sku_id,
    l.warehouse_id,
    l.unit_cost_usd,
    l.opening_qty,
    (l.opening_qty + COALESCE(t.true_delta_qty, 0)) AS true_on_hand_qty,
    (l.opening_qty + COALESCE(b.bounded_delta_qty, 0)) AS bounded_on_hand_qty,
    (l.opening_qty + COALESCE(w.watermark_delta_qty, 0)) AS watermark_on_hand_qty,
    (
        (l.opening_qty + COALESCE(w.watermark_delta_qty, 0))
        - (l.opening_qty + COALESCE(t.true_delta_qty, 0))
    ) AS watermark_qty_error,
    (
        (l.opening_qty + COALESCE(b.bounded_delta_qty, 0))
        - (l.opening_qty + COALESCE(t.true_delta_qty, 0))
    ) AS bounded_qty_error,
    ROUND(
        (
            (l.opening_qty + COALESCE(w.watermark_delta_qty, 0))
            - (l.opening_qty + COALESCE(t.true_delta_qty, 0))
        ) * l.unit_cost_usd,
        2
    ) AS watermark_val_error_usd,
    ROUND(
        (
            (l.opening_qty + COALESCE(b.bounded_delta_qty, 0))
            - (l.opening_qty + COALESCE(t.true_delta_qty, 0))
        ) * l.unit_cost_usd,
        2
    ) AS bounded_val_error_usd
FROM sku_warehouse_lanes AS l
LEFT JOIN clean_truth AS t
    ON t.sku_id = l.sku_id AND t.warehouse_id = l.warehouse_id
LEFT JOIN bounded_silver AS b
    ON b.sku_id = l.sku_id AND b.warehouse_id = l.warehouse_id
LEFT JOIN naive_watermark AS w
    ON w.sku_id = l.sku_id AND w.warehouse_id = l.warehouse_id
ORDER BY ABS(watermark_val_error_usd) DESC, l.sku_id ASC, l.warehouse_id ASC;
