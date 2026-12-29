# Performance

Each target counts as met only with a result below that others can repeat.

Reference machine: 4 vCPU, 16 GB RAM, SSD, with all services on it.

| What | Target | Measured in | Result |
| --- | --- | --- | --- |
| Lexical search, uncached, 1M documents, 20 requests/s | p95 under 200 ms | Phase 8 | Not measured |
| Hybrid search, same load | p95 under 350 ms | Phase 8 | Not measured |
| Cached search | p95 under 20 ms | Phase 5 | Not measured |
| Autocomplete | p95 under 50 ms | Phase 5 | Not measured |
| Crawl rate over many hosts, one worker | 50 pages/s | Phase 2 | 108 pages/s, local server |
| Indexing without embeddings | 500 documents/s | Phase 3 | about 620 documents/s, 20,000 documents |

Search quality is measured too: nDCG@10 and MRR on a public judged dataset. From Phase 4, CI will
fail if a ranking change lowers nDCG@10 beyond an agreed margin.

## Results

**Crawl rate, Phase 2.** `make bench`, on 2 virtual CPU cores with 8 GB RAM, which also ran PostgreSQL
16 and the web server. The server waited 100 ms before each answer. Pages had 800 words and 29 links.

| Hosts | Concurrency | Documents | Pages/s | CPU of the main process |
| --- | --- | --- | --- | --- |
| 200 | 100 | 2,200 | 108 | 55% of a core |
| 400 | 200 | 4,400 | 156 | 72% of a core |

This shows what the code and the database can sustain. A crawl of the real web will be slower,
because of network latency, larger pages, and crawl delays when there are few hosts: one host at the
default delay gives at most one page per second.

**Indexing, Phase 3.** `uv run python benchmarks/index.py` on the same machine, with OpenSearch 3.5
(1 GB heap) on it as well. 20,000 synthetic documents of 500 words, a tenth of them near copies.

| Step | Documents/s |
| --- | --- |
| Duplicate detection | 920–946 |
| Writing the index | 1,844–1,902 |
| Both together | 614–632 |
| Full rebuild | 1,811–1,868 |

All 2,000 near copies were found. The index took 3.6 KB per document. Larger collections have not
been measured.
