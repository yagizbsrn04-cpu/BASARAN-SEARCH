# Decisions

Each entry gives the choice, the reason, the cost, and what would change our mind.

## 1. One codebase, several processes

One Python package runs as API, crawler, indexer or batch job. Crawling and serving need separate
scaling and separate failures, and processes provide that. Separate services would add network
contracts and version skew without giving more.

*Cost:* discipline about module boundaries. *Revisit if* separate teams own separate parts.

## 2. OpenSearch holds the inverted index

OpenSearch (Lucene) supplies the inverted index, term statistics, BM25 and vector search. We own
the analyzers, field design, first-stage queries, fusion, link analysis and the whole second-stage
ranker.

A hand-written index in Python would be slower and less reliable than Lucene, and would take effort
away from crawling and ranking, where the quality comes from. PostgreSQL full-text search was the
serious alternative, since it needs no extra service, but its ranking functions do not use document
frequency, so it has no BM25 without an extension.

*Cost:* a JVM service that needs at least 1–2 GB of memory. *Revisit if* hosting cost blocks a
public demo.

## 3. The crawl queue is a PostgreSQL table, not Kafka

A crawl frontier is a priority queue with per-host delays, deduplication and rescheduling. Kafka is
an ordered log and offers none of these. `SELECT … FOR UPDATE SKIP LOCKED` on an indexed table
offers all of them, in the same transaction that stores the page.

*Cost:* throughput is bounded by one primary database. Finding a host to crawl also passes over
ready hosts that have nothing due: 9 ms with 20,000 of them and one million URLs. *Revisit if*
leasing becomes the bottleneck, for example with millions of hosts.

## 4. Two-stage ranking with a linear second stage

OpenSearch retrieves a few hundred candidates. Our code reranks them with a weighted sum of scaled
signals. A linear model can be explained exactly, configured without training data, and tested.

*Cost:* it cannot learn interactions between signals. *Revisit when* there are enough relevance
judgments to train and evaluate a learned ranker.

## 5. AI is optional everywhere

Embeddings run locally on CPU with a small open model. The language model sits behind an interface
and is off by default. Every AI step has a time limit and a path that works without it.

*Cost:* small embedding models are less accurate than large hosted ones.

## 6. Redis fails open

If Redis is down, requests skip the cache and the rate limiter. Search staying up matters more than
strict limits during a short outage, and the metric `novasearch_rate_limit_decisions_total` with
`outcome="unavailable"` makes it visible.

*Cost:* no abuse protection during that time. *Revisit if* a paid AI provider is attached: that
endpoint should then fail closed.

## 7. Admin access uses one key, stored as a hash

The server holds only the SHA-256 of a random 256-bit key. A fast hash is enough because such a key
cannot be guessed from a dictionary. User accounts would add password storage, sessions and recovery
for a single operator.

*Revisit if* there is more than one administrator.

## 8. Pages are parsed in processes that can be killed

HTML parsers take quadratic time on some input. In our tests, 250 KB of nested tags kept a fast
native parser busy for more than 6 seconds, and pages may be 5 MB. Checking a page in advance would
need a correct HTML parser, and a thread cannot be stopped. Processes can be, and they also contain
crashes and memory use.

*Cost:* extra processes and copying each page to them. The benchmark showed no loss of throughput.

## 9. The crawler visits pages in the order it finds them

First in, first out gives a breadth-first crawl, which tends to reach important pages early and needs
no estimate of importance. The unused `priority` column was removed.

*Revisit when* PageRank exists and could decide what to recrawl first.

## 10. MinHash instead of SimHash for near duplicates

The first design used SimHash with at most 3 different bits. A test failed, so we measured how often
each method finds a copy with small edits (60 random texts per row, with realistic word frequencies):

| Words | Words changed | Similarity | SimHash | MinHash, 8 bands of 4 |
| --- | --- | --- | --- | --- |
| 150 | 1 | 0.96 | 38% | 100% |
| 300 | 1 | 0.98 | 75% | 100% |
| 300 | 3 | 0.94 | 30% | 100% |
| 1,000 | 3 | 0.98 | 70% | 100% |
| 1,000 | 14 | 0.92 | 18% | 100% |

*Cost:* 64 bytes per document instead of 8, and a GIN index. The crawler computes it in the parser
processes.

## 11. PostgreSQL decides what is a duplicate, not OpenSearch

The decision is stored in PostgreSQL, so an index can be rebuilt from there and is always the same.

*Cost:* one transaction at a time makes these decisions, which bounds indexing at about a thousand
documents per second on the test machine. *Revisit if* that limit matters: the work can be divided.

## 12. News come from feeds, not from crawling front pages

A feed lists new articles with their time in one small request. Finding the same articles on front
pages would need more requests, and a guess at what is an article and when it appeared.

*Cost:* sites without a feed are missing, and the catalog needs care.

## 13. Prices from a free source, checked against the Central Bank

Paid feeds are better, but this project should run without accounts. The free source has errors, so
official rates act as a check and as a fallback.

*Cost:* metals have no second source. *Revisit if* the site becomes public.

## 14. A desktop app on Electron, beside the site

The app needs tabs and private sessions of its own for any site, and the same rendering on every PC.
Electron brings Chromium for both. An installable web app is far smaller, but cannot show other sites
in tabs. Tauri uses the system's web view, with less control over sessions and tabs.

*Cost:* an installer of about 110 MB, and each Chromium security fix needs a new build. *Revisit if*
an installable web app is enough.

## 15. Wikimedia as a second source of images

An index of some thousand pages answers few image searches. Wikimedia Commons is free, needs no
account and names the license. Commercial image interfaces need keys and forbid storing results.

*Cost:* it depends on another service, which sees the words, and knows few private or commercial
subjects. `NOVA_WIKIMEDIA_IMAGES=false` turns it off.
