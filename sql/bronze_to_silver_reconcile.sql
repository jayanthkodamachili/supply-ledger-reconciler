-- Bronze -> Silver bitemporal deduplication and mutated-payload conflict quarantine.
-- An event_id appearing multiple times with identical qty_delta is collapsed
-- idempotently to one Silver row; an event_id whose qty_delta mutates across
-- replays is flagged as 'quarantined_conflict' rather than silently picking one.

WITH event_signatures AS (
    SELECT
        event_id,
        COUNT(*) AS arrival_count,
        COUNT(DISTINCT qty_delta) AS distinct_deltas,
        MIN(bronze_seq) AS first_seq,
        MAX(ingest_day - event_day) AS max_lag_days
    FROM bronze_events
    GROUP BY event_id
),
deduped AS (
    SELECT
        b.event_id,
        b.sku_id,
        b.warehouse_id,
        b.event_type,
        b.event_day,
        b.ingest_day,
        (b.ingest_day - b.event_day) AS arrival_lag_days,
        b.qty_delta,
        b.corruption_tag,
        s.arrival_count,
        s.distinct_deltas,
        CASE
            WHEN s.distinct_deltas > 1 THEN 'quarantined_conflict'
            WHEN :lookback_days >= 0 AND (b.ingest_day - b.event_day) > :lookback_days
            THEN 'escaped_beyond_lookback'
            ELSE 'accepted_silver'
        END AS silver_status
    FROM bronze_events AS b
    INNER JOIN event_signatures AS s
        ON s.event_id = b.event_id
       AND s.first_seq = b.bronze_seq
)
SELECT *
FROM deduped
ORDER BY sku_id, warehouse_id, event_day, event_id;
