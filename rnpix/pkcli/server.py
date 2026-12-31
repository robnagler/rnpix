"""local web server to search and view the archive

:copyright: Copyright (c) 2026 Robert Nagler.  All Rights Reserved.
:license: http://www.apache.org/licenses/LICENSE-2.0.html
"""

from pykern.pkcollections import PKDict
from pykern.pkdebug import pkdc, pkdlog, pkdp
import html
import http.server
import os.path
import pykern.pkio
import pykern.pkjson
import pykern.pkresource
import re
import rnpix.cache
import rnpix.common
import rnpix.database
import rnpix.ollama
import rnpix.render
import shutil
import subprocess
import urllib.parse

# More folders than an archive has
_ALL = 1 << 30

_CACHE_DIR = "~/.cache/rnpix/web"

_FIGURE_HTML = (
    '<figure><div class="tile"><img src="{large}" data-view="{view}" data-movie="{movie}"></div>'
    + "<figcaption>{caption}</figcaption></figure>\n"
)

# Folders in the results of a search
_LIMIT = 10

# Where launchd is told to send stderr
_LOG_FILE = "~/Library/Logs/rnpix-server.log"

# The end of the log, which has the latest errors
_LOG_BYTES = 1 << 16

# Opens at the end, where the latest errors are
_LOG_HTML = (
    '<!DOCTYPE html>\n<meta charset="utf-8">\n<title>rnpix log</title>\n'
    + "<pre>{}</pre>\n<script>scrollTo(0, document.body.scrollHeight)</script>\n"
)

_MIME = PKDict(gif="image/gif", jpeg="image/jpeg", jpg="image/jpeg", png="image/png")

_NAV_HTML = '<nav class="days"><span>{prev}</span><span>{next}</span></nav>\n'

_PLACEHOLDER_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" width="400" height="300" viewBox="0 0 4 3">'
    + '<rect width="4" height="3" fill="#404040"/>'
    + '<text x="2" y="1.7" font-size="0.5" text-anchor="middle" fill="#a3a3a3" '
    + 'font-family="sans-serif">{ext}</text></svg>'
)

# Thumbnails in a search result
_ROW = 10


def default_command(
    cache_dir=None,
    db_path=None,
    image_cache_mb=1024,
    log_file=_LOG_FILE,
    min_score=rnpix.database.MIN_SCORE,
    movie_cache_mb=1024,
    port=1625,
    save_dir="~/d",
):
    """Serve the archive indexed by `rnpix db build` on localhost

    Files in the caches which have not been used for the longest time are
    removed when a cache is over its limit.

    Args:
        cache_dir (str): converted images and movies [~/.cache/rnpix/web]
        db_path (str): database [$RNPIX_ROOT/rnpix.sqlite]
        image_cache_mb (int): limit for thumbnails and converted images [1024]
        log_file (str): shown by the page after an error [~/Library/Logs/rnpix-server.log]
        min_score (float): how close in meaning a caption must be [rnpix.database.MIN_SCORE]
        movie_cache_mb (int): limit for converted movies [1024]
        port (int): to listen on [1625]
        save_dir (str): reduced copies of photos saved from the page [~/d]
    """
    with rnpix.ollama.Server() as o:
        s = _server(
            cache_dir,
            db_path,
            float(min_score),
            o,
            int(port),
            int(image_cache_mb),
            int(movie_cache_mb),
            save_dir,
            log_file,
        )
        pkdlog("http://localhost:{}", s.server_port)
        s.serve_forever()


class _Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_GET(self):
        if not self._is_local():
            return self.send_error(403)
        u = urllib.parse.urlsplit(self.path)
        p = _parts(u.path)
        if p == [""]:
            return self._page("")
        if p == ["log"]:
            return self._log()
        if p == ["search"]:
            return self._search(urllib.parse.parse_qs(u.query).get("q", [""])[0])
        if p == ["suggest"]:
            return self._suggest(urllib.parse.parse_qs(u.query).get("q", [""])[0])
        if len(p) == 2 and p[0] == "day":
            return self._day(
                p[1], urllib.parse.parse_qs(u.query).get("q", [""])[0].strip()
            )
        if len(p) == 3 and p[0] in ("large", "thumb", "view"):
            return self._image(*p)
        self.send_error(404)

    def do_POST(self):
        # a web page elsewhere can post to this host, but not as this origin
        if not self._is_local() or self.headers.get(
            "Origin"
        ) != "http://" + self.headers.get("Host"):
            return self.send_error(403)
        p = _parts(urllib.parse.urlsplit(self.path).path)
        if len(p) == 3 and p[0] == "save":
            return self._save(*p[1:])
        self.send_error(404)

    def log_message(self, fmt, *args):
        pkdc(fmt % args)

    def _day(self, date, query):
        if not (r := rnpix.database.day(date, self.server.db_path)):
            return self.send_error(404)
        c = rnpix.database.neighbors(date, self.server.db_path)
        m = (query and self._matching_neighbors(date, query)) or c
        self._page(
            f'<h1 class="date">{html.escape(date)}</h1>\n'
            + _NAV_HTML.format(
                next=_nav_link(c.next, m.next, "{} &rarr;", "next"),
                prev=_nav_link(c.prev, m.prev, "&larr; {}", "prev"),
            )
            + '<div id="gallery">\n'
            + "".join(
                _FIGURE_HTML.format(
                    caption=html.escape(v.caption),
                    movie="1" if rnpix.common.MOVIE.search(v.name) else "",
                    large=_url("large", date, v.name),
                    view=_url("view", date, v.name),
                )
                for v in r
                if _exists(v)
            )
            + "</div>\n"
        )

    def _image(self, kind, date, name):
        if not (v := self._find(date, name)):
            return self.send_error(404)
        try:
            r = self._render(kind, date, v)
        except rnpix.render.Unavailable:
            return self._placeholder(v.name)
        self._reply_file(*r)

    def _find(self, date, name):
        """Only names in the database, so a request cannot reach other files"""
        for v in rnpix.database.day(date, self.server.db_path):
            if v.name == name and _exists(v):
                return v
        return None

    def _is_local(self):
        """A web page elsewhere may resolve its name to this host"""
        return self.headers.get("Host", "").rsplit(":", 1)[0] in (
            "127.0.0.1",
            "localhost",
        )

    def _log(self):
        if not os.path.isfile(self.server.log_file):
            return self.send_error(404)
        with open(self.server.log_file, "rb") as f:
            f.seek(max(os.path.getsize(self.server.log_file) - _LOG_BYTES, 0))
            # the first character may be cut
            t = f.read().decode(errors="replace")
        self._reply(
            _LOG_HTML.format(html.escape(t)).encode(), "text/html; charset=utf-8"
        )

    def _matching_dates(self, query):
        """All days a search finds, not only the first few shown"""
        if r := rnpix.database.dates([query], self.server.db_path):
            return r
        if self.server.ollama:
            return sorted(v.date for v in self._similar(query, limit=_ALL))
        return []

    def _matching_neighbors(self, date, query):
        """Days before and after date among those which match, or None"""
        d = self._matching_dates(query)
        if date not in d:
            return None
        i = d.index(date)
        return PKDict(
            next=d[i + 1] if i + 1 < len(d) else None,
            prev=d[i - 1] if i else None,
        )

    def _page(self, day):
        """The search box, followed by the images of a day"""
        self._reply(
            pykern.pkio.read_text(pykern.pkresource.filename("static/server.html"))
            .replace("<!--day-->", day)
            .encode(),
            "text/html; charset=utf-8",
        )

    def _placeholder(self, name):
        """Stands in for a file which cannot be converted"""
        self._reply(
            _PLACEHOLDER_SVG.format(
                ext=html.escape(os.path.splitext(name)[1][1:].lower())
            ).encode(),
            "image/svg+xml",
        )

    def _render(self, kind, date, image):
        """Path and type of the file to send, converting it if necessary"""

        def _cache(cache, src, ext, convert):
            d = cache.path(date, f"{image.name}.{kind}.{ext}")
            if not os.path.exists(d) or os.path.getmtime(d) < os.path.getmtime(src):
                convert(src, d)
                cache.trim(keep=d)
            cache.use(d)
            return d

        def _original(path):
            return path, _MIME[os.path.splitext(path)[1][1:].lower()]

        if kind in ("large", "thumb"):
            try:
                return (
                    _cache(
                        self.server.image_cache,
                        _source(image),
                        "jpg",
                        rnpix.render.gallery if kind == "large" else rnpix.render.thumb,
                    ),
                    "image/jpeg",
                )
            except rnpix.render.Unavailable:
                # what browsers show is better than nothing
                if rnpix.render.BROWSER_STILL.search(s := _source(image)):
                    return _original(s)
                raise
        s = os.path.join(image.day, image.name)
        if rnpix.common.MOVIE.search(image.name):
            if rnpix.render.BROWSER_MOVIE.search(image.name):
                return s, "video/mp4"
            return (
                _cache(self.server.movie_cache, s, "mp4", rnpix.render.movie),
                "video/mp4",
            )
        s = _shown(image)
        if rnpix.render.BROWSER_STILL.search(s):
            return _original(s)
        return (
            _cache(self.server.image_cache, s, "jpg", rnpix.render.still),
            "image/jpeg",
        )

    def _reply(self, content, mime):
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def _reply_file(self, path, mime):
        """Send file, or the range of it which the video element asks for"""
        z = os.path.getsize(path)
        a, b = 0, z - 1
        if m := re.fullmatch(r"bytes=(\d*)-(\d*)", self.headers.get("Range", "")):
            x, y = m.groups()
            if x:
                a = int(x)
                b = min(int(y), b) if y else b
            elif y:
                a = max(z - int(y), 0)
            if a > b:
                return self.send_error(416)
            self.send_response(206)
            self.send_header("Content-Range", f"bytes {a}-{b}/{z}")
        else:
            self.send_response(200)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(b - a + 1))
        self.end_headers()
        with open(path, "rb") as f:
            f.seek(a)
            n = b - a + 1
            while n > 0 and (c := f.read(min(n, shutil.COPY_BUFSIZE))):
                self.wfile.write(c)
                n -= len(c)

    def _save(self, date, name):
        """Write a reduced copy of a photo to the save directory"""
        if not (v := self._find(date, name)) or rnpix.common.MOVIE.search(name):
            return self.send_error(404)
        n = os.path.splitext(name)[0] + ".jpg"
        if not re.match(date.replace("-", r"\D?"), n):
            n = f"{date}_{n}"
        d = os.path.join(self.server.save_dir, n)
        try:
            rnpix.render.save(_shown(v), d)
        except (OSError, rnpix.render.Unavailable, subprocess.CalledProcessError) as e:
            pkdlog("unable to save path={} error={}", d, e)
            return self.send_error(500)
        self._reply(pykern.pkjson.dump_bytes(PKDict(path=d)), "application/json")

    def _search(self, query):
        def _row(result):
            r = [
                v.name
                for v in rnpix.database.day(result.date, self.server.db_path)
                if _exists(v)
            ]
            # best match first, so the row shows why the day was found
            if result.name in r:
                r.remove(result.name)
                r.insert(0, result.name)
            return PKDict(
                caption=result.caption,
                date=result.date,
                link="/day/" + result.date + "?q=" + urllib.parse.quote(query),
                thumbs=[_url("thumb", result.date, n) for n in r[:_ROW]],
            )

        r = rnpix.database.search([query], self.server.db_path, limit=_LIMIT)
        if not r and self.server.ollama:
            # words which no caption has, such as "festival" for "Mardi Gras"
            r = self._similar(query)
        self._reply(
            pykern.pkjson.dump_bytes([_row(v) for v in r]),
            "application/json",
        )

    def _suggest(self, query):
        # the last word is partly typed; the others limit which words can match
        m = re.search(r"\S*$", query)
        self._reply(
            pykern.pkjson.dump_bytes(
                rnpix.database.complete(
                    m.group(0),
                    self.server.db_path,
                    words=[query[: m.start()]],
                ),
            ),
            "application/json",
        )

    def _similar(self, query, limit=_LIMIT):
        d, w = rnpix.database.query_parts(query)
        # words in a caption must match as whole words, since the meaning of
        # one name is close to another's
        k, u = rnpix.database.split_words(w, self.server.db_path)
        # a date alone is not a meaning, so there is nothing to compare
        if not u or not rnpix.database.has_embeddings(self.server.db_path):
            return []
        f = None
        if k:
            f = rnpix.database.dates(k, self.server.db_path)
            if not f:
                return []
        try:
            v = self.server.ollama.embed([" ".join(u)], "query")[0]
        except (AssertionError, OSError) as e:
            pkdlog(
                "search by meaning needs ollama with {}: {}",
                rnpix.ollama.EMBED_MODEL,
                e,
            )
            return []
        return rnpix.database.similar(
            v,
            self.server.db_path,
            dates=d,
            limit=limit,
            days=f,
            min_score=self.server.min_score,
        )


def _exists(image):
    """index.txt may name files which are not there"""
    return bool(rnpix.common.KNOWN_EXT.search(image.name)) and os.path.isfile(
        os.path.join(image.day, image.name)
    )


def _nav_link(calendar, match, label, rel):
    """Link to the day which match gives, or calendar if the page has no search

    The script picks between the two when the search changes.
    """
    if not (calendar or match):
        return ""
    return (
        f'<a rel="{rel}"'
        + (f' href="/day/{match}"' if match else " hidden")
        + f' data-calendar="{calendar or ""}" data-match="{match or ""}">'
        + (label.format(match) if match else "")
        + "</a>"
    )


def _server(
    cache_dir,
    db_path,
    min_score,
    ollama,
    port,
    image_cache_mb=1024,
    movie_cache_mb=1024,
    save_dir="~/d",
    log_file=_LOG_FILE,
):
    # fail now, not on the first request, if there is no usable database
    rnpix.database.check(db_path)
    rv = http.server.ThreadingHTTPServer(("127.0.0.1", port), _Handler)
    c = os.path.expanduser(cache_dir or _CACHE_DIR)
    rv.image_cache = rnpix.cache.Cache(os.path.join(c, "image"), image_cache_mb << 20)
    rv.movie_cache = rnpix.cache.Cache(os.path.join(c, "movie"), movie_cache_mb << 20)
    rv.db_path = db_path
    rv.log_file = os.path.expanduser(log_file)
    rv.min_score = min_score
    rv.ollama = ollama
    rv.save_dir = os.path.expanduser(save_dir)
    return rv


def _parts(path):
    return [urllib.parse.unquote(x) for x in path.split("/")[1:]]


def _shown(image):
    """File of a photo which the page shows when it is opened"""
    p = os.path.join(image.day, image.name)
    if rnpix.render.BROWSER_STILL.search(image.name):
        return p
    return _source(image)


def _source(image):
    """A jpg of the same name, if there is one, is preferred"""
    j = os.path.join(image.day, re.sub(r"\w+$", "jpg", image.name))
    if os.path.exists(j):
        return j
    return os.path.join(image.day, image.name)


def _url(kind, date, name):
    return "/".join(("", kind, date, urllib.parse.quote(name)))
