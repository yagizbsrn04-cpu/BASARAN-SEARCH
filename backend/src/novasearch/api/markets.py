"""Exchange rates and metal prices."""

from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Request
from pydantic import BaseModel, ConfigDict

from novasearch.api.rate_limit import enforce_rate_limit
from novasearch.markets.sources import SYMBOLS
from novasearch.markets.store import MarketStore, Range

router = APIRouter(
    prefix="/api/v1/markets", tags=["markets"], dependencies=[Depends(enforce_rate_limit)]
)


class Price(BaseModel):
    """In Turkish lira, for one unit of a currency, one gram or one coin.

    A cryptocurrency has one price, so buying and selling are equal."""

    model_config = ConfigDict(from_attributes=True)

    symbol: str
    kind: Literal["currency", "metal", "crypto"]
    source: Literal["market", "official"]
    at: datetime
    buying: float
    selling: float
    change_percent: float | None


class Point(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    at: datetime
    selling: float


def _store(request: Request) -> MarketStore:
    return MarketStore(request.app.state.resources.sessions)


Store = Annotated[MarketStore, Depends(_store)]


@router.get("")
async def prices(store: Store) -> list[Price]:
    """The latest price of every currency and metal that we have."""
    return [Price.model_validate(price) for price in await store.latest()]


@router.get("/{symbol}")
async def history(
    store: Store,
    symbol: Annotated[str, Path(max_length=20)],
    range: Range = Range.MONTH,  # the name in the address
) -> list[Point]:
    if symbol not in SYMBOLS:
        raise HTTPException(404, "There is no such currency, metal or coin.")
    return [Point.model_validate(point) for point in await store.history(symbol, range)]
