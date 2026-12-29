# HTTP API

Interactive documentation with every field: <http://localhost:8000/docs>.

| Endpoint | Purpose |
| --- | --- |
| `GET /api/v1/search` | Search |
| `GET /api/v1/news` | Articles from news feeds |
| `GET /api/v1/images?q=&page=&language=` | Images with title, page, size and credit. `language` is `en` or `tr`. |
| `GET /api/v1/markets` | Latest price of each currency, metal and coin |
| `GET /api/v1/markets/{symbol}?range=` | Its history: `day`, `week`, `month` or `quarter` |
| `GET /api/v1/suggest?q=` | Up to 6 completions from page titles |
| `GET /api/v1/overview` | Number of indexed pages and the largest sites |
| `GET /api/v1/admin/stats` | Size of the crawl (admin key) |
| `POST /api/v1/admin/seeds` | Queue URLs for crawling (admin key) |
| `GET /health/live`, `/health/ready` | Probes |

## Search

| Parameter | Values |
| --- | --- |
| `q` | Required, up to 200 characters. Plain words: there are no operators. |
| `page` | 1 to 100, with 10 results each |
| `host` | Exact hostname |
| `language` | Two or three letters, such as `tr` |
| `period` | `day`, `week`, `month` or `year`. Leaves out pages without a publication date. |
| `sort` | `relevance` (default) or `newest` |

```json
{
  "query": "pyhton files",
  "page": 1,
  "pages": 3,
  "total": 24,
  "total_is_exact": true,
  "took_ms": 11,
  "results": [
    {
      "title": [{ "text": "Reading ", "match": false }, { "text": "files", "match": true }],
      "snippet": [{ "text": "…", "match": false }],
      "url": "https://docs.example/files",
      "host": "docs.example",
      "language": "en",
      "published_at": null,
      "country": null
    }
  ],
  "hosts": [{ "value": "docs.example", "count": 24 }],
  "languages": [{ "value": "en", "count": 24 }],
  "countries": [],
  "sports": [],
  "correction": "python files"
}
```

Titles and snippets are lists of segments, not HTML. Clients cannot inject markup from a page by
mistake. Counts above 10,000 are lower bounds (`total_is_exact` is false).

Queries of up to three words must match completely, longer ones to three quarters.

## News

`/api/v1/news` takes the parameters of the search and these. All are optional, `q` too: without it the
newest articles come first. A page has 20 articles.

| Parameter | Values |
| --- | --- |
| `section` | `news`, `sport`, `finance` (with stocks and crypto), `markets` (stocks and crypto), `stocks` or `crypto` |
| `country` | Two letters for the country of the publisher, such as `tr` |
| `sport` | For example `football`, `basketball` or `swimming` |
| `transfer` | `true` for transfer news only |

The answer also counts the articles per country and sport.

## Errors

Errors use `application/problem+json` (RFC 9457). 422 means that a parameter is not valid, 429 comes
with `Retry-After`, and 503 means that the index is missing or OpenSearch is down.
