"""sqlite search index of index.txt and meta.json

:copyright: Copyright (c) 2026 Robert Nagler.  All Rights Reserved.
:license: http://www.apache.org/licenses/LICENSE-2.0.html
"""

from pykern.pkcollections import PKDict
from pykern.pkdebug import pkdc, pkdlog, pkdp
import contextlib
import math
import os.path
import pykern.pkio
import re
import rnpix.common
import sqlite3
import urllib.parse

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

_PREFIX_MIN = 3

_SCHEMA = """
create table image(
    id integer primary key, day text, date text, name text, ext text,
    caption text, keywords text, rating integer, label text, latitude real,
    longitude real, camera text
);
create index image_day on image(day);
create index image_date on image(date);
create virtual table image_fts using fts5(
    caption, keywords, tokenize="unicode61"
);
"""


def build(dirs, db_path):
    """Replace the database with the days of dirs

    Args:
        dirs (list): roots to search
        db_path (str): database [$RNPIX_ROOT/rnpix.sqlite]
    """

    def _write(path):
        with contextlib.closing(sqlite3.connect(str(path))) as c:
            c.executescript(_SCHEMA)
            with c:
                i = 0
                for r in dirs:
                    for d in rnpix.common.day_dirs(pykern.pkio.py_path(r)):
                        _build_day(c, d)
                        i += 1
                        if not i % 100:
                            pkdlog("days={}", i)

    p = _path(db_path)
    pykern.pkio.mkdir_parent_only(p)
    # queries see the old database until the new one is complete
    pykern.pkio.atomic_write(p, writer=_write)


def day(date, db_path):
    """Images of a day in the order of index.txt

    Args:
        date (str): yyyy-mm-dd
        db_path (str): database

    Returns:
        list: PKDict(caption, day, name); empty if date is unknown
    """
    with _open(db_path) as c:
        return [
            PKDict(caption=x, day=d, name=n)
            for d, n, x in c.execute(
                "select day, name, caption from image where date = ? order by id",
                (date,),
            )
        ]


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
        words (list): strings of words or dates; words of 3 letters or more
            also match the start of longer words
        db_path (str): database
        camera (str): only images whose camera contains this
        km (float): distance for near [10]
        limit (int): folders [10]
        min_rating (int): only images rated at least this
        near (str): only images within km of "latitude,longitude"

    Returns:
        list: PKDict(caption, date, day, name) of the best image of each folder
    """
    t = [
        x
        for w in words
        for x in re.split(r"\W+", _expand(w))
        if x and x not in rnpix.common.STOP_WORDS
    ]
    with _open(db_path) as c:
        return list(
            _search(
                c,
                terms=[PKDict(fts=_fts(x), text=x) for x in t],
                facets=_facets(c, camera, float(km), min_rating, near),
                limit=int(limit),
            )
        )


def _build_day(cursor, day_dir):
    def _rows():
        m = rnpix.common.meta_read(day_dir)
        for n, v in rnpix.common.index_captions(day_dir).items():
            x = m.get(n, PKDict())
            yield PKDict(
                camera=x.get("camera"),
                caption=v or "",
                date=f"{day_dir.dirpath().basename}-{day_dir.basename}",
                day=str(day_dir),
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
            (i, _expand(r.caption), r.keywords),
        )


def _expand(text):
    """Lowercase with contractions spelled out, which is how words are indexed"""
    rv = text.lower().replace("\u2019", "'")
    for p, r in _CONTRACTIONS:
        rv = p.sub(r, rv)
    return rv


def _fts(word):
    """Word as the start of longer words only if long enough to be specific"""
    return f'"{word}"*' if len(word) >= _PREFIX_MIN else f'"{word}"'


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


def _search(cursor, terms, facets, limit):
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
        )

    def _days(sql, values):
        """Date and path of each day"""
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

    d = _days("image where true", ())
    for t in terms:
        d &= _term(t)
    for v, p in sorted(d, reverse=True)[:limit]:
        n, c = _best(p)
        yield PKDict(caption=c, date=v, day=p, name=n)
