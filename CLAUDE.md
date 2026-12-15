# rnpix

Goal: better indexing, including keywords, and a local server.

## Constraint

The existing static mode must keep working: `rnpix generate` (per-day
`index.html` and `200/` thumbnails), `rnpix indexer` (`rnpix-index.js`), and
the JavaScript search. All new work is additive.

## Search

- A bare `2006`, `200611`, or `20061102` finds all images from that year,
  month, or day, as the JavaScript search does now. Syntax such as `date:2006`
  may come later.
- Results update as you type.
- Each result is a day folder, showing the caption which best matches the
  query and a row of thumbnails of up to 10 of its images, best match first.
  The first 10 matches are shown, most recent first.
- Clicking a result goes to the folder, not the image, because `index.txt` is
  not always exact about which image a caption describes. Do not require
  existing `index.txt` files to be edited to make them exact.

## Viewing

Clicking any image must work, including heic and movies. It is broken now:
the day pages set the `img` src to the original file, which browsers cannot
show for these types. Fix this in `rnpix generate` and do the same in the
server.

## Plan

One PR per step, in this order.

1. Metadata and keywords (issue #18)
   - A new command writes a per-day `meta.json`, with one entry for each image
     named in `index.txt`, listing the files it was read from, and holding
     exif data (rating, lens focal length, camera, date, location, etc.) and
     keywords. The date is what the year, month, and day searches match.
     `index.txt` is not changed.
   - Keywords come from sending a day's captions to Claude (`haiku`), which
     returns general terms, e.g. "bird" for "A brown pelican flying past a
     motorboat". `--model qwen3:8b` uses a local Ollama model instead, which is
     much slower.
   - Exif data is refreshed when an image changes. Keywords are regenerated
     only when the caption changes.
   - `indexer` merges the keywords into the words in `rnpix-index.js`, so the
     JavaScript needs no changes.

2. SQLite index (issue #14)
   - A new command builds an FTS5 database from `index.txt` and `meta.json`.
   - Only days which changed are rebuilt.

3. Local server (issue #16)
   - `rnpix server` searches the database and renders thumbnails on demand,
     with a cache outside the archive.
   - It neither needs nor deletes `200/` or `index.html`. This drops the part
     of #16 which removes them.

4. Search matching (issue #25)
   - Contractions are expanded and small words ignored. Words match whole
     words only, with no stemming. A partly typed word is not searched; the
     search box suggests words which complete it.
   - `meta.json` also gets an embedding of each caption from a local Ollama
     model (`nomic-embed-text`), so that search can match by meaning. It keeps
     `keywords`, because the static `index.html` search needs them until it is
     converted to the new style.
