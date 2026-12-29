"""Command line entry point."""

import argparse
import asyncio
import hashlib
import secrets
import sys

import uvicorn

from novasearch.config import load_settings
from novasearch.crawler.frontier import News
from novasearch.crawler.run import add_seeds, crawl
from novasearch.indexing import run as indexing
from novasearch.logs import configure_logging
from novasearch.markets.worker import collect
from novasearch.news import run as news
from novasearch.news.topics import SECTIONS, SPORTS


def _serve(args: argparse.Namespace) -> None:
    uvicorn.run(
        "novasearch.api.app:create_app",
        factory=True,
        host=args.host,
        port=args.port,
        reload=args.reload,
        log_config=None,  # novasearch.logs formats every log line
        access_log=False,  # our middleware writes the access log
        server_header=False,
    )


def _admin_key(_: argparse.Namespace) -> None:
    key = secrets.token_urlsafe(32)
    print(f"Admin key (store it safely, it is not shown again): {key}")
    print(f"NOVA_ADMIN_KEY_SHA256={hashlib.sha256(key.encode()).hexdigest()}")


def _seed(args: argparse.Namespace) -> None:
    accepted, rejected = asyncio.run(add_seeds(load_settings(), args.urls))
    for url in accepted:
        print(f"queued {url}")
    for url in rejected:
        print(f"not a crawlable URL: {url}", file=sys.stderr)
    if rejected:
        raise SystemExit(1)


def _crawl(args: argparse.Namespace) -> None:
    settings = load_settings()
    configure_logging(settings)
    asyncio.run(crawl(settings, until_idle=args.until_idle))


def _index(args: argparse.Namespace) -> None:
    settings = load_settings()
    configure_logging(settings)
    asyncio.run(indexing.index(settings, until_idle=args.until_idle))


def _reindex(_: argparse.Namespace) -> None:
    settings = load_settings()
    configure_logging(settings)
    asyncio.run(indexing.rebuild(settings))


def _search(args: argparse.Namespace) -> None:
    hits = asyncio.run(indexing.search(load_settings(), " ".join(args.query)))
    for hit in hits:
        print(f"{hit.score:7.2f}  {hit.title or '(no title)'}\n         {hit.url}")
    if not hits:
        print("No results.")


def _markets(args: argparse.Namespace) -> None:
    settings = load_settings()
    configure_logging(settings)
    asyncio.run(collect(settings, once=args.once))


def _subscribe(args: argparse.Namespace) -> None:
    extra = None
    if args.url:
        extra = (args.url, News(args.country, args.section, args.sport))
    added = asyncio.run(news.subscribe(load_settings(), extra))
    print(f"{added} new feeds")


def _news_status(_: argparse.Namespace) -> None:
    feeds = asyncio.run(news.status(load_settings()))
    for feed in feeds:
        if feed.last_crawled_at is None:
            state = "waiting" if feed.host_answers else "no answer"
        else:
            state = "ok" if feed.last_status in (200, 304) else f"error {feed.last_status}"
        print(f"{state:<10} {feed.section:<8} {feed.country}  {feed.url}")
    working = sum(feed.last_status in (200, 304) for feed in feeds)
    print(f"{working} of {len(feeds)} feeds work")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="novasearch")
    commands = parser.add_subparsers(required=True)

    serve = commands.add_parser("serve", help="run the HTTP API")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8000)
    serve.add_argument("--reload", action="store_true")
    serve.set_defaults(run=_serve)

    admin_key = commands.add_parser("admin-key", help="generate an admin key and its hash")
    admin_key.set_defaults(run=_admin_key)

    seed = commands.add_parser("seed", help="queue URLs for crawling")
    seed.add_argument("urls", nargs="+", metavar="URL")
    seed.set_defaults(run=_seed)

    crawler = commands.add_parser("crawl", help="run a crawler worker")
    crawler.add_argument("--until-idle", action="store_true", help="stop when nothing is due")
    crawler.set_defaults(run=_crawl)

    indexer = commands.add_parser("index", help="run an indexer worker")
    indexer.add_argument("--until-idle", action="store_true", help="stop when nothing is left")
    indexer.set_defaults(run=_index)

    reindex = commands.add_parser("reindex", help="rebuild the search index without downtime")
    reindex.set_defaults(run=_reindex)

    search = commands.add_parser("search", help="search with plain BM25, for inspection")
    search.add_argument("query", nargs="+")
    search.set_defaults(run=_search)

    prices = commands.add_parser("markets", help="collect exchange rates and metal prices")
    prices.add_argument("--once", action="store_true", help="update once and stop")
    prices.set_defaults(run=_markets)

    subscribe = commands.add_parser("news-subscribe", help="follow the built-in feeds, or one more")
    subscribe.add_argument("url", nargs="?", help="address of an RSS or Atom feed")
    subscribe.add_argument("--country", default="tr", help="two letters, such as tr")
    subscribe.add_argument("--section", default="news", choices=SECTIONS)
    subscribe.add_argument("--sport", choices=SPORTS)
    subscribe.set_defaults(run=_subscribe)

    status = commands.add_parser("news-status", help="show which news feeds work")
    status.set_defaults(run=_news_status)

    args = parser.parse_args(argv)
    args.run(args)
