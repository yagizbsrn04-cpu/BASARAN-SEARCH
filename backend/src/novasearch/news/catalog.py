"""News feeds that ``novasearch news-subscribe`` adds: country, section, sport and address.

Publishers move and close feeds without notice. ``novasearch news-status`` shows which ones answer.
A feed that fails does no harm. The country is that of the publisher, not of the events.
"""

from collections.abc import Iterator

from novasearch.crawler.frontier import News

_NEWS = """
tr https://www.trthaber.com/sondakika_articles.rss
tr https://www.trthaber.com/gundem_articles.rss
tr https://www.trthaber.com/dunya_articles.rss
tr https://www.ntv.com.tr/son-dakika.rss
tr https://www.ntv.com.tr/gundem.rss
tr https://www.aa.com.tr/tr/rss/default?cat=guncel
tr https://www.hurriyet.com.tr/rss/anasayfa
tr https://www.hurriyet.com.tr/rss/gundem
tr https://www.sabah.com.tr/rss/gundem.xml
tr https://www.cumhuriyet.com.tr/rss/son_dakika.xml
tr https://www.haberturk.com/rss
tr https://www.milliyet.com.tr/rss/rssnew/sondakikarss.xml
tr https://t24.com.tr/rss
tr https://feeds.bbci.co.uk/turkce/rss.xml
tr https://rss.dw.com/rdf/rss-tur-all
tr https://tr.euronews.com/rss
gb https://feeds.bbci.co.uk/news/rss.xml
gb https://feeds.bbci.co.uk/news/world/rss.xml
gb https://www.theguardian.com/world/rss
gb https://www.independent.co.uk/news/world/rss
gb https://feeds.skynews.com/feeds/rss/world.xml
us https://rss.nytimes.com/services/xml/rss/nyt/World.xml
us https://feeds.npr.org/1001/rss.xml
us https://www.latimes.com/world-nation/rss2.0.xml
us https://feeds.washingtonpost.com/rss/world
us https://feeds.foxnews.com/foxnews/latest
us https://abcnews.go.com/abcnews/internationalheadlines
us https://www.cbsnews.com/latest/rss/world
us https://www.huffpost.com/section/world-news/feed
ca https://www.cbc.ca/webfeed/rss/rss-topstories
ca https://globalnews.ca/feed/
ca https://nationalpost.com/feed/
au https://www.abc.net.au/news/feed/51120/rss.xml
au https://www.smh.com.au/rss/feed.xml
nz https://www.rnz.co.nz/rss/world.xml
ie https://www.thejournal.ie/feed/
ie https://www.rte.ie/feeds/rss/?index=/news/
fr https://www.france24.com/en/rss
fr https://www.lemonde.fr/rss/une.xml
fr https://www.francetvinfo.fr/titres.rss
fr https://www.rfi.fr/en/rss
de https://www.tagesschau.de/xml/rss2
de https://rss.dw.com/rdf/rss-en-all
de https://www.spiegel.de/schlagzeilen/index.rss
de https://www.faz.net/rss/aktuell/
at https://rss.orf.at/news.xml
ch https://www.swissinfo.ch/eng/rss
ch https://www.srf.ch/news/bnf/rss/1646
be https://www.brusselstimes.com/feed
be https://www.euronews.com/rss
nl https://feeds.nos.nl/nosnieuwsalgemeen
it https://www.ansa.it/sito/ansait_rss.xml
it https://www.repubblica.it/rss/homepage/rss2.0.xml
es https://feeds.elpais.com/mrss-s/pages/ep/site/elpais.com/portada
es https://e00-elmundo.uecdn.es/elmundo/rss/portada.xml
es https://www.eldiario.es/rss/
pt https://www.rtp.pt/noticias/rss
gr https://www.ekathimerini.com/feed/
se https://www.svt.se/nyheter/rss.xml
no https://www.nrk.no/toppsaker.rss
dk https://www.dr.dk/nyheder/service/feeds/allenyheder
fi https://feeds.yle.fi/uutiset/v1/recent.rss?publisherIds=YLE_NEWS
pl https://www.rmf24.pl/feed
cz https://english.radio.cz/rss
ro https://www.digi24.ro/rss
hu https://telex.hu/rss
bg https://www.novinite.com/services/news_rdf.php
rs https://n1info.rs/feed/
ua https://www.pravda.com.ua/rss/
ua https://www.ukrinform.net/rss/block-lastnews
ru https://meduza.io/rss/all
ru https://www.themoscowtimes.com/rss/news
az https://report.az/rss/
ge https://civil.ge/feed
qa https://www.aljazeera.com/xml/rss/all.xml
ae https://gulfnews.com/feed
sa https://www.arabnews.com/rss.xml
il https://www.timesofisrael.com/feed/
il https://www.haaretz.com/srv/haaretz-latest-headlines
ps https://english.wafa.ps/Rss
lb https://today.lorientlejour.com/rss
eg https://english.ahram.org.eg/UI/Front/Aarticlesrss.aspx
ir https://www.tehrantimes.com/rss
ir https://en.mehrnews.com/rss
iq https://www.rudaw.net/rss
pk https://www.dawn.com/feeds/home
pk https://tribune.com.pk/feed/home
in https://www.thehindu.com/news/feeder/default.rss
in https://timesofindia.indiatimes.com/rssfeedstopstories.cms
in https://indianexpress.com/feed/
in https://feeds.feedburner.com/ndtvnews-top-stories
bd https://www.thedailystar.net/frontpage/rss.xml
bd https://www.prothomalo.com/feed/
np https://kathmandupost.com/rss
lk https://www.newsfirst.lk/feed
cn http://www.chinadaily.com.cn/rss/world_rss.xml
hk https://hongkongfp.com/feed/
hk https://www.scmp.com/rss/91/feed
tw https://www.taipeitimes.com/xml/index.rss
jp https://www3.nhk.or.jp/rss/news/cat0.xml
jp https://www.japantimes.co.jp/feed/topstories/
jp https://japantoday.com/feed
kr https://en.yna.co.kr/RSS/news.xml
sg https://www.channelnewsasia.com/api/v1/rss-outbound-feed?_format=xml
my https://www.malaymail.com/feed/rss/malaysia
id https://www.antaranews.com/rss/terkini.xml
id https://en.antaranews.com/rss/news.xml
ph https://www.inquirer.net/fullfeed
th https://www.bangkokpost.com/rss/data/topstories.xml
vn https://e.vnexpress.net/rss/news.rss
kz https://astanatimes.com/feed/
uz https://www.gazeta.uz/en/rss/
za https://www.dailymaverick.co.za/dmrss/
za https://feeds.news24.com/articles/news24/TopStories/rss
ng https://www.premiumtimesng.com/feed
ng https://guardian.ng/feed/
ke https://www.the-star.co.ke/rss
gh https://www.myjoyonline.com/feed/
et https://addisstandard.com/feed/
ma https://www.moroccoworldnews.com/feed/
tn https://www.tap.info.tn/en/rss
sn https://www.seneweb.com/feed
br https://feeds.folha.uol.com.br/emcimadahora/rss091.xml
br https://g1.globo.com/rss/g1/
ar https://www.clarin.com/rss/lo-ultimo/
ar https://www.batimes.com.ar/feed
mx https://www.eluniversal.com.mx/arc/outboundfeeds/rss/?outputType=xml
mx https://mexiconewsdaily.com/feed/
cl https://www.latercera.com/arc/outboundfeeds/rss/?outputType=xml
co https://www.eltiempo.com/rss/colombia.xml
pe https://elcomercio.pe/arc/outboundfeeds/rss/?outputType=xml
ve https://efectococuyo.com/feed/
"""

_SPORT = """
tr - https://www.trthaber.com/spor_articles.rss
tr - https://www.ntv.com.tr/spor.rss
tr - https://www.aa.com.tr/tr/rss/default?cat=spor
tr - https://www.hurriyet.com.tr/rss/spor
tr - https://www.sabah.com.tr/rss/spor.xml
tr - https://www.fotomac.com.tr/rss/anasayfa.xml
tr - https://www.haberturk.com/rss/spor.xml
tr - https://www.milliyet.com.tr/rss/rssnew/sporrss.xml
tr - https://www.cumhuriyet.com.tr/rss/spor.xml
tr motorsport https://tr.motorsport.com/rss/f1/news/
gb - https://www.theguardian.com/sport/rss
gb football https://www.theguardian.com/football/rss
gb football https://www.theguardian.com/football/transfer-window/rss
gb swimming https://www.theguardian.com/sport/swimming/rss
gb tennis https://www.theguardian.com/sport/tennis/rss
gb athletics https://www.theguardian.com/sport/athletics/rss
gb cycling https://www.theguardian.com/sport/cycling/rss
gb combat https://www.theguardian.com/sport/boxing/rss
gb football https://feeds.bbci.co.uk/sport/football/rss.xml
gb basketball https://feeds.bbci.co.uk/sport/basketball/rss.xml
gb swimming https://feeds.bbci.co.uk/sport/swimming/rss.xml
gb tennis https://feeds.bbci.co.uk/sport/tennis/rss.xml
gb motorsport https://feeds.bbci.co.uk/sport/formula1/rss.xml
gb athletics https://feeds.bbci.co.uk/sport/athletics/rss.xml
gb - https://www.skysports.com/rss/12040
gb football https://www.skysports.com/rss/11095
gb motorsport https://www.motorsport.com/rss/f1/news/
us - https://www.espn.com/espn/rss/news
us football https://www.espn.com/espn/rss/soccer/news
us basketball https://www.espn.com/espn/rss/nba/news
us tennis https://www.espn.com/espn/rss/tennis/news
us - https://www.cbssports.com/rss/headlines/
us swimming https://swimswam.com/feed/
us swimming https://www.swimmingworldmagazine.com/news/feed/
us combat https://www.mmafighting.com/rss/current
gr basketball https://www.eurohoops.net/en/feed/
es - https://e00-marca.uecdn.es/rss/portada.xml
es - https://feeds.as.com/mrss-s/pages/as/site/as.com/portada
it - https://www.gazzetta.it/rss/home.xml
it volleyball https://www.volleyball.it/feed/
fr cycling https://www.cyclingnews.com/feeds.xml
de - https://newsfeed.kicker.de/news/aktuell
br - https://ge.globo.com/rss/ge/
"""

_FINANCE = """
tr https://www.trthaber.com/ekonomi_articles.rss
tr https://www.ntv.com.tr/ekonomi.rss
tr https://www.aa.com.tr/tr/rss/default?cat=ekonomi
tr https://www.hurriyet.com.tr/rss/ekonomi
tr https://www.sabah.com.tr/rss/ekonomi.xml
tr https://www.bloomberght.com/rss
tr https://www.haberturk.com/rss/ekonomi.xml
tr https://www.dunya.com/rss
tr https://www.ekonomim.com/rss
gb https://feeds.bbci.co.uk/news/business/rss.xml
gb https://www.theguardian.com/uk/business/rss
gb https://www.ft.com/rss/home
us https://www.cnbc.com/id/100003114/device/rss/rss.html
us https://feeds.a.dj.com/rss/RSSMarketsMain.xml
us https://feeds.content.dowjones.io/public/rss/mw_topstories
de https://rss.dw.com/rdf/rss-en-bus
in https://economictimes.indiatimes.com/rssfeedstopstories.cms
jp https://asia.nikkei.com/rss/feed/nar
"""


_STOCKS = """
tr https://tr.investing.com/rss/news_25.rss
tr https://www.borsagundem.com.tr/rss
tr https://www.paraanaliz.com/feed/
us https://www.investing.com/rss/news_25.rss
us https://finance.yahoo.com/news/rssindex
us https://www.nasdaq.com/feed/rssoutbound?category=Stocks
us https://seekingalpha.com/market_currents.xml
us https://www.cnbc.com/id/20910258/device/rss/rss.html
us https://www.cnbc.com/id/15839069/device/rss/rss.html
gb https://www.theguardian.com/business/stock-markets/rss
de https://www.finanzen.net/rss/news
fr https://www.boursier.com/rss/actualites
it https://www.milanofinanza.it/rss
es https://e00-expansion.uecdn.es/rss/mercados.xml
in https://www.livemint.com/rss/markets
in https://www.moneycontrol.com/rss/marketreports.xml
in https://economictimes.indiatimes.com/markets/rssfeeds/1977021501.cms
br https://www.infomoney.com.br/feed/
"""

_CRYPTO = """
tr https://tr.cointelegraph.com/rss
tr https://kriptokoin.com/feed/
tr https://koinbulteni.com/feed
tr https://coin-turk.com/feed
tr https://www.btchaber.com/feed/
tr https://uzmancoin.com/feed/
tr https://tr.beincrypto.com/feed/
us https://www.coindesk.com/arc/outboundfeeds/rss/
us https://cointelegraph.com/rss
us https://decrypt.co/feed
us https://www.theblock.co/rss.xml
us https://bitcoinmagazine.com/feed
us https://beincrypto.com/feed/
us https://cryptoslate.com/feed/
us https://www.newsbtc.com/feed/
us https://bitcoinist.com/feed/
gb https://www.theguardian.com/technology/cryptocurrencies/rss
ae https://u.today/rss
de https://www.btc-echo.de/feed/
fr https://cryptoast.fr/feed/
es https://www.criptonoticias.com/feed/
br https://portaldobitcoin.uol.com.br/feed/
jp https://coinpost.jp/?feed=rss2
"""


def feeds() -> Iterator[tuple[str, News]]:
    for line in _NEWS.split("\n"):
        if line:
            country, url = line.split(" ", 1)
            yield url, News(country, "news")
    for line in _SPORT.split("\n"):
        if line:
            country, sport, url = line.split(" ", 2)
            yield url, News(country, "sport", None if sport == "-" else sport)
    for section, listed in (("finance", _FINANCE), ("stocks", _STOCKS), ("crypto", _CRYPTO)):
        for line in listed.split("\n"):
            if line:
                country, url = line.split(" ", 1)
                yield url, News(country, section)
