"""Measure crawl throughput against a local web server.

Usage: uv run python benchmarks/crawl.py [--hosts 200] [--pages 10] [--concurrency 100]

Erases the database in NOVA_TEST_DATABASE_URL. It leaves out internet latency, so it measures what
our code and PostgreSQL can sustain, not the speed of a crawl of the real web.
"""

import argparse
import asyncio
import multiprocessing
import os
import resource
import socket
import time

from aiohttp import web
from aiohttp.abc import AbstractResolver, ResolveResult
from sqlalchemy import text
from sqlalchemy.engine import make_url

from novasearch.config import Settings
from novasearch.crawler.fetch import Fetcher
from novasearch.crawler.frontier import Frontier
from novasearch.crawler.network import Guard
from novasearch.crawler.sandbox import Sandbox
from novasearch.crawler.worker import Crawler
from novasearch.resources import Resources

WORDS = [
    "search",
    "engine",
    "index",
    "crawler",
    "ranking",
    "document",
    "token",
    "query",
    "vector",
    "link",
    "graph",
    "page",
]


def serve(port: int, pages: int, latency: float) -> None:
    def body(number: int) -> str:
        links = "".join(f'<a href="/p{(number + step) % pages}">page</a>' for step in range(1, 30))
        text_ = " ".join(WORDS[(number * 7 + i * i) % len(WORDS)] + str(i % 97) for i in range(800))
        return f"<html><title>Page {number}</title><main><p>{text_}</p>{links}</main></html>"

    bodies = [body(number) for number in range(pages)]

    async def handle(request: web.Request) -> web.Response:
        await asyncio.sleep(latency)
        name = request.path[1:]
        if name and not name.startswith("p"):
            return web.Response(status=404)
        return web.Response(text=bodies[int(name[1:] or 0)], content_type="text/html")

    app = web.Application()
    app.router.add_get("/{path:.*}", handle)
    web.run_app(app, host="127.0.0.1", port=port, print=None, access_log=None)


class LocalDns(AbstractResolver):
    async def resolve(
        self, host: str, port: int = 0, family: socket.AddressFamily = socket.AF_INET
    ) -> list[ResolveResult]:
        return [
            ResolveResult(
                hostname=host, host="127.0.0.1", port=port, family=family, proto=0, flags=0
            )
        ]

    async def close(self) -> None:
        pass


async def measure(args: argparse.Namespace, port: int) -> None:
    url = os.environ["NOVA_TEST_DATABASE_URL"]
    if not (make_url(url).database or "").endswith("_test"):
        raise SystemExit("The database name must end in _test, because this erases it.")
    settings = Settings(
        database_url=url,
        redis_url="redis://unused",
        opensearch_url="http://unused",
        crawler_concurrency=args.concurrency,
        crawler_delay_seconds=args.delay,
    )
    resources = Resources.open(settings)
    async with resources.engine.begin() as connection:
        await connection.execute(text("TRUNCATE hosts RESTART IDENTITY CASCADE"))
    frontier = Frontier(resources.sessions, settings)
    await frontier.add_seeds([f"http://h{n}.bench.test:{port}/" for n in range(args.hosts)])
    async with (
        Sandbox(args.parsers) as sandbox,
        Fetcher(
            contact="https://example.com/bot",
            concurrency=args.concurrency,
            timeout_seconds=20,
            guard=Guard(ports=[port], trusted_addresses=["127.0.0.1"]),
            resolver=LocalDns(),
        ) as fetcher,
    ):
        crawler = Crawler(frontier, fetcher, sandbox, settings)
        start, cpu = time.perf_counter(), time.process_time()
        await crawler.run(until_idle=True)
        elapsed, cpu = time.perf_counter() - start, time.process_time() - cpu
    async with resources.engine.connect() as connection:
        documents = await connection.scalar(text("SELECT count(*) FROM documents"))
    await resources.close()
    requests = args.hosts * (args.pages + 3)  # robots.txt, sitemap.xml and "/" as well
    memory = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024
    print(f"documents   {documents} in {elapsed:.1f} s")
    print(f"pages/s     {documents / elapsed:.1f}")
    print(f"requests/s  {requests / elapsed:.1f}")
    print(f"politeness  allows at most {args.hosts / args.delay:.0f} requests/s")
    print(f"main proc   {cpu / elapsed:.0%} of one CPU core, {memory:.0f} MB peak")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--hosts", type=int, default=200)
    parser.add_argument("--pages", type=int, default=10)
    parser.add_argument("--concurrency", type=int, default=100)
    parser.add_argument("--parsers", type=int, default=2)
    parser.add_argument("--delay", type=float, default=1.0)
    parser.add_argument("--latency", type=float, default=0.1)
    args = parser.parse_args()
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    server = multiprocessing.Process(target=serve, args=(port, args.pages, args.latency))
    server.start()
    try:
        time.sleep(1)
        asyncio.run(measure(args, port))
    finally:
        server.terminate()


if __name__ == "__main__":
    main()
