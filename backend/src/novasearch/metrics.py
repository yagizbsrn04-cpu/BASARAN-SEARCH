"""Prometheus metrics. Labels must have a small, fixed set of values."""

from prometheus_client import Counter, Gauge, Histogram

HTTP_REQUESTS = Counter(
    "novasearch_http_requests_total",
    "HTTP requests by route template and status.",
    ["method", "route", "status"],
)
HTTP_DURATION = Histogram(
    "novasearch_http_request_duration_seconds",
    "Time to complete an HTTP request.",
    ["method", "route"],
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.2, 0.3, 0.5, 1.0, 2.5, 5.0),
)
RATE_LIMIT_DECISIONS = Counter(
    "novasearch_rate_limit_decisions_total",
    "Rate limiter outcomes. 'unavailable' means that Redis failed and the request was let through.",
    ["outcome"],
)

CRAWL_RESULTS = Counter(
    "novasearch_crawl_results_total", "Finished crawl leases by result.", ["result"]
)
CRAWL_DURATION = Histogram(
    "novasearch_crawl_duration_seconds",
    "Time to fetch and parse one URL.",
    buckets=(0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0, 20.0, 40.0),
)
CRAWL_BYTES = Counter("novasearch_crawl_bytes_total", "Body bytes received, after decompression.")
CRAWL_ACTIVE = Gauge("novasearch_crawl_active", "Leases that this process is working on.")

INDEX_OPERATIONS = Counter(
    "novasearch_index_operations_total",
    "Documents sent to OpenSearch by outcome. 'rejected' means that one can never be indexed.",
    ["outcome"],
)
INDEX_BACKLOG = Gauge("novasearch_index_backlog", "Changed documents that are not indexed yet.")
MARKET_UPDATES = Counter(
    "novasearch_market_updates_total", "Price updates by source and outcome.", ["source", "outcome"]
)
