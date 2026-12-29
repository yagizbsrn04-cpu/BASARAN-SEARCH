# News, sport and prices

## News feeds

```sh
novasearch news-subscribe                                  # follow the built-in feeds
novasearch news-subscribe https://site.example/rss --country tr --section sport --sport tennis
novasearch news-status                                     # which feeds work
```

The crawler does the rest. [`catalog.py`](../backend/src/novasearch/news/catalog.py) lists about 230
RSS and Atom feeds from more than 60 countries. This is a selection, not all news of the world.
Publishers move feeds without notice, so some entries will be out of date: `news-status` shows them.
The country is that of the publisher.

- A feed is checked every 15 minutes while it has new articles, and up to every 2 hours otherwise.
- Feeds and new articles go before all other pages of a site.
- Only links and times come from the feed. The text comes from the article, with the same rules as for
  any page: robots.txt, crawl delay and `noindex`.
- A feed address that the crawler knew as an ordinary page becomes a feed.
- A site that is known only through its feed gets no further crawling. Seed it to crawl all of it.
- Articles older than 30 days are left out when a feed lists them. A date in the future counts as now.
- The same agency report on several sites appears once, because it is a near duplicate.
- A feed is never given up. After errors it is tried again, at least once a day.

## Sections

An article belongs to news, sport, finance, stocks or crypto. The finance page shows the last three
together. The page `/markets` shows stock market and crypto news. The feed decides, or else the
address, such as `/spor/`. In sport, a list of words finds the branch and transfer news in seven languages
([`topics.py`](../backend/src/novasearch/news/topics.py)). Words can mislead, so expect mistakes.

A search in a section prefers recent articles: relevance halves in about three days.

## Prices

`novasearch markets` collects prices in Turkish lira:

| Source | What | How often |
| --- | --- | --- |
| [Truncgil Finans](https://finans.truncgil.com) | Currencies, gold, silver, platinum and palladium | Every 5 minutes |
| [Central Bank of Türkiye](https://www.tcmb.gov.tr/kurlar/kurlar_tr.html) | Official rates | Every hour. The bank publishes on working days at 15:30. |
| [CoinGecko](https://www.coingecko.com) | 12 crypto coins, in the free service without a key | Every 5 minutes |

- **Checked.** A market price that differs from the official rate by more than 15% is refused. The
  market feed gave the Japanese yen a hundred times too low when this was written. Metals have no
  official price, so nothing checks them. The same holds for coins.
- **Fallback.** Without a market price from the last 6 hours, the official rate is shown. The page
  always names the source and the age of a price.
- **History.** On the first start, the official rates of the last 90 days are loaded, and
  CoinGecko supplies the same period for coins. Metals have no archive, so their charts begin with the first start.
- **No share prices.** Stock exchanges license their prices, Borsa İstanbul included. The site has
  stock market news only.
- **Storage.** All samples stay for 8 days, then one per hour, and after a year one per day.

The site updates the page every minute. Prices can still be minutes old, and are not investment
advice. Before you run a public site, ask the sources whether you may publish their data.
