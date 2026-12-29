# Roadmap

A phase is finished when its exit criterion passes in CI, not when its code exists.

| Phase | Delivers | Exit criterion |
| --- | --- | --- |
| **1. Foundation** (built) | Architecture, schema, API skeleton, observability, CI | Stack starts from a clean clone and all tests pass |
| **2. Crawler** (built) | URL normalization, robots.txt, sitemaps, frontier leasing, politeness, retries, recrawling, extraction, SSRF guard | Crawls a local test site with traps, redirects and errors. Never breaks robots.txt or per-host delay with several workers. Refuses private addresses, including through redirects and DNS rebinding. |
| **3. Indexing** (built) | Analyzers, OpenSearch mapping, exact and near-duplicate detection, incremental updates | A full rebuild equals an incremental index. A killed indexer loses nothing. |
| **4. Ranking** | BM25 retrieval, PageRank, second-stage signals, intent, explanations | Beats plain BM25 on nDCG@10 on a judged dataset, or we report that it does not |
| **5. Search API** (partly built) | Search, image records (built), filters, sorting, pagination, suggestions, typo correction, related searches, analytics, caching | API contract tests pass and cached latency is measured |
| **6. Interface** (partly built) | Home, results, images, advanced search, settings, analytics dashboard | End-to-end tests against a really crawled index. Accessible by keyboard and screen reader. |
| **7. AI** | Embeddings, hybrid retrieval, cited answers | Every citation maps to a retrieved passage. Search tests pass with AI off. |
| **8. Hardening** | Load tests, security review, optimization | Every row in [performance.md](performance.md) has a measured result |
| **9. Release** | Kubernetes manifests, deployment guide, screenshots, demo GIF, public demo | A stranger can deploy it using only the documentation |

The site was built before ranking so that results can be seen and judged early. Still open in Phase
5: caching, related searches, query expansion and analytics. Still open in Phase 6:
advanced search, trending topics and the analytics dashboard.

## Scope

BAŞARAN SEARCH will index a chosen part of the web (documentation, reference and news sites, from
hundreds of thousands to about a million pages), not all of it. A focused index can give good results
on one server. Crawling at the scale of commercial engines is a matter of budget, not only of code.
