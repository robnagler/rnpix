"""sqlite search index of index.txt and meta.json

:copyright: Copyright (c) 2026 Robert Nagler.  All Rights Reserved.
:license: http://www.apache.org/licenses/LICENSE-2.0.html
"""

from pykern.pkcollections import PKDict
from pykern.pkdebug import pkdc, pkdlog, pkdp
import contextlib
import numpy
import math
import os.path
import pykern.pkio
import re
import rnpix.common
import sqlite3
import threading
import unicodedata
import urllib.parse

MIN_SCORE = 0.7

_DATE_TERM_RE = re.compile(r"^(?:19|20|18)\d\d(?:\d\d){0,2}$")

# Applied in order. "n't" is not "not" for "can't", "won't", and "shan't"
_CONTRACTIONS = tuple(
    (re.compile(p), r)
    for p, r in (
        (r"\bcan't\b", "cannot"),
        (r"\bwon't\b", "will not"),
        (r"\bshan't\b", "shall not"),
        (r"n't\b", " not"),
        (r"'re\b", " are"),
        (r"'ve\b", " have"),
        (r"'ll\b", " will"),
        (r"'d\b", " would"),
        (r"'m\b", " am"),
        # is or possessive, so no word
        (r"'s\b", ""),
    )
)

_DAYS = "select date from image union select date from bare_day"

_JPG = re.compile(r"\.jpe?g$", flags=re.IGNORECASE)

_LOCK = threading.Lock()

_VECTORS = PKDict()

_SCHEMA = """
create table image(
    id integer primary key, day text, date text, name text, ext text,
    caption text, keywords text, rating integer, label text, latitude real,
    longitude real, camera text, embedding blob
);
create index image_day on image(day);
create index image_date on image(date);
create virtual table image_fts using fts5(
    caption, keywords, tokenize="unicode61"
);
create virtual table image_vocab using fts5vocab(image_fts, "instance");
create table bare_day(date text primary key, day text);
"""


def build(dirs, db_path):
    """Replace the database with the days of dirs

    Args:
        dirs (list): roots to search
        db_path (str): database [$RNPIX_ROOT/rnpix.sqlite]

    Days are stored relative to the folder of the database, if they are in it,
    so the archive and database can be moved together.
    """

    def _write(path):
        with contextlib.closing(sqlite3.connect(str(path))) as c:
            c.executescript(_SCHEMA)
            with c:
                i = 0
                for r in dirs:
                    for d in rnpix.common.day_dirs(pykern.pkio.py_path(r)):
                        _build_day(c, d, base)
                        i += 1
                        if not i % 100:
                            pkdlog("days={}", i)
                    for d in rnpix.common.day_dirs(pykern.pkio.py_path(r), bare=True):
                        if _bare_images(d):
                            c.execute(
                                "insert or ignore into bare_day values (?, ?)",
                                (_date(d), _relative(d, base)),
                            )

    p = _path(db_path)
    base = p.dirpath()
    pykern.pkio.mkdir_parent_only(p)
    # queries see the old database until the new one is complete
    pykern.pkio.atomic_write(p, writer=_write)


def dates(words, db_path):
    """Dates of all the day folders matching all words

    Args:
        words (list): strings of whole words or dates
        db_path (str): database

    Returns:
        list: yyyy-mm-dd of the days, oldest first
    """
    with _open(db_path) as c:
        return sorted(
            {
                v
                for v, _ in _matching(
                    c, _terms(words), _facets(c, None, 10.0, None, None)
                )
            }
        )


def day(date, db_path):
    """Images of a day in the order of index.txt

    A day without an index.txt has its images in file order and no captions.

    Args:
        date (str): yyyy-mm-dd
        db_path (str): database

    Returns:
        list: PKDict(caption, day, name); empty if date is unknown
    """
    with _open(db_path) as c:
        if rv := [
            PKDict(caption=x, day=_absolute(db_path, d), name=n)
            for d, n, x in c.execute(
                "select day, name, caption from image where date = ? order by id",
                (date,),
            )
        ]:
            return rv
        if not (
            r := c.execute(
                "select day from bare_day where date = ?", (date,)
            ).fetchone()
        ):
            return []
    return [
        PKDict(caption="", day=_absolute(db_path, r[0]), name=n)
        for n in _bare_images(pykern.pkio.py_path(_absolute(db_path, r[0])))
    ]


def similar(vector, db_path, limit=10, min_score=MIN_SCORE, dates=(), days=None):
    """Day folders with a caption close in meaning, most recent first

    Args:
        vector (list): of floats of length 1, from `rnpix.ollama.Server.embed`
        db_path (str): database
        limit (int): folders [10]
        min_score (float): cosine of the closest caption of a folder [MIN_SCORE]
        dates (iterable): years, months, or days, which the folder must be in
        days (iterable): yyyy-mm-dd folders which may match, or None for all

    Returns:
        list: PKDict(caption, date, day, name) of the closest image of each folder
    """
    m = _vectors(db_path)
    if not len(m.rows):
        return []
    s = m.matrix @ numpy.array(vector, dtype="float32")
    rv = PKDict()
    f = None if days is None else set(days)
    for i in numpy.nonzero(s >= min_score)[0]:
        r = m.rows[i]
        if (
            (f is None or r.date in f)
            and all(r.date.replace("-", "").startswith(d) for d in dates)
            and (r.date not in rv or s[i] > rv[r.date].score)
        ):
            rv[r.date] = PKDict(r, score=float(s[i]))
    return [rv[d] for d in sorted(rv, reverse=True)[:limit]]


def check(db_path):
    """Raise if the database was not made by this version of `build`"""
    with _open(db_path) as c:
        t = {r[0] for r in c.execute("select name from sqlite_master")}
        e = {r[1] for r in c.execute("pragma table_info(image)")}
    if not {"bare_day", "image_vocab"} <= t or "embedding" not in e:
        raise AssertionError(
            f"database={_path(db_path)} is from an older version; run rnpix db build"
        )


def complete(prefix, db_path, words=(), limit=10):
    """Words which start a partly typed word, in the folders the other words find

    Args:
        prefix (str): start of a word
        db_path (str): database
        words (list): words already typed, which every folder must match
        limit (int): words [10]

    Returns:
        list: words, in the most folders first
    """
    p = _fold(_expand(prefix).strip())
    if not p or re.search(r"\W", p):
        return []
    with _open(db_path) as c:
        j = ""
        if t := _terms(words):
            # temp tables are allowed in a read only database
            c.execute("create temp table matching(day text primary key)")
            c.executemany(
                "insert into matching values (?)",
                [(x[1],) for x in _matching(c, t, _facets(c, None, 10.0, None, None))],
            )
            j = "join matching on matching.day = image.day"
        return [
            r[0]
            for r in c.execute(
                f"""select term from image_vocab join image on image.id = doc {j}
                where term > ? and term < ? and term != ?
                group by term order by count(distinct image.day) desc, term
                limit ?""",
                (p, p + "\U0010ffff", p, limit),
            )
        ]


def has_embeddings(db_path):
    return bool(_vectors(db_path).rows)


def neighbors(date, db_path):
    """Days before and after date which have images, with or without an index.txt

    Args:
        date (str): yyyy-mm-dd
        db_path (str): database

    Returns:
        PKDict: next and prev dates, each None if there is no such day
    """
    with _open(db_path) as c:
        return PKDict(
            next=c.execute(
                f"select min(date) from ({_DAYS}) where date > ?", (date,)
            ).fetchone()[0],
            prev=c.execute(
                f"select max(date) from ({_DAYS}) where date < ?", (date,)
            ).fetchone()[0],
        )


def query_parts(query):
    """Split a query into the dates which filter and the words which are searched

    Args:
        query (str): what was typed

    Returns:
        tuple: list of years, months, and days; list of other words
    """
    t = _terms([query])
    return (
        [x.text for x in t if _DATE_TERM_RE.search(x.text)],
        [x.text for x in t if not _DATE_TERM_RE.search(x.text)],
    )


def split_words(words, db_path):
    """Separate the words which some caption has from those which none has

    Args:
        words (list): strings of whole words
        db_path (str): database

    Returns:
        tuple: list of words in a caption; list of words in none
    """
    known = []
    unknown = []
    with _open(db_path) as c:
        for t in _terms(words):
            if c.execute(
                "select 1 from image_vocab where term = ?", (_fold(t.text),)
            ).fetchone():
                known.append(t.text)
            else:
                unknown.append(t.text)
    return known, unknown


def search(
    words,
    db_path,
    camera=None,
    km=10,
    limit=10,
    min_rating=None,
    near=None,
):
    """Day folders matching all words, most recent first

    Args:
        words (list): strings of whole words or dates
        db_path (str): database
        camera (str): only images whose camera contains this
        km (float): distance for near [10]
        limit (int): folders [10]
        min_rating (int): only images rated at least this
        near (str): only images within km of "latitude,longitude"

    Returns:
        list: PKDict(caption, date, day, name) of the best image of each folder
    """
    with _open(db_path) as c:
        return list(
            _search(
                c,
                terms=_terms(words),
                facets=_facets(c, camera, float(km), min_rating, near),
                limit=int(limit),
                base=_path(db_path).dirpath(),
            )
        )


def _absolute(db_path, day):
    """Day as stored, which is relative to the folder of the database if it is in it"""
    return os.path.join(_path(db_path).dirpath(), day)


def _bare_images(day_dir):
    """Names of the images of a day which has no index.txt

    There is one name for each shot, a jpg if there is one, because
    the files of a shot share a basename.

    Args:
        day_dir (py.path): day directory

    Returns:
        list: names in the order of the first file of each shot
    """
    rv = PKDict()
    for f in pykern.pkio.sorted_glob(day_dir.join("*")):
        if not (f.check(file=True) and rnpix.common.KNOWN_EXT.search(f.basename)):
            continue
        if f.purebasename not in rv or (
            _JPG.search(f.basename) and not _JPG.search(rv[f.purebasename])
        ):
            rv[f.purebasename] = f.basename
    return list(rv.values())


def _build_day(cursor, day_dir, base):
    def _jpg(name):
        b, e = os.path.splitext(name)
        if e[1:].lower() in rnpix.common.NEED_JPG_EXT:
            for j in pykern.pkio.sorted_glob(day_dir.join(b + ".*")):
                if _JPG.search(j.basename):
                    return j.basename
        return name

    def _rows():
        m = rnpix.common.meta_read(day_dir)
        seen = set()
        for i, v in rnpix.common.index_captions(day_dir).items():
            x = m.get(i, PKDict())
            n = _jpg(i)
            if n in seen:
                continue
            seen.add(n)
            yield PKDict(
                camera=x.get("camera"),
                caption=v or "",
                date=_date(day_dir),
                day=_relative(day_dir, base),
                # an embedding describes the caption it was made from
                embedding=(
                    rnpix.common.embedding_blob(x.embedding)
                    if "embedding" in x and x.get("caption") == v
                    else None
                ),
                ext=os.path.splitext(n)[1][1:].lower(),
                keywords=" ".join(x.get("keywords", []) + x.get("subjects", [])),
                label=x.get("label"),
                latitude=x.get("latitude"),
                longitude=x.get("longitude"),
                name=n,
                rating=x.get("rating"),
            )

    for r in _rows():
        i = cursor.execute(
            f"insert into image({','.join(r)}) values ({','.join('?' * len(r))})",
            tuple(r.values()),
        ).lastrowid
        cursor.execute(
            "insert into image_fts(rowid, caption, keywords) values (?, ?, ?)",
            (i, _expand(r.caption), _expand(r.keywords)),
        )


def _date(day_dir):
    return f"{day_dir.dirpath().basename}-{day_dir.basename}"


def _expand(text):
    """Lowercase with contractions spelled out, which is how words are indexed"""
    rv = text.lower().replace("\u2019", "'")
    for p, r in _CONTRACTIONS:
        rv = p.sub(r, rv)
    return rv


def _fold(text):
    """Without accents, which is how the tokenizer indexes words"""
    return "".join(
        c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c)
    )


def _fts(word):
    return f'"{word}"'


def _facets(cursor, camera, km, min_rating, near):
    """SQL conditions on image, which are true if there are no facets"""

    def _distance(latitude, longitude, to_latitude, to_longitude):
        if latitude is None or longitude is None:
            return None
        a, b, x, y = map(math.radians, (latitude, longitude, to_latitude, to_longitude))
        # haversine on a sphere of the mean radius of the earth
        return (
            2
            * 6371
            * math.asin(
                math.sqrt(
                    math.sin((x - a) / 2) ** 2
                    + math.cos(a) * math.cos(x) * math.sin((y - b) / 2) ** 2
                )
            )
        )

    rv = PKDict(args=[], sql=["true"])
    if camera:
        rv.sql.append("instr(lower(image.camera), ?)")
        rv.args.append(camera.lower())
    if min_rating is not None:
        rv.sql.append("image.rating >= ?")
        rv.args.append(int(min_rating))
    if near:
        cursor.create_function("distance", 4, _distance, deterministic=True)
        rv.sql.append("distance(image.latitude, image.longitude, ?, ?) <= ?")
        rv.args.extend([*map(float, near.split(",")), km])
    rv.sql = " and ".join(rv.sql)
    return rv


@contextlib.contextmanager
def _open(db_path):
    # read only, so that a missing database is an error instead of being created
    with contextlib.closing(
        sqlite3.connect(
            f"file:{urllib.parse.quote(str(_path(db_path)))}?mode=ro", uri=True
        )
    ) as c:
        yield c


def _path(db_path):
    if db_path:
        return pykern.pkio.py_path(db_path)
    return rnpix.common.root().join("rnpix.sqlite")


def _relative(day_dir, base):
    return day_dir.relto(base) or str(day_dir)


def _terms(words):
    return [
        PKDict(fts=_fts(x), text=x)
        for w in words
        for x in re.split(r"\W+", _expand(w))
        if x and x not in rnpix.common.STOP_WORDS
    ]


def _vectors(db_path):
    """Embeddings of the database, read again only when the database changes"""
    p = _path(db_path)
    k = (str(p), p.mtime())
    # requests are in threads, so one loads the matrix and the rest wait for it
    with _LOCK:
        if (rv := _VECTORS.get(k)) is None:
            with _open(db_path) as c:
                r = c.execute(
                    """select date, day, name, caption, embedding from image
                    where embedding is not null"""
                ).fetchall()
            rv = PKDict(
                matrix=(
                    numpy.vstack(
                        [numpy.frombuffer(v[4], dtype="<f2") for v in r]
                    ).astype("float32")
                    if r
                    else None
                ),
                rows=[
                    PKDict(
                        caption=v[3],
                        date=v[0],
                        day=_absolute(db_path, v[1]),
                        name=v[2],
                    )
                    for v in r
                ],
            )
            # only the latest database is of use
            _VECTORS.clear()
            _VECTORS[k] = rv
    return rv


def _matching(cursor, terms, facets):
    """Date and path of each day which has every term"""

    def _bare():
        """Days without an index.txt, which only date terms can find"""
        if (
            not terms
            or facets.sql != "true"
            or not all(_DATE_TERM_RE.search(t.text) for t in terms)
        ):
            return set()
        return set(
            cursor.execute(
                "select date, day from bare_day where "
                + " and ".join(["replace(date, '-', '') like ?"] * len(terms)),
                [t.text + "%" for t in terms],
            )
        )

    def _days(sql, values):
        return set(
            cursor.execute(
                f"select distinct image.date, image.day from {sql} and {facets.sql}",
                (*values, *facets.args),
            )
        )

    def _term(term):
        rv = _days(
            """image_fts join image on image.id = image_fts.rowid
            where image_fts match ?""",
            (term.fts,),
        )
        if _DATE_TERM_RE.search(term.text):
            rv |= _days(
                "image where replace(image.date, '-', '') like ?", (term.text + "%",)
            )
        return rv

    rv = _days("image where true", ())
    for t in terms:
        rv &= _term(t)
    return rv | _bare()


def _search(cursor, terms, facets, limit, base):
    def _best(day):
        """Image matching the most terms, else the first of the day"""
        r = None
        if terms:
            r = cursor.execute(
                f"""select image.name, image.caption from image_fts
                join image on image.id = image_fts.rowid
                where image_fts match ? and image.day = ? and {facets.sql}
                order by bm25(image_fts), image.id limit 1""",
                (" OR ".join(t.fts for t in terms), day, *facets.args),
            ).fetchone()
        return (
            r
            or cursor.execute(
                f"""select name, caption from image
                where day = ? and {facets.sql} order by id limit 1""",
                (day, *facets.args),
            ).fetchone()
            or (
                (_bare_images(pykern.pkio.py_path(os.path.join(base, day))) or [""])[0],
                "",
            )
        )

    d = _matching(cursor, terms, facets)
    for v, p in sorted(d, reverse=True)[:limit]:
        n, c = _best(p)
        yield PKDict(caption=c, date=v, day=os.path.join(base, p), name=n)
