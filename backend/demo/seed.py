"""Fill a test database with a small, repeatable collection for end-to-end tests of the site.

Usage: uv run python demo/seed.py

Pages are the documentation strings of Python's standard library, plus a few short Turkish texts.
It erases the database in NOVA_DATABASE_URL, whose name must therefore end in _test, and then
indexes the pages in the same way as real ones.
"""

import ast
import asyncio
import json
import math
import sys
import sysconfig
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.engine import make_url

from novasearch.config import load_settings
from novasearch.crawler.fingerprint import content_hash, minhash_bands
from novasearch.indexing import run
from novasearch.markets.sources import Quote
from novasearch.markets.store import MarketStore
from novasearch.resources import Resources

TURKISH = {
    "cay-demleme": (
        "Çay nasıl demlenir?",
        "İyi bir çay için önce su kaynatılır. Demliğe her bardak için bir tatlı kaşığı çay konur "
        "ve üzerine sıcak su eklenir. Çay kısık ateşte on beş dakika kadar demlenir. Bu süre daha "
        "uzun olursa çay acı olur, ama daha kısa olursa rengi açık kalır.",
    ),
    "kitap-onerileri": (
        "Kış için kitap önerileri",
        "Uzun kış geceleri için sevdiğim kitapları bir araya getirdim. Her kitap için kısa bir "
        "not da yazdım. Bu listede hem yeni hem de eski romanlar var ve hepsi çok güzel.",
    ),
    "istanbul-vapurlari": (
        "İstanbul vapurları",
        "İstanbul için vapur yalnızca bir ulaşım aracı değil, şehrin kendisi gibi bir şeydir. "
        "Karşıya geçerken bir bardak çay ve simit alınır, sonra martılar izlenir.",
    ),
}


# Invented headlines: country, section, sport, hours ago, title.
NEWS = [
    ("tr", "sport", None, 1, "Fenerbahçe yeni transferini açıkladı"),
    ("tr", "sport", None, 3, "Milli yüzücü Avrupa rekoru kırdı"),
    ("tr", "sport", None, 5, "EuroLeague haftasında üç galibiyet"),
    ("tr", "news", None, 2, "Meclis yeni yıl için toplandı"),
    ("tr", "finance", None, 4, "Merkez Bankası faiz kararını açıkladı"),
    ("gb", "sport", "football", 6, "Striker signs for London club until 2030"),
    ("gb", "news", None, 7, "Parliament returns after the winter break"),
    ("us", "finance", None, 8, "Markets close higher before the holidays"),
    ("tr", "crypto", None, 9, "Bitcoin yeni yıla sakin giriyor"),
    ("us", "stocks", None, 10, "Nasdaq ends the year with a small gain"),
    ("jp", "news", None, 26, "New train line opens to passengers"),
    ("br", "news", None, 50, "Rain returns to the south"),
]
CALM = "This invented article exists for tests of the site and it has no other meaning. "


def demo_images(url: str, title: str) -> str:
    """Every fifth page or so has an image. The addresses exist only in the browser tests."""
    if len(title) % 5:
        return "[]"
    image = f"https://images.example/{url.rpartition('/')[2]}.jpg"
    return json.dumps([{"url": image, "text": title, "width": 640, "height": 400}])


def python_pages() -> list[tuple[str, str, str]]:
    library = Path(sysconfig.get_paths()["stdlib"])
    pages = []
    for path in sorted([*library.glob("*.py"), *library.glob("*/__init__.py")]):
        package = path.name == "__init__.py"
        name = path.parent.name if package else path.stem
        if name.startswith("_") or name in ("test", "idlelib", "turtledemo"):
            continue
        tree = ast.parse(path.read_bytes())
        parts = [ast.get_docstring(tree) or ""]
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef | ast.ClassDef) and (
                doc := ast.get_docstring(node)
            ):
                parts.append(f"{node.name}\n{doc}")
        content = "\n".join(parts).replace("\0", "").strip()[:20_000]
        if content:
            summary = parts[0].strip().partition("\n")[0].rstrip(".")
            title = f"{name}: {summary}" if summary else name
            host = "packages.python.example" if package else "modules.python.example"
            pages.append((f"https://{host}/{name}", title[:120], content))
    return pages


async def add_prices(resources: Resources) -> None:
    """Invented prices: a slow rise with some movement."""
    now = datetime.now(UTC)
    store = MarketStore(resources.sessions)

    def quote(symbol: str, base: float, ago: timedelta) -> Quote:
        days = ago.total_seconds() / 86_400
        price = Decimal(base * (1 - days / 900 + math.sin(days * 1.7) / 300)).quantize(
            Decimal("0.0001")
        )
        return Quote(symbol, now - ago, price, price * Decimal("1.002"), Decimal("0.35"))

    official = {"USD": 51.6, "EUR": 55.1, "GBP": 69.4, "CHF": 64.8, "JPY": 0.318}
    async with resources.engine.begin() as connection:
        await connection.execute(text("TRUNCATE quotes"))
    await store.save(
        [
            quote(s, base, timedelta(days=n, hours=1))
            for s, base in official.items()
            for n in range(90)
        ],
        "official",
    )
    market = {"USD": 51.7, "EUR": 55.2, "GOLD_GRAM": 6010, "SILVER_GRAM": 70.8}
    coins = {"BTC": 4_500_000, "ETH": 152_000, "DOGE": 7.4}
    await store.save(
        [
            replace(price, buying=price.selling)
            for s, base in coins.items()
            for n in range(200)
            for price in [quote(s, base, timedelta(minutes=5 * n))]
        ],
        "market",
    )
    await store.save(
        [
            quote(s, base, timedelta(minutes=5 * n))
            for s, base in market.items()
            for n in range(200)
        ],
        "market",
    )


async def main() -> None:
    settings = load_settings()
    if not (make_url(settings.database_url.get_secret_value()).database or "").endswith("_test"):
        sys.exit("The database name must end in _test, because this erases it.")
    pages = python_pages()
    pages += [(f"https://gunluk.example/{path}", *page) for path, page in TURKISH.items()]
    resources = Resources.open(settings)
    async with resources.engine.begin() as connection:
        await connection.execute(text("TRUNCATE hosts RESTART IDENTITY CASCADE"))
        for number, (url, title, content) in enumerate(pages):
            host = url.split("/")[2]
            await connection.execute(
                text("""INSERT INTO hosts (scheme, hostname, port) VALUES ('https', :host, 443)
                        ON CONFLICT DO NOTHING"""),
                {"host": host},
            )
            await connection.execute(
                text("""
                    WITH added AS (
                        INSERT INTO urls (host_id, url)
                        SELECT id, :url FROM hosts WHERE hostname = :host RETURNING id
                    )
                    INSERT INTO documents (url_id, title, content, content_hash, minhash,
                                           published_at, images)
                    SELECT id, :title, :content, :hash, :minhash, :published,
                           CAST(:images AS jsonb) FROM added
                """),
                {
                    "url": url,
                    "images": demo_images(url, title),
                    "host": host,
                    "title": title,
                    "content": content,
                    "hash": content_hash(content),
                    "minhash": minhash_bands(content),
                    "published": datetime.now(UTC) - timedelta(days=number * 3)
                    if number % 2
                    else None,
                },
            )
        for number, (country, section, sport, hours, title) in enumerate(NEWS):
            host = f"news-{country}.example"
            content = f"{title}. {CALM}"
            await connection.execute(
                text("""INSERT INTO hosts (scheme, hostname, port) VALUES ('https', :host, 443)
                        ON CONFLICT DO NOTHING"""),
                {"host": host},
            )
            await connection.execute(
                text("""
                    WITH added AS (
                        INSERT INTO urls (host_id, url, news_at, country, section, sport)
                        SELECT id, :url, now() - make_interval(hours => :hours), :country,
                               :section, CAST(:sport AS text)
                        FROM hosts WHERE hostname = :host RETURNING id
                    )
                    INSERT INTO documents (url_id, title, content, content_hash, minhash, language,
                                           images)
                    SELECT id, :title, :content, :hash, :minhash, :language,
                           CAST(:images AS jsonb) FROM added
                """),
                {
                    "url": f"https://{host}/{number}",
                    "images": demo_images(f"https://{host}/{number}", title),
                    "host": host,
                    "hours": hours,
                    "country": country,
                    "section": section,
                    "sport": sport,
                    "title": title,
                    "content": content,
                    "hash": content_hash(content),
                    "minhash": minhash_bands(content),
                    "language": "tr" if country == "tr" else "en",
                },
            )
    await add_prices(resources)
    await resources.close()
    await run.rebuild(settings)
    await run.index(settings, until_idle=True)
    print(f"{len(pages) + len(NEWS)} pages")


if __name__ == "__main__":
    asyncio.run(main())
