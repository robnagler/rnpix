"""test db

:copyright: Copyright (c) 2026 Robert Nagler.  All Rights Reserved.
:license: http://www.apache.org/licenses/LICENSE-2.0.html
"""


def test_build_and_query():
    from pykern import pkio, pkjson, pkunit
    from pykern.pkcollections import PKDict
    from rnpix import common
    from rnpix.pkcli import db
    import os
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
        os.utime(d.join("index.txt"), (1, 1))
        _build()
        pkunit.pkeq(["2007-01-05 c.jpg"], _query("zebra"))
        pkunit.pkeq(["2006-11-02 a.jpg"], _query("bird"))
        d.remove()
        _build()
        pkunit.pkeq([], _query("zebra"))
