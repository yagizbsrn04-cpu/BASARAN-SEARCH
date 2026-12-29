# Indexing

The indexer copies stored pages from PostgreSQL to OpenSearch and leaves out duplicates.

```sh
novasearch index                 # run a worker, start as many as needed
novasearch index --until-idle    # stop when nothing is left
novasearch reindex               # rebuild without downtime
novasearch search water cycle    # look into the index with plain BM25
```

`novasearch search` is for inspection. The real ranking is Phase 4.

## Text analysis

OpenSearch (Lucene) keeps the inverted index with term and document frequencies. Each text is
indexed in two forms:

| Fields | Analysis | Finds |
| --- | --- | --- |
| `title`, `description`, `content`, `url_words` | Lower case, accents removed | Exact words and names in any language, `turkce` for "Türkçe" |
| `stemmed.<language>.*` | Stemmer and stop words of the page's language | "indexed" for "indexing", "kitap" for "kitapları" |

Stemming covers English, Turkish, German, French and Spanish. Pages in other languages use the first
form only. Chinese, Japanese and Thai are split without a dictionary, so their results are poor.

The language comes from frequent words in the text, and from `<html lang>` if those give no clear
answer. Many sites declare the wrong language.

## Duplicates

Of several copies of a page, one is indexed and the others point to it (`duplicate_of`).

1. **Canonical**: a page that names another as its canonical defers to it, if at least half of their
   content agrees. Many sites name their home page on every page, and that must not hide them.
2. **Exact copies**: equal SHA-256 of the text. For texts under 100 words the titles must agree too.
3. **Near copies** of 100 words or more: MinHash finds candidates, then the texts are compared. They
   are copies if they share 90% of their three-word sequences.

When the indexed copy changes or disappears, the others are examined again and one takes its place.

## How the two stores stay equal

- Every change to a document raises `version`. A row counts as indexed only after OpenSearch has
  confirmed that version, so a crash repeats work but loses none.
- The version goes along with every write, and OpenSearch refuses older ones.
- Several indexers share the work, because each skips rows that another has locked.
- If OpenSearch is down, the indexer waits and tries again. If its index is lost, it rebuilds it.
- A document that OpenSearch can never accept is logged and skipped, so it cannot block the rest. Watch
  `novasearch_index_operations_total{outcome="rejected"}`.

## Rebuilding

A rebuild fills a new index while searches use the old one, then moves the alias
in one step. Changes from that time are queued again. It starts by itself when the schema in the code
differs from the index, because the name of an index contains a fingerprint of its schema.

It needs disk space for two indexes.

## Images

The crawler stores up to 20 images per page with their words: the `alt` text and the caption. The
preview image of a page (`og:image`) gets the title of the page. Images without words, small ones,
logos and addresses without encryption are left out. Only addresses are stored, never the files.

In the index, images are nested documents, so each one is judged by its own words. A page gives at
most three to a result list.

A focused index cannot have a picture of everything. `/api/v1/images` therefore also asks Wikipedia in
the visitor's language, and Wikimedia Commons, and mixes the three lists. Answers are kept in Redis
for a day. Without these sites, the images of our own index remain.

- **Privacy.** Wikimedia receives the words of an image search, but not the address of the visitor. The
  browser loads the images from their own sites, which see its address but not the search.
- **Unsuitable images.** Commons files in categories for nudity or sex are left out. Such a filter
  misses some.
- **Rights.** Most images on the web are protected. The site shows author and license where Commons
  names them, and always links to the page.
