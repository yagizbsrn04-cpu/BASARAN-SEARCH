"""Sorting articles into sections and sports by their address and title.

Feeds of one topic say so in the catalog. This finds the topic of articles from general feeds. It is
a list of words, so it makes mistakes: it is meant for browsing, not for counting.
"""

import re
from typing import NamedTuple
from urllib.parse import unquote, urlsplit

SECTIONS = ("news", "sport", "finance", "stocks", "crypto")
SPORTS = (
    "football", "basketball", "volleyball", "tennis", "swimming", "motorsport", "athletics",
    "cycling", "combat", "winter", "golf", "cricket", "rugby", "american-football", "baseball",
    "ice-hockey", "esports",
)  # fmt: skip

_SECTION_PATHS = {
    "sport": r"sports?|spor|deportes?|esportes?|sportnews|calcio|futbol|football|soccer|nba|nfl|f1",
    "finance": r"finance|finans|ekonomi|economy|economia|econom[ií]a|economie|wirtschaft|business|"
    r"markets?|borsa|money|para|finanzen|finanza",
}  # fmt: skip
_SECTION = {
    name: re.compile(rf"/(?:[a-z]+-)?(?:{words})(?:-[a-z]+)?/", re.IGNORECASE)
    for name, words in _SECTION_PATHS.items()
}

# Whole words, or beginnings of words where a "*" follows. Compared without accents.
_SPORT_WORDS = {
    "american-football": "nfl; super bowl; quarterback; touchdown*",
    "basketball": "basketbol*; basketball; baloncesto; basquete; nba; wnba; euroleague; euroligue; "
    "eurocup; fiba; tbl",
    "volleyball": "voleybol*; volleyball; voleibol; pallavolo; cev; sultanlar ligi; "
    "filenin sultanlari",
    "tennis": "tenis*; tennis; atp; wta; wimbledon; roland garros; grand slam",
    "swimming": "yuzme; yuzucu*; swimming; swimmer*; natacion; natation; nuoto; schwimmen; "
    "world aquatics; freestyle; backstroke; breaststroke; sutopu; water polo",
    "motorsport": "formula 1; formula1; f1; motogp; motorsport*; nascar; wrc; grand prix",
    "athletics": "atletizm; athletics; atletismo; athletisme; leichtathletik; maraton*; marathon*; "
    "sprinter*",
    "cycling": "bisiklet*; cycling; cyclist*; ciclismo; cyclisme; tour de france; giro d italia",
    "combat": "boks*; boxing; boxer*; boxeo; ufc; mma; gures*; wrestling; judo; karate; taekwondo; "
    "tekvando",
    "winter": "kayak; skiing; biathlon; biatlon; snowboard*; ski jumping; figure skating; "
    "artistik buz pateni",
    "ice-hockey": "nhl; ice hockey; buz hokeyi; eishockey",
    "golf": "golf; pga; liv golf",
    "cricket": "cricket; ipl; test match",
    "rugby": "rugby; six nations; ragbi",
    "baseball": "mlb; baseball; beyzbol",
    "esports": "esports; e sports; espor; e spor; valorant; league of legends; counter strike",
    # Last, because "football" also appears in "American football".
    "football": "futbol*; football; soccer; calcio; fussball; futebol; super lig; premier league; "
    "champions league; sampiyonlar ligi; uefa; fifa; la liga; bundesliga; serie a; ligue 1; "
    "galatasaray*; fenerbahce*; besiktas jk; trabzonspor*; world cup; dunya kupasi; penalti*",
}
_CRYPTO_WORDS = (
    "kripto*; crypto*; cripto*; krypto*; bitcoin*; btc; ethereum; ether; altcoin*; stablecoin*; "
    "blockchain; blokzincir*; dogecoin; solana; ripple; xrp; binance; coinbase; web3; defi; nft*"
)
# Only for articles that are about finance already: "shares" also has an everyday meaning.
_STOCK_WORDS = (
    "borsa*; bist*; hisse*; halka arz*; temettu*; stock*; shares; share price*; equities; ipo; "
    "dividend*; nasdaq; dow; s p 500; wall street; nyse; nikkei; dax; ftse; cac 40; hang seng; "
    "sensex; nifty; kospi; stoxx; ibovespa; aktie*; borse; bourse; bolsa*; acciones; acoes; azioni"
)
_TRANSFER_WORDS = (
    "transfer*; signs for; signs with; signing*; joins on loan; on loan; fichaje*; ficha por; "
    "mercato; calciomercato; wechsel; bonservis*; kiralik; kadrosuna katti; imzayi atti; "
    "resmen acikladi; contract extension; free agent*; trade deadline"
)


def _pattern(words: str) -> re.Pattern[str]:
    parts = []
    for word in words.split(";"):
        word = word.strip()
        stem = word.endswith("*")
        parts.append(re.escape(word.rstrip("*")) + (r"\w*" if stem else ""))
    return re.compile(rf"\b(?:{'|'.join(parts)})\b")


_SPORT = {sport: _pattern(words) for sport, words in _SPORT_WORDS.items()}
_TRANSFER = _pattern(_TRANSFER_WORDS)
_CRYPTO = _pattern(_CRYPTO_WORDS)
_STOCKS = _pattern(_STOCK_WORDS)
_FOLD = str.maketrans(
    "çğıöşüâîûáàãäéèêëíìïóòôõúùñ", "cgiosuaiuaaaaeeeeiiioooouun"
)  # fmt: skip
_NOT_WORD = re.compile(r"[^a-z0-9]+")


class Topic(NamedTuple):
    section: str
    sport: str | None
    transfer: bool


def classify(section: str, sport: str | None, url: str, title: str) -> Topic:
    """The topic of an article. What its feed says about it comes first."""
    path = unquote(urlsplit(url).path)
    if section == "news":
        section = next(
            (name for name, pattern in _SECTION.items() if pattern.search(path)), section
        )
    words = _words(f"{path} {title}")
    if section in ("news", "finance") and _CRYPTO.search(words):
        section = "crypto"
    elif section == "finance" and _STOCKS.search(words):
        section = "stocks"
    if section != "sport":
        return Topic(section, None, False)
    if sport is None:
        sport = next((name for name, pattern in _SPORT.items() if pattern.search(words)), None)
    return Topic(section, sport, bool(_TRANSFER.search(words)))


def _words(text: str) -> str:
    folded = text.replace("İ", "i").replace("I", "i").lower().translate(_FOLD)
    return _NOT_WORD.sub(" ", folded)
