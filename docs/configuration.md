# Configuration

The backend reads environment variables and refuses to start if one is not valid. Error messages
never contain the rejected value.

| Variable | Default | Meaning |
| --- | --- | --- |
| `NOVA_DATABASE_URL` | required | `postgresql+asyncpg://user:password@host:port/name` |
| `NOVA_REDIS_URL` | required | `redis://host:port/number` |
| `NOVA_OPENSEARCH_URL` | required | `http://host:port`, with `user:password@` if needed |
| `NOVA_OPENSEARCH_INDEX` | `novasearch` | Name of the index alias |
| `NOVA_OPENSEARCH_TIMEOUT_SECONDS` | `10` | Time limit for one request |
| `NOVA_ENVIRONMENT` | `development` | `development`, `test` or `production` |
| `NOVA_ADMIN_KEY_SHA256` | none | Hash of the admin key. Admin routes return 503 without it. |
| `NOVA_LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING` or `ERROR` |
| `NOVA_LOG_FORMAT` | `json` | `json` or `console` |
| `NOVA_RATE_LIMIT_PER_SECOND` | `5` | Sustained requests per second for each client IP |
| `NOVA_RATE_LIMIT_BURST` | `20` | Requests a client may send at once |
| `NOVA_WIKIMEDIA_IMAGES` | `true` | Image search also asks Wikipedia and Wikimedia Commons, which then see the words |
| `NOVA_METRICS_PORT` | none | Port for Prometheus metrics. Keep it private. |
| `NOVA_DATABASE_POOL_SIZE` | `10` | Open connections per process |
| `NOVA_DATABASE_MAX_OVERFLOW` | `5` | Extra connections under load |
| `NOVA_DATABASE_STATEMENT_TIMEOUT_MS` | `5000` | PostgreSQL cancels longer queries |
| `NOVA_REDIS_TIMEOUT_SECONDS` | `0.25` | Wait for Redis before going on without it |
| `NOVA_HEALTH_TIMEOUT_SECONDS` | `1` | Time limit for each readiness check |
| `NOVA_CRAWLER_CONTACT` | none | URL or `mailto:` address for site owners. The crawler needs it. |
| `NOVA_CRAWLER_SCOPE` | `seeded` | `seeded` stays on seeded hosts, `open` follows all links |
| `NOVA_CRAWLER_CONCURRENCY` | `50` | Requests at once per worker, each to a different host |
| `NOVA_CRAWLER_DELAY_SECONDS` | `1` | Minimum time between requests to one host, at least 0.1 |
| `NOVA_CRAWLER_TIMEOUT_SECONDS` | `20` | Time limit for one request, at most 60 |
| `NOVA_CRAWLER_PARSER_PROCESSES` | `2` | Processes that parse pages. Each may use up to 1 GB. |
| `NOVA_CRAWLER_MAX_DEPTH` | `10` | Links from a seed to the deepest page |
| `NOVA_CRAWLER_MAX_URLS_PER_HOST` | `50000` | Known URLs per host |

With `NOVA_ENVIRONMENT=production` the server also requires an admin key hash and a database
password of at least 16 characters.

`novasearch admin-key` creates a key and its hash.

## Behind a reverse proxy

Clients are limited by IP address. Behind a proxy, every request appears to come from the proxy
until you set Uvicorn's `FORWARDED_ALLOW_IPS` to the proxy's address. Do not set it to `*` on a
server that clients can reach directly, because they could then forge their address.
