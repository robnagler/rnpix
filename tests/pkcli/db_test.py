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
        pkunit.pkeq(["2006-11-02 a.jpg"], _query("bird"))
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
    from rnpix.pkcli import db

    with pkunit.save_chdir_work():
        d = pkio.mkdir_parent("root/2006/11-02")
        d.join("index.txt").write("a.jpg A pelican\n")
        monkeypatch.setenv("RNPIX_ROOT", str(d.dirpath().dirpath()))
        # no dirs, so the root is searched
        db.build()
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
        pkunit.pkeq(["2006-11-02"], _days("have"))
        pkunit.pkeq(["2006-11-02"], _days("haven't"))
        pkunit.pkeq(["2006-11-02"], _days("haven’t"))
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
        # a word is a whole word, with no stemming
        pkunit.pkeq([], _days("pelican"))
        pkunit.pkeq(["2006-11-02"], _days("pelicans"))
        pkunit.pkeq([], _days("flow"))
        pkunit.pkeq(["2006-11-04"], _days("flower"))
        pkunit.pkeq([], _days("car"))
        pkunit.pkeq([], _days("geese", "goose"))
        pkunit.pkeq(["2006-11-03"], _days("geese"))


def test_relative_days():
    from pykern import pkio, pkunit
    from rnpix import database
    import sqlite3

    def _stored(path):
        with sqlite3.connect(path) as c:
            return sorted(r[0] for r in c.execute("select day from image"))

    with pkunit.save_chdir_work():
        pkio.mkdir_parent("root/a/2006/11-02").join("index.txt").write(
            "a.jpg A bench\n"
        )
        pkio.mkdir_parent("root/a/2006/11-03").join("c.jpg").write("x")
        pkio.mkdir_parent("other/2006/11-04").join("index.txt").write("d.jpg A bench\n")
        database.build(["root/a", "other"], "root/x.sqlite")
        # relative to the database, if in its folder, else absolute
        pkunit.pkeq(
            [str(pkunit.work_dir().join("other/2006/11-04")), "a/2006/11-02"],
            _stored("root/x.sqlite"),
        )
        r = database.day("2006-11-02", "root/x.sqlite")
        pkunit.pkeq(str(pkunit.work_dir().join("root/a/2006/11-02")), r[0].day)
        pkunit.pkeq(
            str(pkunit.work_dir().join("root/a/2006/11-03")),
            database.day("2006-11-03", "root/x.sqlite")[0].day,
        )
        pkunit.pkeq(
            str(pkunit.work_dir().join("root/a/2006/11-02")),
            database.search(["bench"], "root/x.sqlite")[1].day,
        )
        # moving the archive with the database needs no rebuild
        pkio.py_path("root").rename(pkio.py_path("moved"))
        pkunit.pkeq(
            str(pkunit.work_dir().join("moved/a/2006/11-02")),
            database.day("2006-11-02", "moved/x.sqlite")[0].day,
        )
        pkunit.pkeq(
            str(pkunit.work_dir().join("moved/a/2006/11-03")),
            database.day("2006-11-03", "moved/x.sqlite")[0].day,
        )


def test_bare_days():
    from pykern import pkio, pkunit
    from rnpix import database

    with pkunit.save_chdir_work():
        pkio.mkdir_parent("a/2006/11-02").join("index.txt").write("a.jpg A bench\n")
        pkio.mkdir_parent("a/2006/11-04").join("index.txt").write("a.jpg A bench\n")
        d = pkio.mkdir_parent("a/2006/11-03")
        # one shot of a jpg and a heic, shown as the jpg
        for n in ("b.heic", "b.jpg", "a.heic", "notes.txt"):
            d.join(n).write("x")
        pkio.mkdir_parent("a/2006/11-03/200").join("c.jpg").write("x")
        # no images
        pkio.mkdir_parent("a/2006/11-05").join("notes.txt").write("x")
        database.build(["a"], "x.sqlite")
        pkunit.pkeq(
            [("a.heic", ""), ("b.jpg", "")],
            [(v.name, v.caption) for v in database.day("2006-11-03", "x.sqlite")],
        )
        pkunit.pkeq([], database.day("2006-11-05", "x.sqlite"))
        pkunit.pkeq(
            dict(next="2006-11-03", prev=None),
            database.neighbors("2006-11-02", "x.sqlite"),
        )
        pkunit.pkeq(
            dict(next="2006-11-04", prev="2006-11-02"),
            database.neighbors("2006-11-03", "x.sqlite"),
        )
        # dates find days without captions
        r = database.search(["2006"], "x.sqlite")
        pkunit.pkeq(["2006-11-04", "2006-11-03", "2006-11-02"], [v.date for v in r])
        pkunit.pkeq(("a.heic", ""), (r[1].name, r[1].caption))
        pkunit.pkeq(
            ["2006-11-03"], [v.date for v in database.search(["20061103"], "x.sqlite")]
        )
        pkunit.pkeq(
            ["2006-11-03"],
            [v.date for v in database.search(["200611", "20061103"], "x.sqlite")],
        )
        pkunit.pkeq(
            ["2006-11-02", "2006-11-03", "2006-11-04"],
            database.dates(["2006"], "x.sqlite"),
        )
        # words and filters do not
        pkunit.pkeq(
            ["2006-11-04", "2006-11-02"],
            [v.date for v in database.search(["2006", "bench"], "x.sqlite")],
        )
        pkunit.pkeq([], database.search(["2006"], "x.sqlite", camera="x"))


def test_indexed_raw_shown_as_jpg():
    from pykern import pkio, pkunit
    from rnpix import database

    with pkunit.save_chdir_work():
        d = pkio.mkdir_parent("a/2006/11-02")
        d.join("index.txt").write(
            "a.cr3 A bench\nb.cr3 A tree\nb.jpg A tree\nc.cr3 A dog\n"
        )
        for n in ("a.cr3", "a.jpg", "b.cr3", "b.jpg", "c.cr3"):
            d.join(n).write("x")
        database.build(["a"], "x.sqlite")
        pkunit.pkeq(
            [("a.jpg", "A bench"), ("b.jpg", "A tree"), ("c.cr3", "A dog")],
            [(v.name, v.caption) for v in database.day("2006-11-02", "x.sqlite")],
        )


def test_dates():
    from pykern import pkio, pkunit
    from rnpix import database

    with pkunit.save_chdir_work():
        for d, c in (
            ("2006/11-05", "A bench"),
            ("2006/11-02", "A bench and a bend"),
            ("2007/01-01", "A bend"),
        ):
            pkio.mkdir_parent("a/" + d).join("index.txt").write("a.jpg " + c + "\n")
        database.build(["a"], "x.sqlite")
        pkunit.pkeq(["2006-11-02", "2006-11-05"], database.dates(["bench"], "x.sqlite"))
        pkunit.pkeq(["2006-11-02"], database.dates(["bench bend 2006"], "x.sqlite"))
        pkunit.pkeq([], database.dates(["zebra"], "x.sqlite"))


def test_neighbors():
    from pykern import pkio, pkunit
    from rnpix import database

    with pkunit.save_chdir_work():
        for d in ("2006/11-02", "2006/11-05", "2007/01-01"):
            pkio.mkdir_parent("a/" + d).join("index.txt").write("a.jpg A bench\n")
        database.build(["a"], "x.sqlite")
        pkunit.pkeq(
            dict(next="2006-11-05", prev=None),
            database.neighbors("2006-11-02", "x.sqlite"),
        )
        # a date with no images still has neighbors
        pkunit.pkeq(
            dict(next="2006-11-05", prev="2006-11-02"),
            database.neighbors("2006-11-03", "x.sqlite"),
        )
        pkunit.pkeq(
            dict(next=None, prev="2006-11-05"),
            database.neighbors("2007-01-01", "x.sqlite"),
        )


def test_complete():
    from pykern import pkio, pkunit
    from rnpix import database

    with pkunit.save_chdir_work():
        for d, c in (
            ("2006/11-02", "A bench and a bend"),
            ("2006/11-03", "Bench near the bay"),
            ("2006/11-04", "Benjamin at the bench"),
        ):
            pkio.mkdir_parent("a/" + d).join("index.txt").write("a.jpg " + c + "\n")
        database.build(["a"], "x.sqlite")
        # most used first, then alphabetical, and not the word itself
        pkunit.pkeq(["bench", "bend", "benjamin"], database.complete("ben", "x.sqlite"))
        pkunit.pkeq(["bench"], database.complete("Ben", "x.sqlite", limit=1))
        pkunit.pkeq([], database.complete("bench", "x.sqlite"))
        pkunit.pkeq([], database.complete("", "x.sqlite"))
        pkunit.pkeq([], database.complete("zz", "x.sqlite"))
        # only words of folders which the other words find
        pkunit.pkeq(["bench"], database.complete("ben", "x.sqlite", words=["near"]))
        pkunit.pkeq(
            ["bench", "benjamin"],
            database.complete("ben", "x.sqlite", words=["20061104"]),
        )
        pkunit.pkeq(
            ["bench", "bend"],
            database.complete("ben", "x.sqlite", words=["2006 a"])[:2],
        )
        pkunit.pkeq([], database.complete("ben", "x.sqlite", words=["zebra"]))
        pkunit.pkeq([], database.complete("a b", "x.sqlite"))


def test_similar():
    from pykern import pkio, pkjson, pkunit
    from pykern.pkcollections import PKDict
    from rnpix import common, database

    def _day(date, **embeddings):
        d = pkio.mkdir_parent("a/" + date)
        d.join("index.txt").write("".join(f"{n} {n}\n" for n in embeddings))
        pkjson.dump_pretty(
            PKDict(
                images={
                    n: PKDict(caption=n, embedding=common.embedding_pack(v))
                    for n, v in embeddings.items()
                },
                version=common.META_VERSION,
            ),
            filename=d.join(common.META_FILE),
        )

    def _similar(vector, **kwargs):
        return [
            (v.date, v.name) for v in database.similar(vector, "x.sqlite", **kwargs)
        ]

    with pkunit.save_chdir_work():
        _day("2006/11-02", a=[1.0, 0.0], b=[0.0, 1.0])
        _day("2006/11-03", c=[0.6, 0.8], d=[0.8, 0.6])
        _day("2006/11-04", e=[0.0, 1.0])
        pkio.mkdir_parent("a/2006/11-05").join("index.txt").write("f F\n")
        database.build(["a"], "x.sqlite")
        pkunit.pkok(database.has_embeddings("x.sqlite"), "no embeddings")
        # newest first, with the closest image of each day
        pkunit.pkeq(
            [("2006-11-03", "d"), ("2006-11-02", "a")],
            _similar([1.0, 0.0]),
        )
        pkunit.pkeq([("2006-11-03", "d")], _similar([1.0, 0.0], limit=1))
        pkunit.pkeq([("2006-11-02", "a")], _similar([1.0, 0.0], min_score=0.9))
        # dates filter
        pkunit.pkeq(
            [("2006-11-03", "d"), ("2006-11-02", "a")],
            _similar([1.0, 0.0], dates=["200611"]),
        )
        pkunit.pkeq(
            [("2006-11-02", "a")], _similar([1.0, 0.0], dates=["2006", "20061102"])
        )
        pkunit.pkeq([], _similar([1.0, 0.0], dates=["2007"]))
        pkunit.pkeq([], _similar([0.0, -1.0]))


def test_similar_words():
    from pykern import pkio, pkjson, pkunit
    from pykern.pkcollections import PKDict
    from rnpix import common, database

    def _day(date, name):
        d = pkio.mkdir_parent("a/" + date)
        d.join("index.txt").write(f"{name} {name}\n")
        pkjson.dump_pretty(
            PKDict(
                images={
                    name: PKDict(
                        caption=name, embedding=common.embedding_pack([1.0, 0.0])
                    )
                },
                version=common.META_VERSION,
            ),
            filename=d.join(common.META_FILE),
        )

    with pkunit.save_chdir_work():
        _day("2006/11-02", "benji")
        _day("2006/11-03", "ben")
        database.build(["a"], "x.sqlite")
        pkunit.pkeq(
            (["ben"], ["pots", "zebra"]),
            database.split_words(["ben", "pots", "zebra"], "x.sqlite"),
        )
        pkunit.pkeq((["ben"], ["pots"]), database.split_words(["Ben pots"], "x.sqlite"))
        pkunit.pkeq(
            ["2006-11-03", "2006-11-02"],
            [v.date for v in database.similar([1.0, 0.0], "x.sqlite")],
        )
        # whole words limit the days which are close in meaning
        pkunit.pkeq(
            ["2006-11-03"],
            [
                v.date
                for v in database.similar(
                    [1.0, 0.0], "x.sqlite", days=database.dates(["ben"], "x.sqlite")
                )
            ],
        )
        pkunit.pkeq([], database.similar([1.0, 0.0], "x.sqlite", days=[]))
        pkunit.pkeq(
            [],
            database.similar(
                [1.0, 0.0], "x.sqlite", dates=["2007"], days=["2006-11-02"]
            ),
        )


def test_split_words():
    from pykern import pkio, pkunit
    from rnpix import database

    with pkunit.save_chdir_work():
        pkio.mkdir_parent("a/2006/11-02").join("index.txt").write(
            "a.jpg Ann at the caf\u00e9, we can't wait for foo_bar\n"
        )
        database.build(["a"], "x.sqlite")
        pkunit.pkeq(
            (["cafe", "cannot"], ["pelican"]),
            database.split_words(["cafe can't the pelican"], "x.sqlite"),
        )
        # prefix of a word is not the word; an underscore term is never one word
        pkunit.pkeq(
            ([], ["caf", "foo_bar"]),
            database.split_words(["caf foo_bar"], "x.sqlite"),
        )
        pkunit.pkeq(([], []), database.split_words(["the and"], "x.sqlite"))


def test_no_embeddings():
    from pykern import pkio, pkunit
    from rnpix import database

    with pkunit.save_chdir_work():
        pkio.mkdir_parent("a/2006/11-02").join("index.txt").write("a.jpg A\n")
        database.build(["a"], "x.sqlite")
        pkunit.pkok(not database.has_embeddings("x.sqlite"), "has embeddings")
        pkunit.pkeq([], database.similar([1.0, 0.0], "x.sqlite"))


def test_stale_embedding():
    from pykern import pkio, pkjson, pkunit
    from pykern.pkcollections import PKDict
    from rnpix import common, database

    with pkunit.save_chdir_work():
        d = pkio.mkdir_parent("a/2006/11-02")
        # the caption was edited after meta made the embedding
        d.join("index.txt").write("a.jpg New caption\nb.jpg Same\n")
        pkjson.dump_pretty(
            PKDict(
                images={
                    n: PKDict(caption=c, embedding=common.embedding_pack([1.0, 0.0]))
                    for n, c in (("a.jpg", "Old caption"), ("b.jpg", "Same"))
                },
                version=common.META_VERSION,
            ),
            filename=d.join(common.META_FILE),
        )
        database.build(["a"], "x.sqlite")
        pkunit.pkeq(
            ["b.jpg"],
            [v.name for v in database.similar([1.0, 0.0], "x.sqlite")],
        )


def test_complete_normalized():
    from pykern import pkio, pkunit
    from rnpix import database

    with pkunit.save_chdir_work():
        for d, c in (
            ("2006/11-02", "Paris caf\u00e9s bench bench bench"),
            ("2006/11-03", "A bend"),
            ("2006/11-04", "Another bend"),
            ("2006/11-05", "Caf\u00e9 society"),
        ):
            pkio.mkdir_parent("a/" + d).join("index.txt").write("a.jpg " + c + "\n")
        database.build(["a"], "x.sqlite")
        # the most folders first, not the most images
        pkunit.pkeq(["bend", "bench"], database.complete("be", "x.sqlite"))
        # accents are not in the index, with or without other words
        pkunit.pkeq(
            ["cafes"], database.complete("Caf\u00e9", "x.sqlite", words=["paris"])
        )
        pkunit.pkeq(["cafes"], database.complete("caf", "x.sqlite", words=["paris"]))
        pkunit.pkeq(["cafe", "cafes"], database.complete("caf", "x.sqlite"))


def test_keywords_normalized():
    from pykern import pkio, pkjson, pkunit
    from pykern.pkcollections import PKDict
    from rnpix import common, database

    with pkunit.save_chdir_work():
        d = pkio.mkdir_parent("a/2006/11-02")
        d.join("index.txt").write("a.jpg A line\n")
        pkjson.dump_pretty(
            PKDict(
                images={"a.jpg": PKDict(subjects=["Can't wait"])},
                version=common.META_VERSION,
            ),
            filename=d.join(common.META_FILE),
        )
        database.build(["a"], "x.sqlite")
        pkunit.pkeq(
            ["2006-11-02"],
            [v.date for v in database.search(["can't wait"], "x.sqlite")],
        )


def test_check():
    from pykern import pkunit
    from rnpix import database
    import sqlite3

    with pkunit.save_chdir_work():
        database.build(["a"], "x.sqlite")
        database.check("x.sqlite")
        c = sqlite3.connect("old.sqlite")
        c.execute("create table image(id integer primary key, day text)")
        c.commit()
        c.close()
        with pkunit.pkexcept("rnpix db build"):
            database.check("old.sqlite")
