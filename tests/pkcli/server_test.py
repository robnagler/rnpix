"""test server

:copyright: Copyright (c) 2026 Robert Nagler.  All Rights Reserved.
:license: http://www.apache.org/licenses/LICENSE-2.0.html
"""

import contextlib


def test_server(monkeypatch):
    from pykern import pkio, pkjson, pkunit
    from pykern.pkcollections import PKDict
    from rnpix import common
    import os
    import shutil
    import subprocess
    import urllib.error
    import urllib.request

    def _convert(args, **kwargs):
        pkio.write_text(args[-1].removeprefix("jpg:"), "converted")

    def _get(path, **headers):
        with urllib.request.urlopen(
            urllib.request.Request(url + path, headers=headers)
        ) as r:
            return r.read()

    def _status(path, **headers):
        try:
            _get(path, **headers)
        except urllib.error.HTTPError as e:
            return e.code
        return 200

    _no_proxy(monkeypatch)
    monkeypatch.setattr(subprocess, "check_call", _convert)
    # the programs are present, though they are not run, until the file is made.
    # The server is a process, so a later patch would not reach it.
    monkeypatch.setattr(
        shutil, "which", lambda x: None if os.path.exists("no-programs") else x
    )
    with pkunit.save_chdir_work():
        d = pkio.mkdir_parent("a/2006/11-02")
        for n, v in (
            ("a.jpg", "0123456789"),
            ("b.heic", "heic"),
            ("c.mov", "mov"),
            ("e.avi", "avi"),
        ):
            d.join(n).write(v)
        d.join("secret.jpg").write("secret")
        d.join("index.txt").write(
            "a.jpg A pelican\nb.heic A beach\nc.mov Waves\ne.avi Boat\ngone.jpg Nothing\n",
        )
        e = pkio.mkdir_parent("a/2006/11-03")
        e.join("d.jpg").write("seagull")
        e.join("index.txt").write("d.jpg Seagull\n")
        pkjson.dump_pretty(
            PKDict(
                images={
                    "d.jpg": PKDict(
                        caption="Seagull", embedding=common.embedding_pack([1.0, 0.0])
                    )
                },
                version=common.META_VERSION,
            ),
            filename=e.join(common.META_FILE),
        )
        f = pkio.mkdir_parent("a/2006/11-04")
        f.join("g.jpg").write("gull")
        f.join("index.txt").write("g.jpg Gull\n")
        pkjson.dump_pretty(
            PKDict(
                images={
                    "g.jpg": PKDict(
                        caption="Gull", embedding=common.embedding_pack([1.0, 0.0])
                    )
                },
                version=common.META_VERSION,
            ),
            filename=f.join(common.META_FILE),
        )
        for d, n, c in (
            ("11-05", "x.jpg", "Zebra"),
            ("11-06", "y.jpg", "Kite"),
            ("11-07", "z.jpg", "Zebra again"),
        ):
            g = pkio.mkdir_parent("a/2006/" + d)
            g.join(n).write(c)
            g.join("index.txt").write(n + " " + c + "\n")
        # a day without an index.txt
        pkio.mkdir_parent("a/2006/11-09").join("w.jpg").write("bare")
        with _server() as url:
            pkunit.pkok(b"Search..." in _get("/"), "missing search box")
            r = pkjson.load_any(_get("/search?q=beach"))
            pkunit.pkeq("2006-11-02", r[0].date)
            pkunit.pkeq("A beach", r[0].caption)
            pkunit.pkeq("/day/2006-11-02?q=beach", r[0].link)
            pkunit.pkeq("/thumb/2006-11-02/b.heic", r[0].thumbs[0])
            pkunit.pkeq(4, len(r[0].thumbs))
            pkunit.pkeq([], pkjson.load_any(_get("/search?q=beach+zebra")))
            pkunit.pkeq(["beach"], pkjson.load_any(_get("/suggest?q=bea")))
            r = pkjson.load_any(_get("/search?q=bird"))
            pkunit.pkeq(["2006-11-04", "2006-11-03"], [v.date for v in r])
            pkunit.pkeq("Seagull", r[1].caption)
            # a word in the captions must match, so only the other word is by meaning
            pkunit.pkeq([], pkjson.load_any(_get("/search?q=zebra+bird")))
            pkunit.pkeq(
                ["2006-11-03"],
                [v.date for v in pkjson.load_any(_get("/search?q=seagull+bird"))],
            )
            # dates filter the folders close in meaning
            r = pkjson.load_any(_get("/search?q=2006+bird"))
            pkunit.pkeq(["2006-11-04", "2006-11-03"], [v.date for v in r])
            pkunit.pkeq([], pkjson.load_any(_get("/search?q=2007+bird")))
            # a date alone has no meaning to compare
            pkunit.pkeq([], pkjson.load_any(_get("/search?q=2007")))
            # without ollama, a search still answers
            pkunit.pkeq([], pkjson.load_any(_get("/search?q=boom")))
            # a word is found, so a folder close in meaning is not added
            r = pkjson.load_any(_get("/search?q=seagull"))
            pkunit.pkeq(["2006-11-03"], [v.date for v in r])
            r = _get("/day/2006-11-02").decode()
            for x in ('data-view="/view/2006-11-02/b.heic"', 'data-movie="1"'):
                pkunit.pkok(x in r, "missing={} in html={}", x, r)
            pkunit.pkok("gone.jpg" not in r, "missing file in html={}", r)
            pkunit.pkok('<div class="tile"><img' in r, "missing tile in html={}", r)
            for x in (
                '<h1 class="date">2006-11-02</h1>',
                'rel="next" href="/day/2006-11-03"',
            ):
                pkunit.pkok(x in r, "missing={} in html={}", x, r)
            pkunit.pkok('rel="prev"' not in r, "unexpected prev in html={}", r)
            r = _get("/day/2006-11-04").decode()
            pkunit.pkok(
                'rel="prev" href="/day/2006-11-03"' in r, "missing prev in html={}", r
            )
            pkunit.pkok(
                'rel="next" href="/day/2006-11-05"' in r, "missing next in html={}", r
            )
            r = _get("/day/2006-11-07").decode()
            pkunit.pkok(
                'rel="next" href="/day/2006-11-09"' in r,
                "missing bare next in html={}",
                r,
            )
            r = _get("/day/2006-11-09").decode()
            for x in (
                'rel="prev" href="/day/2006-11-07"',
                'data-view="/view/2006-11-09/w.jpg"',
                "<figcaption></figcaption>",
            ):
                pkunit.pkok(x in r, "missing={} in html={}", x, r)
            pkunit.pkok('rel="next"' not in r, "unexpected next in html={}", r)
            pkunit.pkeq(b"bare", _get("/view/2006-11-09/w.jpg"))
            # a date finds a day without an index.txt
            r = pkjson.load_any(_get("/search?q=20061109"))
            pkunit.pkeq(
                ["2006-11-09", "", ["/thumb/2006-11-09/w.jpg"]],
                [r[0].date, r[0].caption, r[0].thumbs],
            )
            # paging goes through the days of a search
            r = _get("/day/2006-11-05?q=zebra").decode()
            for x in (
                'rel="next" href="/day/2006-11-07" data-calendar="2006-11-06"',
                'rel="prev" hidden data-calendar="2006-11-04" data-match=""',
            ):
                pkunit.pkok(x in r, "missing={} in html={}", x, r)
            # a day which the search does not find pages by the calendar
            r = _get("/day/2006-11-06?q=zebra").decode()
            for x in (
                'rel="next" href="/day/2006-11-07"',
                'rel="prev" href="/day/2006-11-05"',
            ):
                pkunit.pkok(x in r, "missing={} in html={}", x, r)
            r = _get("/day/2006-11-05").decode()
            pkunit.pkok(
                'rel="next" href="/day/2006-11-06"' in r, "missing next in html={}", r
            )
            pkunit.pkok("Search..." in r, "missing search box in html={}", r)
            pkunit.pkeq(b"converted", _get("/thumb/2006-11-02/a.jpg"))
            pkunit.pkeq(b"converted", _get("/large/2006-11-02/a.jpg"))
            pkunit.pkok(
                pkio.py_path("cache/image/2006-11-02/a.jpg.large.jpg").check(),
                "large thumbnail not cached with images",
            )
            pkunit.pkeq(b"converted", _get("/view/2006-11-02/e.avi"))
            pkunit.pkok(
                pkio.py_path("cache/movie/2006-11-02/e.avi.view.mp4").check(),
                "converted movie not cached with movies",
            )
            pkunit.pkeq(b"converted", _get("/view/2006-11-02/b.heic"))
            pkunit.pkeq(b"0123456789", _get("/view/2006-11-02/a.jpg"))
            pkunit.pkeq(b"234", _get("/view/2006-11-02/a.jpg", Range="bytes=2-4"))
            pkunit.pkeq(b"89", _get("/view/2006-11-02/a.jpg", Range="bytes=-2"))
            for x in (
                "/view/2006-11-02/secret.jpg",
                "/view/2006-11-02/..%2F..%2Fx.sqlite",
                "/day/2007-01-01",
            ):
                pkunit.pkeq(404, _status(x))
            pkunit.pkeq(403, _status("/", Host="example.com"))
            pkio.write_text("no-programs", "")
            # a jpg is sent as it is and other files have placeholders
            pkunit.pkeq(b"seagull", _get("/thumb/2006-11-03/d.jpg"))
            for n, e in (("2006-11-02/b.heic", "heic"), ("2006-11-02/e.avi", "avi")):
                r = _get("/thumb/" + n).decode()
                pkunit.pkok(f">{e}</text>" in r, "missing placeholder={} in {}", e, r)


def _no_proxy(monkeypatch):
    # urllib's proxy lookup on macOS makes a server forked later crash
    monkeypatch.setenv("no_proxy", "*")


@contextlib.contextmanager
def _server():
    from rnpix import database
    from rnpix.pkcli import server
    import os
    import signal

    # macOS crashes a forked child which uses sqlite after its parent did,
    # so only children touch the database
    r, w = os.pipe()
    if not (p := os.fork()):
        try:
            database.build(["a"], "x.sqlite")
            s = server._server(
                "cache",
                "x.sqlite",
                0.6,
                _Ollama(),
                0,
                save_dir=os.path.abspath("save"),
                log_file=os.path.abspath("server.log"),
            )
            os.write(w, str(s.server_port).encode())
            s.serve_forever()
        finally:
            os._exit(1)
    os.close(w)
    try:
        yield "http://127.0.0.1:" + os.read(r, 100).decode()
    finally:
        os.close(r)
        os.kill(p, signal.SIGKILL)
        os.waitpid(p, 0)


class _Ollama:
    """Vectors which make "bird" close to the seagull and nothing else close to it"""

    def embed(self, texts, kind):
        if any("boom" in t for t in texts):
            raise OSError("ollama is down")
        return [
            [1.0, 0.0] if "bird" in t or "seagull" in t else [0.0, 1.0] for t in texts
        ]


def test_meaning_whole_words(monkeypatch):
    from pykern import pkio, pkjson, pkunit
    from pykern.pkcollections import PKDict
    from rnpix import common
    import urllib.request

    def _day(path, lines, **embeddings):
        d = pkio.mkdir_parent("a/" + path)
        for line in lines:
            n = line.split()[0]
            d.join(n).write(n)
        d.join("index.txt").write("\n".join(lines) + "\n")
        if embeddings:
            pkjson.dump_pretty(
                PKDict(
                    images={
                        n: PKDict(caption=c, embedding=common.embedding_pack(v))
                        for n, (c, v) in embeddings.items()
                    },
                    version=common.META_VERSION,
                ),
                filename=d.join(common.META_FILE),
            )

    def _get(url, path):
        with urllib.request.urlopen(url + path) as r:
            return r.read()

    _no_proxy(monkeypatch)
    with pkunit.save_chdir_work():
        _day(
            "2006/11-02",
            ["a.jpg Ann on the shore", "b.jpg Seagull"],
            **{"b.jpg": ("Seagull", [1.0, 0.0])},
        )
        _day(
            "2006/11-03",
            ["c.jpg Anna and a gull"],
            **{"c.jpg": ("Anna and a gull", [1.0, 0.0])},
        )
        _day(
            "2006/11-04",
            ["d.jpg Ann at home"],
            **{"d.jpg": ("Ann at home", [0.0, 1.0])},
        )
        _day(
            "2006/11-05",
            ["e.jpg Ann at the dock", "f.jpg Pelican"],
            **{"f.jpg": ("Pelican", [1.0, 0.0])},
        )
        _day(
            "2007/01-01",
            ["g.jpg Ann and a gull"],
            **{"g.jpg": ("Ann and a gull", [1.0, 0.0])},
        )
        with _server() as url:
            # vocabulary word still requires a whole-word match; meaning only
            # matches the unknown word within those days
            r = pkjson.load_any(_get(url, "/search?q=ann+bird"))
            pkunit.pkeq(
                ["2007-01-01", "2006-11-05", "2006-11-02"],
                [v.date for v in r],
            )
            r = pkjson.load_any(_get(url, "/search?q=anna+bird"))
            pkunit.pkeq(["2006-11-03"], [v.date for v in r])
            # date filter combines with whole-word and meaning
            r = pkjson.load_any(_get(url, "/search?q=2006+ann+bird"))
            pkunit.pkeq(["2006-11-05", "2006-11-02"], [v.date for v in r])
            # vocabulary word is not embedded, so an unrelated unknown word
            # does not match via the vocabulary word's embedding
            pkunit.pkeq([], pkjson.load_any(_get(url, "/search?q=seagull+rocket")))
            # no unknown words or no days with all vocabulary words
            pkunit.pkeq([], pkjson.load_any(_get(url, "/search?q=ann+anna")))
            pkunit.pkeq([], pkjson.load_any(_get(url, "/search?q=ann+anna+bird")))
            # paging follows only the days matching both whole word and meaning
            r = _get(url, "/day/2006-11-02?q=ann+bird").decode()
            pkunit.pkok(
                'rel="next" href="/day/2006-11-05"' in r,
                "missing filtered next in html={}",
                r,
            )


def test_save(monkeypatch):
    from pykern import pkio, pkjson, pkunit
    import PIL.Image
    import urllib.error
    import urllib.request

    def _post(path, origin=None):
        try:
            with urllib.request.urlopen(
                urllib.request.Request(
                    url + path,
                    headers={"Origin": origin or url},
                    method="POST",
                )
            ) as r:
                return pkjson.load_any(r.read())
        except urllib.error.HTTPError as e:
            return e.code

    def _log():
        try:
            with urllib.request.urlopen(url + "/log") as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            return e.code, None

    _no_proxy(monkeypatch)
    with pkunit.save_chdir_work():
        d = pkio.mkdir_parent("a/2006/11-02")
        for n in ("a.png", "2006-11-02-12.00.00.jpg", "20061102_b.jpg"):
            PIL.Image.new("RGB", (3000, 2000), "blue").save(str(d.join(n)))
        d.join("c.mov").write("mov")
        d.join("bad.jpg").write("not an image")
        d.join("index.txt").write(
            "a.png A\n2006-11-02-12.00.00.jpg B\n20061102_b.jpg C\nc.mov D\nbad.jpg E\n"
        )
        with _server() as url:
            for n, e in (
                ("a.png", "2006-11-02_a.jpg"),
                ("2006-11-02-12.00.00.jpg", "2006-11-02-12.00.00.jpg"),
                ("20061102_b.jpg", "20061102_b.jpg"),
            ):
                p = pkio.py_path("save").join(e)
                pkunit.pkeq(str(p), _post("/save/2006-11-02/" + n).path)
                with PIL.Image.open(str(p)) as i:
                    pkunit.pkeq(("JPEG", (1500, 1000)), (i.format, i.size))
            with PIL.Image.open(str(d.join("a.png"))) as i:
                pkunit.pkeq((3000, 2000), i.size)
            pkunit.pkeq(500, _post("/save/2006-11-02/bad.jpg"))
            pkunit.pkeq(404, _log()[0])
            pkio.write_text("server.log", "x" * (1 << 16) + "<unable to save")
            s, r = _log()
            pkunit.pkeq(200, s)
            pkunit.pkok(b"&lt;unable to save</pre>" in r, "missing end of log")
            pkunit.pkok(b"x" * (1 << 16) not in r, "start of log not removed")
            pkunit.pkeq(404, _post("/save/2006-11-02/c.mov"))
            pkunit.pkeq(404, _post("/save/2006-11-02/index.txt"))
            pkunit.pkeq(403, _post("/save/2006-11-02/a.png", origin="http://x.com"))


def test_old_database():
    from pykern import pkunit
    from rnpix.pkcli import server
    import sqlite3

    with pkunit.save_chdir_work():
        c = sqlite3.connect("old.sqlite")
        c.execute("create table image(id integer primary key, day text)")
        c.commit()
        c.close()
        with pkunit.pkexcept("rnpix db build"):
            server._server("cache", "old.sqlite", 0.6, None, 0)
