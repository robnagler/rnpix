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

_DATE_TERM_RE = re.compile(r"^(?:19|20|18)\d\d(?:\d\d){0,2}$")

# Outside the archive, so that Dropbox does not sync a database being written
_DB_PATH = "~/.cache/rnpix/index.sqlite"

_SCHEMA = """
create table image(
    id integer primary key, day text, date text, name text, ext text,
    caption text, keywords text, rating integer, label text, latitude real,
    longitude real, camera text
);
create index image_day on image(day);
create virtual table image_fts using fts5(
    caption, keywords, tokenize="porter unicode61"
);
"""


def build(*dirs, db_path=None):
    """Replace the database with the days of dirs

    Args:
        dirs (str): roots to search [.]
        db_path (str): database [~/.cache/rnpix/index.sqlite]
    """

    def _write(path):
        with contextlib.closing(sqlite3.connect(str(path))) as c:
            c.executescript(_SCHEMA)
            with c:
                i = 0
                for r in dirs or ["."]:
                    for d in rnpix.common.day_dirs(pykern.pkio.py_path(r)):
                        _build_day(c, d)
                        i += 1
                        if not i % 100:
                            pkdlog("days={}", i)

    p = _path(db_path)
    pykern.pkio.mkdir_parent_only(p)
    # queries see the old database until the new one is complete
    pykern.pkio.atomic_write(p, writer=_write)


def query(
    *words, camera=None, db_path=None, km=10, limit=10, min_rating=None, near=None
):
    """Find day folders matching all words, most recent first

    A word which is a year, month, or day (2006, 200611, 20061102) matches
    the date of the folder.

    Args:
        words (str): each must be in some caption or keyword of the folder
        camera (str): only images whose camera contains this
        db_path (str): database [~/.cache/rnpix/index.sqlite]
        km (float): distance for near [10]
        limit (int): folders to show [10]
        min_rating (int): only images rated at least this
        near (str): only images within km of "latitude,longitude"

    Returns:
        str: one line for each folder, with its best matching image and caption
    """
    with contextlib.closing(sqlite3.connect(str(_path(db_path)))) as c:
        return "\n".join(
            f"{v.date} {v.name}: {v.caption}"
            for v in _search(
                c,
                terms=[t for w in words for t in re.split(r"\W+", w.lower()) if t],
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
            (i, r.caption, r.keywords),
        )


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


def _path(db_path):
    return pykern.pkio.py_path(os.path.expanduser(db_path or _DB_PATH))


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
                (" OR ".join(f'"{t}"' for t in terms), day, *facets.args),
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
            (f'"{term}"',),
        )
        if _DATE_TERM_RE.search(term):
            rv |= _days(
                "image where replace(image.date, '-', '') like ?", (term + "%",)
            )
        return rv

    d = _days("image where true", ())
    for t in terms:
        d &= _term(t)
    for v, p in sorted(d, reverse=True)[:limit]:
        n, c = _best(p)
        yield PKDict(caption=c, date=v, day=p, name=n)
