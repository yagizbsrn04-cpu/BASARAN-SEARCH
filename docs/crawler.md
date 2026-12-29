# Crawler

The crawler introduces itself as `BasaranSearchBot` with a contact address, and refuses to start
without one (`NOVA_CRAWLER_CONTACT`).

```sh
novasearch seed https://docs.python.org/3/   # queue a starting point
novasearch crawl                             # run a worker, start as many as needed
novasearch crawl --until-idle                # stop when nothing is due
```

`POST /api/v1/admin/seeds` queues URLs over HTTP.

## What it respects

- **robots.txt** by RFC 9309: read before anything else on a host and again after 24 hours. A 4xx
  answer means no rules. A 5xx, a 429 or no answer means that the host is not crawled for now.
- **Crawl delay**: the larger of the site's `Crawl-delay` and our minimum (1 second by default). A
  host never gets two requests at once, whatever the number of workers.
- **`Retry-After`** on 429 and 503, for up to 24 hours. Other failures double the wait each time.
- **`noindex` and `nofollow`** in meta tags, `X-Robots-Tag` and link attributes.
- **Access limits**: a 401 or 403 is final. The crawler keeps no cookies and fills in no forms.

Known limit: requests that follow a robots.txt redirect to another host do not wait for that host's
delay.

## Which URLs it crawls

By default (`seeded` scope) it stays on seeded hosts and on hosts that a seed redirects to. With
`NOVA_CRAWLER_SCOPE=open` it follows links anywhere.

Normalization gives each page one spelling: lower-case scheme and host, no default port, no
fragment, resolved dot segments, uniform escapes and no tracking parameters. It keeps the order of
query parameters, because some servers depend on it. It rejects IP addresses, URLs with credentials,
and paths that repeat a segment more than three times. A depth limit and a URL limit per host stop
the remaining traps.

## When it comes back

First after 7 days, then between 1 and 30 days. The interval halves when a page has changed and
grows by half when it has not. Requests are conditional (`ETag`, `Last-Modified`), so an unchanged
page costs one small answer. A newer `lastmod` in a sitemap brings a page forward.

A page that disappears, starts to redirect or becomes `noindex` is marked as removed. After five
failed attempts a URL is given up until it is seeded again.

News feeds follow other rules, see [news-and-markets.md](news-and-markets.md).

## Hostile input

| Threat | Defense |
| --- | --- |
| A name or redirect that leads to an internal address | Every resolved address and every socket destination must be public, on port 80 or 443 |
| DNS rebinding | One lookup per connection. The checked address is the connected one. |
| Compression bomb | Size limit counts decompressed bytes |
| Slow server | One time limit for the whole request |
| HTML that takes hours to parse, or crashes the parser | Parsing runs in separate processes, limited to 5 seconds and 1 GB, and killed beyond that |
| XML entity tricks in sitemaps | Documents with a DTD are refused |
| Sitemap that lists another site's URLs | Ignored |

The address check cannot be switched off by configuration.

## Not covered yet

Pages that need JavaScript to show their content, and PDF and other formats.
