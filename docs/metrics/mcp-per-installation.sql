-- GoogleSQL. Replace the table path and set both UTC values to the GA4 property time zone.
WITH snapshots AS (
    SELECT
        user_pseudo_id, event_timestamp, event_bundle_sequence_id, batch_event_index,
        (SELECT IF(COUNT(*) = 1, MAX(value.int_value), NULL)
         FROM UNNEST(event_params) WHERE key = 'mcp_total') AS mcp_count
    FROM `YOUR_PROJECT.analytics_123456789.events_*`
    WHERE _TABLE_SUFFIX BETWEEN
        FORMAT_DATE('%Y%m%d', DATE_SUB(CURRENT_DATE('UTC'), INTERVAL 30 DAY))
        AND FORMAT_DATE('%Y%m%d', DATE_SUB(CURRENT_DATE('UTC'), INTERVAL 1 DAY))
        AND REGEXP_CONTAINS(_TABLE_SUFFIX, r'^[0-9]{8}$')
        AND event_name = 'inventory_snapshot'
        AND event_timestamp IS NOT NULL
        AND NULLIF(TRIM(user_pseudo_id), '') IS NOT NULL
        AND (SELECT IF(COUNT(*) = 1, MAX(value.string_value), NULL)
             FROM UNNEST(event_params) WHERE key = 'surface') = 'desktop'
        AND (SELECT IF(COUNT(*) = 1, MAX(value.string_value), NULL)
             FROM UNNEST(event_params) WHERE key = 'scope') = 'personal'
), latest AS (
    SELECT mcp_count
    FROM snapshots
    WHERE mcp_count >= 0
    QUALIFY ROW_NUMBER() OVER (
        PARTITION BY user_pseudo_id
        ORDER BY event_timestamp DESC, event_bundle_sequence_id DESC, batch_event_index DESC, mcp_count DESC
    ) = 1
), sample AS (
    SELECT mcp_count, PERCENTILE_CONT(CAST(mcp_count AS FLOAT64), 0.5) OVER () AS median_count
    FROM latest
)
SELECT
    COUNT(*) AS sample_n,
    ROUND(AVG(mcp_count), 2) AS mean_mcp,
    MAX(median_count) AS median_mcp,
    ROUND(100 * SAFE_DIVIDE(COUNTIF(mcp_count > 10), COUNT(*)), 2) AS pct_above_10
FROM sample
