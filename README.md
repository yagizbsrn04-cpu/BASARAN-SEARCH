# BAŞARAN SEARCH

**Discover Beyond Search.** An independent web search engine with its own crawler, index and
ranking.

![Home page: the search box in the middle, with shortcuts to news, sport, finance and markets](docs/images/home.png)

> **Status: a working search engine, not finished.** You can crawl sites and search them in the
> browser. Ranking uses text relevance only: link authority, quality and freshness are next. AI
> answers do not exist yet. See the [roadmap](docs/roadmap.md).

> In the code, the project keeps its working name `novasearch`: in the Python package, the command, the
> containers and the `NOVA_` settings.

## Works today

- A website in English and Turkish: suggestions, filters, typo correction, light and dark themes. It
  is tested in a browser, for accessibility too, and works without scripts.
- [News, sport and prices](docs/news-and-markets.md): about 230 feeds from over 60 countries, filters by
  country, sport and transfers, a page for stock market and crypto news, and currencies, precious
  metals and crypto coins in Turkish lira with charts
- Image search over the crawled pages, Wikipedia and Wikimedia Commons, with author and license
- A [Windows app](desktop/README.md): a small browser with tabs, private tabs, bookmarks, history and
  downloads that starts at the search engine
- A [search API](docs/api.md) with facets, highlighting and pagination
- A polite [crawler](docs/crawler.md): robots.txt, sitemaps, crawl delays that hold across workers,
  conditional recrawling, and text, metadata and link extraction
- An [index](docs/indexing.md) with stemming for five languages, exact and near-duplicate detection,
  crash-safe updates and rebuilds without downtime
- Protection against hostile sites: SSRF and DNS rebinding, compression bombs, endless link loops,
  and pages built to stall the parser
- FastAPI service with typed configuration, structured logs, request IDs and Prometheus metrics
- PostgreSQL schema for hosts, the URL frontier, documents and the link graph, with reversible
  migrations
- Liveness and readiness probes that separate a required failure (PostgreSQL) from a tolerable one
  (Redis)
- Rate limiting shared through Redis, and an admin endpoint that reports crawl and index size
- Docker Compose stack and Grafana dashboard, started from a clean clone by CI

## Quick start

You need Docker with Compose, `make` and `openssl`.

```sh
make up    # creates .env, prints your admin key once
```

Open <http://localhost:3000>. The index is empty until you crawl a site.

To crawl, set `NOVA_CRAWLER_CONTACT` in `.env`, then queue a site that you may crawl:

```sh
docker compose run --rm crawler novasearch seed https://example.com/
make crawl
```

For news, follow the built-in feeds. The first articles arrive within minutes:

```sh
docker compose run --rm crawler novasearch news-subscribe
```

![Search results with highlighted words and filters](docs/images/results.png)

API documentation: <http://localhost:8000/docs>. `make observability` adds Grafana on
<http://localhost:3001> (user `admin`, password in `.env`).

## How it will work

```mermaid
flowchart LR
    web((Web)) --> crawler[Crawler workers]
    crawler <--> pg[(PostgreSQL<br/>frontier, documents, links)]
    pg --> indexer[Indexer]
    pg --> pagerank[PageRank job]
    pagerank --> pg
    indexer --> os[(OpenSearch<br/>inverted index, vectors)]
    user((User)) --> ui[Next.js] --> api[FastAPI]
    api --> os
    api --> redis[(Redis<br/>cache, rate limits)]
    api -.optional.-> llm[LLM provider]
    classDef done stroke-width:3px
    class pg,api,redis,crawler,indexer,os,ui done
```

Thick borders exist today. Everything else is planned.

## Documentation

- [Architecture](docs/architecture.md): components, search pipeline, failure behavior
- [Decisions](docs/decisions.md): why these technologies, and what was rejected
- [Crawler](docs/crawler.md): behavior, limits and defenses
- [Indexing](docs/indexing.md): text analysis, duplicates and rebuilds
- [API](docs/api.md): endpoints, parameters and errors
- [News and prices](docs/news-and-markets.md): sources, sections and limits
- [Database](docs/database.md): schema and the reasons behind it
- [Configuration](docs/configuration.md): every environment variable
- [Performance](docs/performance.md): targets, and what has been measured
- [Roadmap](docs/roadmap.md): phases with exit criteria
- [Windows app](desktop/README.md): use, safety and limits
- [Contributing](CONTRIBUTING.md) and [security policy](SECURITY.md)

## License

[MIT](LICENSE)
