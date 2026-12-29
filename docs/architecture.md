# Architecture

BAŞARAN SEARCH is one Python package that runs as several kinds of process, plus a Next.js frontend.
The processes never call each other. They cooperate through PostgreSQL, so each one can be scaled,
restarted or stopped alone.

| Process | Job | Scales by | Phase |
| --- | --- | --- | --- |
| `api` | Serves HTTP. Holds no state. | Adding replicas | 1 (running) |
| `crawler` | Leases URLs, fetches, extracts, stores | Adding workers | 2 (running) |
| `indexer` | Copies changed documents to OpenSearch | Adding workers | 3 (running) |
| `markets` | Collects exchange rates and metal prices | One is enough | 6 (running) |
| `pagerank` | Recomputes link authority on a schedule | One at a time | 4 |
| `web` | Next.js interface, talks only to `api` | Adding replicas | 6 (running) |

| Store | Holds | If lost |
| --- | --- | --- |
| PostgreSQL | Everything that cannot be recomputed | Restore a backup |
| OpenSearch | Inverted index and vectors | Rebuild from PostgreSQL |
| Redis | Cache and rate-limit buckets | Nothing to do |

## Indexing pipeline

```mermaid
flowchart TD
    seed[Seeds, sitemaps, links] --> norm[Normalize URL, drop duplicates]
    norm --> frontier[(Frontier)]
    frontier --> lease[Lease a URL whose host is ready]
    lease --> robots{robots.txt allows?}
    robots -- no --> excluded[Mark excluded]
    robots -- yes --> guard[Resolve and check IP: SSRF guard]
    guard --> fetch[Conditional GET with size and time limits]
    fetch --> extract[Extract text, metadata, canonical, links]
    extract --> store[(documents, links)]
    extract -- new links --> norm
    store --> dedupe[Indexer: canonical, exact and near duplicates]
    dedupe --> index[Bulk write, later with embeddings]
    index --> os[(OpenSearch)]
```

**Politeness.** One lease allows one request. Leasing moves `hosts.next_fetch_at` to the end of the
lease, and finishing moves it to now plus the crawl delay. Each origin therefore has one request at a
time and one global rate limit, however many workers run.

**Crash safety.** A lease expires. If a worker dies, another picks the URL up again. Processing is
at-least-once. The expiry time is also a fencing token, so a worker that returns after its lease
ended cannot overwrite newer work.

**Keeping two stores in step.** Each change to a document increments `version`. The indexer writes
rows where `indexed_version < version`, sending `version` as the OpenSearch external version. A late
or repeated write therefore cannot replace newer content, and a failed one is retried.

## Query pipeline

This is the plan. Today a query runs BM25 with weighted fields and a phrase bonus, corrects typos and
returns facets. Vectors, fusion, the second stage and the cache are still to come.

```mermaid
flowchart TD
    q[Query] --> understand[Normalize, detect intent, correct typos, expand]
    understand --> cache{In cache?}
    cache -- yes --> out[Response]
    cache -- no --> bm25[BM25: top 200]
    understand --> knn[Vector kNN: top 200]
    bm25 --> fuse[Reciprocal rank fusion]
    knn -. skipped if embeddings are down .-> fuse
    fuse --> rerank[Second stage: weighted signals]
    rerank --> diverse[Limit results per host]
    diverse --> out
    out -. separate request .-> rag[AI answer from the top passages]
```

The second stage computes `score = Σ weight × signal`, with each signal scaled to 0–1: BM25, title
match, URL match, semantic similarity, PageRank, host authority, content quality and freshness.
Weights live in a versioned configuration file, and intent adjusts them (freshness counts for more
on news queries). With `explain=true` the API returns every signal and its contribution.

## AI answers

The answer is a separate streamed request, so it never delays results. The model sees numbered
passages from the retrieved documents only. The server then checks each citation: a number that
matches no supplied passage is removed, and an answer with no valid citation is not shown. Page text
is untrusted input, so it is marked as data in the prompt, and the model gets no tools.

This proves that a citation refers to a real retrieved source. It does not prove that the source
supports the sentence, so Phase 7 measures that separately.

## When something fails

| Failure | Effect |
| --- | --- |
| LLM provider | No AI answer. Results are unchanged. |
| Embedding model | Lexical results only |
| Redis | No cache and no rate limit. Counted in metrics. |
| OpenSearch | Search returns 503. Crawling continues. |
| PostgreSQL | Crawling, indexing and admin stop. Readiness fails. |

The Redis, OpenSearch and PostgreSQL rows are implemented and tested. Search itself does not need
PostgreSQL, but readiness still fails without it, so a load balancer would stop sending searches.
That is a known limit.

## Security boundaries

The crawler is the riskiest part, because strangers choose where it connects and what it parses. It
connects only to public addresses, and checks the address of the socket itself. It parses pages in
processes that are killed when they exceed their limits. In Compose it runs on a network where
PostgreSQL and Prometheus are the only other services. [crawler.md](crawler.md) lists each defense.

The site renders on the server and talks to the API itself, so browsers never reach the API. It sends
a Content-Security-Policy with a new nonce for every page, sends no referrer to the sites it links
to, and loads no favicons, because those requests would tell every listed site about the search.
Recent searches stay in the browser.

The API limits visitors by the address that the site passes on in `X-Forwarded-For`. On a public
server, put a reverse proxy in front that overwrites this header, or visitors can forge it.

## Repository layout

```text
backend/
  src/novasearch/
    api/            HTTP routes, middleware, errors, rate limits
    db/             models, engine, migrations
    config.py  logs.py  metrics.py  resources.py  cli.py
    crawler/        urls, robots, network guard, fetch, extract, sandbox, frontier, worker
    news/           feed catalog, sections and sports
    markets/        price sources, storage and collector
    indexing/       duplicates, schema, language, index, worker
    ranking/        Phase 4
    search/         queries, facets, suggestions, BM25 baseline
    ai/             Phase 7
  tests/unit, tests/integration
  benchmarks/
  demo/             repeatable collection for browser tests
frontend/           Next.js site
infra/              Prometheus and Grafana, later Kubernetes
docs/  scripts/  .github/
```

Directories marked with a phase do not exist yet. The repository holds no placeholder code.
