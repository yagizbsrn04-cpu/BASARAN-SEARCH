"""Plain BM25 over all text fields.

This is the baseline that Phase 4 must beat, and a way to look into the index from the command line.
"""

from dataclasses import dataclass

from opensearchpy import AsyncOpenSearch

FIELDS = ["title", "description", "url_words", "content", "stemmed.*"]


@dataclass(frozen=True, slots=True)
class Hit:
    url_id: int
    score: float
    title: str
    url: str


async def bm25(client: AsyncOpenSearch, index: str, query: str, size: int = 10) -> list[Hit]:
    response = await client.search(
        index=index,
        body={
            "size": size,
            "_source": ["title", "url"],
            "query": {
                "multi_match": {
                    "query": query,
                    "fields": FIELDS,
                    "type": "most_fields",
                    "lenient": True,
                }
            },
        },
    )
    return [
        Hit(int(hit["_id"]), hit["_score"], hit["_source"]["title"], hit["_source"]["url"])
        for hit in response["hits"]["hits"]
    ]
