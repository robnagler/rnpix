"""test db

:copyright: Copyright (c) 2026 Robert Nagler.  All Rights Reserved.
:license: http://www.apache.org/licenses/LICENSE-2.0.html
"""


def test_build_and_query():
    from pykern import pkio, pkjson, pkunit
    from pykern.pkcollections import PKDict
    from rnpix import common
    from rnpix.pkcli import db
    import re

    def _day(path, index, **images):
        d = pkio.mkdir_parent("a").join(path)
        pkio.mkdir_parent(d)
        d.join("index.txt").write(index)
        pkjson.dump_pretty(
            PKDict(images=images, version=common.META_VERSION),
            filename=d.join(common.META_FILE),
        )
        return d

    def _query(*words, **kwargs):
        return [
            f"{v[0]} {v[1]}"
            for v in re.findall(
                r"^(\S+) (\S+):",
                db.query(*words, db_path="x.sqlite", **kwargs),
                flags=re.MULTILINE,
            )
        ]

    def _build():
        db.build("a", db_path="x.sqlite")

    with pkunit.save_chdir_work():
        _day(
            "2006/11-02",
            "a.jpg A brown pelican\nb.jpg The beach\n",
            **{
                "a.jpg": PKDict(
                    camera="DSC-RX100M7",
                    keywords=["bird"],
                    latitude=40.0,
                    longitude=-105.0,
                    rating=4,
                ),
            },
        )
        d = _day("2007/01-05", "c.jpg Birds on a beach\n")
        for x in ("PhotoCD/017", "other/2008/01-01"):
            _day(x, "z.jpg A bird\n")
        _build()
        pkunit.pkeq(["2007-01-05 c.jpg", "2006-11-02 a.jpg"], _query("bird"))
        pkunit.pkeq(["2007-01-05 c.jpg"], _query("birds"))
        pkunit.pkeq(["2006-11-02 a.jpg"], _query("pelican", "beach"))
        for x in ("2006", "200611", "20061102"):
            pkunit.pkeq(["2006-11-02 a.jpg"], _query(x))
        pkunit.pkeq(["2007-01-05 c.jpg"], _query(limit=1))
        pkunit.pkeq([], _query("zebra"))
        pkunit.pkeq(["2006-11-02 a.jpg"], _query("bird", min_rating="4"))
        pkunit.pkeq([], _query("beach", "2006", min_rating="4"))
        pkunit.pkeq(["2006-11-02 a.jpg"], _query(camera="rx100"))
        pkunit.pkeq(["2006-11-02 a.jpg"], _query(near="40.01,-105.01"))
        pkunit.pkeq([], _query(near="41,-105"))
        d.join("index.txt").write("c.jpg A zebra\n")
        _build()
        pkunit.pkeq(["2007-01-05 c.jpg"], _query("zebra"))
        pkunit.pkeq(["2006-11-02 a.jpg"], _query("bird"))
        d.remove()
        _build()
        pkunit.pkeq([], _query("zebra"))


def test_default_path(monkeypatch):
    from pykern import pkio, pkunit
    from rnpix import database

    with pkunit.save_chdir_work():
        d = pkio.mkdir_parent("root/2006/11-02")
        d.join("index.txt").write("a.jpg A pelican\n")
        monkeypatch.setenv("RNPIX_ROOT", str(d.dirpath().dirpath()))
        database.build([str(d.dirpath().dirpath())], None)
        pkunit.pkok(
            d.dirpath().dirpath().join("rnpix.sqlite").exists(),
            "database not in RNPIX_ROOT",
        )
        pkunit.pkeq(
            ["2006-11-02"], [v.date for v in database.search(["pelican"], None)]
        )


def test_contractions_and_stop_words():
    from pykern import pkio, pkunit
    from rnpix import database

    def _days(*words):
        return [v.date for v in database.search(words, "x.sqlite")]

    with pkunit.save_chdir_work():
        for d, c in (
            ("2006/11-02", "We haven't seen a pelican"),
            ("2006/11-03", "Haven by the sea"),
            ("2006/11-04", "Nobody's there, they'll wait"),
        ):
            pkio.mkdir_parent("a/" + d).join("index.txt").write("a.jpg " + c + "\n")
        database.build(["a"], "x.sqlite")
        pkunit.pkeq(["2006-11-03"], _days("haven"))
        # "have" is a prefix of "haven" now that 3 letters are enough
        pkunit.pkeq(["2006-11-03", "2006-11-02"], _days("have"))
        pkunit.pkeq(["2006-11-03", "2006-11-02"], _days("haven't"))
        pkunit.pkeq(["2006-11-03", "2006-11-02"], _days("haven’t"))
        pkunit.pkeq(["2006-11-02"], _days("have", "pelican"))
        pkunit.pkeq(["2006-11-02"], _days("a", "the", "pelican"))
        pkunit.pkeq(["2006-11-04"], _days("will", "wait"))


def test_word_forms():
    from pykern import pkio, pkunit
    from rnpix import database

    def _days(*words):
        return [v.date for v in database.search(words, "x.sqlite")]

    with pkunit.save_chdir_work():
        for d, c in (
            ("2006/11-02", "Brown pelicans"),
            ("2006/11-03", "A flowering carpet of geese"),
            ("2006/11-04", "A flower"),
        ):
            pkio.mkdir_parent("a/" + d).join("index.txt").write("a.jpg " + c + "\n")
        database.build(["a"], "x.sqlite")
        # words of 3 letters or more match the start of a word
        pkunit.pkeq(["2006-11-02"], _days("pelican"))
        pkunit.pkeq(["2006-11-04", "2006-11-03"], _days("flower"))
        # shorter words match whole words only
        pkunit.pkeq(["2006-11-03"], _days("car"))
        pkunit.pkeq(["2006-11-02"], _days("peli"))
        pkunit.pkeq([], _days("ca"))
        pkunit.pkeq([], _days("geese", "goose"))
        pkunit.pkeq(["2006-11-03"], _days("geese"))
