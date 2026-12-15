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
create table if not exists day(
    path text primary key, date text, index_mtime real, meta_mtime real
);
create table if not exists image(
    id integer primary key, day text, name text, ext text, caption text,
    keywords text, rating integer, label text, latitude real, longitude real,
    camera text
);
create index if not exists image_day on image(day);
create virtual table if not exists image_fts using fts5(
    caption, keywords, tokenize="porter unicode61"
);
"""


def build(*dirs, db_path=None):
    """Update the database with days which changed

    Args:
        dirs (str): roots to search [.]
        db_path (str): database [~/.cache/rnpix/index.sqlite]
    """
    with _open(db_path) as c:
        for r in [pykern.pkio.py_path(d) for d in dirs or ["."]]:
            s = set()
            for d in rnpix.common.day_dirs(r):
                s.add(str(d))
                with c:
                    _build_day(c, d, f"{d.dirpath().basename}-{d.basename}")
                if not len(s) % 100:
                    pkdlog("days={}", len(s))
            with c:
                for (p,) in c.execute("select path from day").fetchall():
                    if p not in s and pykern.pkio.py_path(p).relto(r):
                        _delete_day(c, p)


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
    with _open(db_path) as c:
        return "\n".join(
            f"{v.date} {v.name}: {v.caption}"
            for v in _search(
                c,
                terms=[t for w in words for t in re.split(r"\W+", w.lower()) if t],
                facets=_facets(c, camera, float(km), min_rating, near),
                limit=int(limit),
            )
        )


def _build_day(cursor, day_dir, date):
    def _mtime(name):
        p = day_dir.join(name)
        return p.mtime() if p.exists() else None

    def _rows():
        m = rnpix.common.meta_read(day_dir)
        for n, v in rnpix.common.index_captions(day_dir).items():
            x = m.get(n, PKDict())
            yield PKDict(
                camera=x.get("camera"),
                caption=v or "",
                day=str(day_dir),
                ext=os.path.splitext(n)[1][1:].lower(),
                keywords=" ".join(x.get("keywords", []) + x.get("subjects", [])),
                label=x.get("label"),
                latitude=x.get("latitude"),
                longitude=x.get("longitude"),
                name=n,
                rating=x.get("rating"),
            )

    s = (_mtime("index.txt"), _mtime(rnpix.common.META_FILE))
    if (
        s
        == cursor.execute(
            "select index_mtime, meta_mtime from day where path = ?", (str(day_dir),)
        ).fetchone()
    ):
        return
    _delete_day(cursor, str(day_dir))
    cursor.execute("insert into day values (?, ?, ?, ?)", (str(day_dir), date, *s))
    for r in _rows():
        i = cursor.execute(
            f"insert into image({','.join(r)}) values ({','.join('?' * len(r))})",
            tuple(r.values()),
        ).lastrowid
        cursor.execute(
            "insert into image_fts(rowid, caption, keywords) values (?, ?, ?)",
            (i, r.caption, r.keywords),
        )


def _delete_day(cursor, path):
    cursor.execute(
        "delete from image_fts where rowid in (select id from image where day = ?)",
        (path,),
    )
    cursor.execute("delete from image where day = ?", (path,))
    cursor.execute("delete from day where path = ?", (path,))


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
    p = pykern.pkio.py_path(os.path.expanduser(db_path or _DB_PATH))
    pykern.pkio.mkdir_parent_only(p)
    with contextlib.closing(sqlite3.connect(str(p))) as c:
        c.executescript(_SCHEMA)
        yield c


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
        return set(
            r[0]
            for r in cursor.execute(
                f"select distinct image.day from {sql} and {facets.sql}",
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
                """image join day on day.path = image.day
                where replace(day.date, '-', '') like ?""",
                (term + "%",),
            )
        return rv

    d = _days("image where true", ())
    for t in terms:
        d &= _term(t)
    for p, v in sorted(
        (
            (p, cursor.execute("select date from day where path = ?", (p,)).fetchone())
            for p in d
        ),
        key=lambda x: (x[1], x[0]),
        reverse=True,
    )[:limit]:
        n, c = _best(p)
        yield PKDict(caption=c, date=v[0], day=p, name=n)
