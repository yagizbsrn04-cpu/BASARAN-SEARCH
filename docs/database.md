# Database

PostgreSQL 16. The models are in
[`models.py`](../backend/src/novasearch/db/models.py), and a test fails if they and the migrations
disagree.

```mermaid
erDiagram
    hosts ||--o{ urls : has
    urls ||--o| documents : "content of"
    urls ||--o{ links : "source"
    urls ||--o{ links : "target"
    documents |o--o{ documents : "duplicate of"
    urls |o--o{ documents : "canonical for"
    hosts {
        bigint id PK
        text scheme UK
        text hostname UK
        int port UK
        text robots_txt
        int crawl_delay_ms
        timestamptz next_fetch_at
        int failures
        int url_count
        float authority
        bool blocked
    }
    urls {
        bigint id PK
        bigint host_id FK
        text url UK
        text state
        text kind
        int crawl_interval_seconds
        timestamptz next_crawl_at
        timestamptz lease_expires_at
        smallint attempts
        text etag
        text last_modified
    }
    documents {
        bigint url_id PK, FK
        bigint canonical_url_id FK
        bigint duplicate_of FK
        text title
        text content
        bytea content_hash
        bigint[] minhash
        float quality
        float pagerank
        int version
        int deduped_version
        int indexed_version
        timestamptz removed_at
    }
    links {
        bigint source_url_id PK, FK
        bigint target_url_id PK, FK
        text anchor_text
    }
```

## Design notes

- **A host is an origin** (scheme, name and port), because robots.txt applies per origin.
- **`urls` holds every known URL**, fetched or not. `documents` has a row only once there is
  content, so link targets do not need empty documents.
- **Sitemaps are rows in `urls`** with `kind = sitemap`, so they get the same delay, retries and
  conditional requests as pages.
- **News feeds are rows in `urls`** too, with `kind = feed`. They pass country, section and sport on to
  their articles, which have `news_at`. `urgent` puts both before other pages, and `hosts.feed_only`
  marks sites of which we want the articles only.
- **`quotes`** holds prices by symbol, source and time. It has no relation to the other tables.
- **`links` holds followed links only.** A redirect is stored as a link to its target.
- **URLs are at most 2,048 bytes.** Normalized URLs are ASCII, and this length fits in a B-tree
  entry, so uniqueness needs no separate hash column.
- **The database guards the lease rule:** a row is `leased` exactly when it has an expiry.
- **Removed pages keep their row** with `removed_at` set, so the indexer can see the change and
  delete the page from OpenSearch.
- **Three versions per document**: `version` rises with every change, `deduped_version` was last
  examined for duplicates, and `indexed_version` was last confirmed by OpenSearch.
- **Partial indexes** cover only the rows that a worker looks for: queued URLs, live leases and
  documents awaiting indexing.

Tables for search analytics will come with the phases that use them.
Analytics will not store IP addresses.

## Changing the schema

```sh
cd backend
uv run alembic revision --autogenerate --rev-id 0005 -m "what changes"
uv run alembic upgrade head
```

Read the generated file before committing it. Autogenerate does not detect changes to `CHECK`
constraints.
