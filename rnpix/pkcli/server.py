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
import rnpix.common
import rnpix.database
import rnpix.ollama
import rnpix.render
import shutil
import urllib.parse

_CACHE_DIR = "~/.cache/rnpix/web"

_FIGURE_HTML = (
    '<figure><img src="{thumb}" data-view="{view}" data-movie="{movie}">'
    + "<figcaption>{caption}</figcaption></figure>\n"
)

_MIME = PKDict(gif="image/gif", jpeg="image/jpeg", jpg="image/jpeg", png="image/png")

_NAV_HTML = '<nav class="days"><span>{prev}</span><span>{next}</span></nav>\n'

# Folders in the results of a search
_LIMIT = 10

# Thumbnails in a search result
_ROW = 10


def default_command(cache_dir=None, db_path=None, min_score=0.6, port=1625):
    """Serve the archive indexed by `rnpix db build` on localhost

    Args:
        cache_dir (str): converted images [~/.cache/rnpix/web]
        db_path (str): database [$RNPIX_ROOT/rnpix.sqlite]
        min_score (float): how close in meaning a caption must be [0.6]
        port (int): to listen on [1625]
    """
    with rnpix.ollama.Server() as o:
        s = _server(cache_dir, db_path, float(min_score), o, int(port))
        pkdlog("http://localhost:{}", s.server_port)
        s.serve_forever()


class _Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_GET(self):
        # a web page elsewhere must not read the archive through a name
        # which it resolves to this host
        if self.headers.get("Host", "").rsplit(":", 1)[0] not in (
            "127.0.0.1",
            "localhost",
        ):
            return self.send_error(403)
        u = urllib.parse.urlsplit(self.path)
        p = [urllib.parse.unquote(x) for x in u.path.split("/")[1:]]
        if p == [""]:
            return self._page("")
        if p == ["search"]:
            return self._search(urllib.parse.parse_qs(u.query).get("q", [""])[0])
        if p == ["suggest"]:
            return self._suggest(urllib.parse.parse_qs(u.query).get("q", [""])[0])
        if len(p) == 2 and p[0] == "day":
            return self._day(p[1])
        if len(p) == 3 and p[0] in ("thumb", "view"):
            return self._image(*p)
        self.send_error(404)

    def log_message(self, fmt, *args):
        pkdc(fmt % args)

    def _day(self, date):
        if not (r := rnpix.database.day(date, self.server.db_path)):
            return self.send_error(404)
        n = rnpix.database.neighbors(date, self.server.db_path)
        self._page(
            f'<h1 class="date">{html.escape(date)}</h1>\n'
            + _NAV_HTML.format(
                next=_nav_link(n.next, "{} &rarr;", "next"),
                prev=_nav_link(n.prev, "&larr; {}", "prev"),
            )
            + '<div id="gallery">\n'
            + "".join(
                _FIGURE_HTML.format(
                    caption=html.escape(v.caption),
                    movie="1" if rnpix.common.MOVIE.search(v.name) else "",
                    thumb=_url("thumb", date, v.name),
                    view=_url("view", date, v.name),
                )
                for v in r
                if _exists(v)
            )
            + "</div>\n"
        )

    def _image(self, kind, date, name):
        # only names in the database, so a request cannot reach other files
        for v in rnpix.database.day(date, self.server.db_path):
            if v.name == name and _exists(v):
                break
        else:
            return self.send_error(404)
        self._reply_file(*self._render(kind, date, v))

    def _page(self, day):
        """The search box, followed by the images of a day"""
        self._reply(
            pykern.pkio.read_text(pykern.pkresource.filename("static/server.html"))
            .replace("<!--day-->", day)
            .encode(),
            "text/html; charset=utf-8",
        )

    def _render(self, kind, date, image):
        """Path and type of the file to send, converting it if necessary"""

        def _cache(src, ext, convert):
            d = os.path.join(self.server.cache_dir, date, f"{image.name}.{kind}.{ext}")
            if not os.path.exists(d) or os.path.getmtime(d) < os.path.getmtime(src):
                convert(src, d)
            return d

        def _source():
            """A jpg of the same name, if there is one, is preferred"""
            j = os.path.join(image.day, re.sub(r"\w+$", "jpg", image.name))
            if os.path.exists(j):
                return j
            return os.path.join(image.day, image.name)

        if kind == "thumb":
            return _cache(_source(), "jpg", rnpix.render.thumb), "image/jpeg"
        s = os.path.join(image.day, image.name)
        if rnpix.common.MOVIE.search(image.name):
            if rnpix.render.BROWSER_MOVIE.search(image.name):
                return s, "video/mp4"
            return _cache(s, "mp4", rnpix.render.movie), "video/mp4"
        if not rnpix.render.BROWSER_STILL.search(image.name):
            s = _source()
        if rnpix.render.BROWSER_STILL.search(s):
            return s, _MIME[os.path.splitext(s)[1][1:].lower()]
        return _cache(s, "jpg", rnpix.render.still), "image/jpeg"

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

    def _similar(self, query):
        d, w = rnpix.database.query_parts(query)
        # a date alone is not a meaning, so there is nothing to compare
        if not w or not rnpix.database.has_embeddings(self.server.db_path):
            return []
        try:
            v = self.server.ollama.embed([" ".join(w)], "query")[0]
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
            limit=_LIMIT,
            min_score=self.server.min_score,
        )


def _exists(image):
    """index.txt may name files which are not there"""
    return bool(rnpix.common.KNOWN_EXT.search(image.name)) and os.path.isfile(
        os.path.join(image.day, image.name)
    )


def _nav_link(date, label, rel):
    if not date:
        return ""
    return f'<a rel="{rel}" href="/day/{date}">' + label.format(date) + "</a>"


def _server(cache_dir, db_path, min_score, ollama, port):
    # fail now, not on the first request, if there is no usable database
    rnpix.database.check(db_path)
    rv = http.server.ThreadingHTTPServer(("127.0.0.1", port), _Handler)
    rv.cache_dir = os.path.expanduser(cache_dir or _CACHE_DIR)
    rv.db_path = db_path
    rv.min_score = min_score
    rv.ollama = ollama
    return rv


def _url(kind, date, name):
    return "/".join(("", kind, date, urllib.parse.quote(name)))
