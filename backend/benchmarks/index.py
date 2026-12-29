"""Measure indexing throughput: duplicate detection, OpenSearch writes and a full rebuild.

Usage: uv run python benchmarks/index.py [--documents 20000]

Erases the database in NOVA_TEST_DATABASE_URL. Documents are synthetic, 500 words long with
realistic word frequencies, and one in ten is a near copy of an earlier one.
"""

import argparse
import asyncio
import logging
import multiprocessing
import os
import random
import time

from sqlalchemy import text
from sqlalchemy.engine import make_url

from novasearch.config import Settings
from novasearch.crawler.fingerprint import content_hash, minhash_bands
from novasearch.indexing.duplicates import examine
from novasearch.indexing.index import SearchIndex, open_client
from novasearch.indexing.worker import EXAMINE_BATCH
from novasearch.resources import Resources

VOCABULARY = [f"word{number}" for number in range(50_000)]
WEIGHTS = [1 / (number + 10) for number in range(50_000)]
ALIAS = "novasearch-benchmark"


def make(number: int) -> tuple[str, bytes, list[int]]:
    copy = number % 10 == 9
    rng = random.Random(number - 5 if copy else number)  # noqa: S311  # repeatable test data
    words = rng.choices(VOCABULARY, WEIGHTS, k=500)
    if copy:
        words[250] = "edited"
    content = " ".join(words)
    return content, content_hash(content), minhash_bands(content)


async def fill(resources: Resources, count: int) -> None:
    async with resources.engine.begin() as connection:
        await connection.execute(text("TRUNCATE hosts RESTART IDENTITY CASCADE"))
        await connection.execute(
            text("INSERT INTO hosts (scheme, hostname, port) VALUES ('https', 'bench.test', 443)")
        )
        await connection.execute(
            text("""INSERT INTO urls (host_id, url) SELECT 1, 'https://bench.test/' || n
                    FROM generate_series(1, :count) n"""),
            {"count": count},
        )
    insert = text("""INSERT INTO documents (url_id, title, content, content_hash, minhash)
                     VALUES (:id, :title, :content, :hash, :minhash)""")
    with multiprocessing.Pool() as pool:
        for start in range(0, count, 1000):
            made = pool.map(make, range(start, min(start + 1000, count)), chunksize=50)
            rows = [
                {"id": n, "title": f"Page {n}", "content": c, "hash": h, "minhash": m}
                for n, (c, h, m) in enumerate(made, start + 1)
            ]
            async with resources.engine.begin() as connection:
                await connection.execute(insert, rows)
    async with resources.engine.connect() as connection:
        autocommit = await connection.execution_options(isolation_level="AUTOCOMMIT")
        await autocommit.execute(text("SET statement_timeout = 0"))
        await autocommit.execute(text("VACUUM ANALYZE documents"))


async def measure(count: int) -> None:
    logging.disable()
    url = os.environ["NOVA_TEST_DATABASE_URL"]
    if not (make_url(url).database or "").endswith("_test"):
        raise SystemExit("The database name must end in _test, because this erases it.")
    settings = Settings(
        database_url=url,
        redis_url="redis://unused",
        opensearch_url=os.environ.get("NOVA_TEST_OPENSEARCH_URL", "http://127.0.0.1:9200"),
        database_statement_timeout_ms=60_000,
    )
    resources = Resources.open(settings)
    client = open_client(settings)
    index = SearchIndex(client, resources.engine, resources.sessions, ALIAS)
    try:
        await fill(resources, 0)
        await index.ensure()
        await fill(resources, count)

        start = time.perf_counter()
        while await examine(resources.sessions, EXAMINE_BATCH):
            pass
        examined = time.perf_counter() - start

        start = time.perf_counter()
        while await index.write_changes():
            pass
        written = time.perf_counter() - start

        start = time.perf_counter()
        await index.rebuild()
        rebuilt = time.perf_counter() - start

        async with resources.engine.connect() as connection:
            copies = await connection.scalar(
                text("SELECT count(*) FROM documents WHERE duplicate_of IS NOT NULL")
            )
        await client.indices.refresh(index=ALIAS)
        stats = await client.indices.stats(index=ALIAS)
        size = stats["_all"]["primaries"]["store"]["size_in_bytes"]
        print(f"documents            {count}, near copies found {copies} of {count // 10}")
        print(f"duplicate detection  {count / examined:.0f} documents/s")
        print(f"writing the index    {count / written:.0f} documents/s")
        print(f"both together        {count / (examined + written):.0f} documents/s")
        print(f"full rebuild         {count / rebuilt:.0f} documents/s")
        print(f"index size           {size / count / 1024:.1f} KB per document")
    finally:
        await client.indices.delete(index=f"{ALIAS}-*", ignore_unavailable=True)
        await client.close()
        await resources.close()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--documents", type=int, default=20_000)
    asyncio.run(measure(parser.parse_args().documents))


if __name__ == "__main__":
    main()
