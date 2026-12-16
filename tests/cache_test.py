"""test cache

:copyright: Copyright (c) 2026 Robert Nagler.  All Rights Reserved.
:license: http://www.apache.org/licenses/LICENSE-2.0.html
"""


def test_trim():
    from pykern import pkio, pkunit
    from rnpix import cache
    import os
    import time

    def _file(c, name, age):
        p = c.path("d", name)
        pkio.mkdir_parent_only(p)
        pkio.write_text(p, "x" * 100)
        # a set time, not the operating system's, says what was used last
        t = time.time() - age
        os.utime(p, (t, t))
        return p

    with pkunit.save_chdir_work():
        c = cache.Cache("c", 350, min_interval=0)
        a = _file(c, "a", 400)
        b = _file(c, "b", 300)
        d = _file(c, "d", 200)
        e = _file(c, "e", 100)
        # a was used last and d is kept, so b and then e are removed
        c.use(a)
        c.trim(keep=d)
        pkunit.pkeq(
            [True, False, True, False],
            [os.path.exists(x) for x in (a, b, d, e)],
        )


def test_keep_and_empty_dirs():
    from pykern import pkio, pkunit
    from rnpix import cache
    import os

    with pkunit.save_chdir_work():
        c = cache.Cache("c", 10, min_interval=0)
        p = c.path("d", "a")
        pkio.mkdir_parent_only(p)
        pkio.write_text(p, "x" * 100)
        c.trim(keep=p)
        pkunit.pkok(os.path.exists(p), "kept file removed")
        c.trim()
        pkunit.pkok(not os.path.exists(p), "file over limit not removed")
        pkunit.pkok(not os.path.exists(c.path("d")), "empty directory not removed")
        pkunit.pkok(os.path.isdir("c"), "root removed")


def test_under_limit():
    from pykern import pkio, pkunit
    from rnpix import cache
    import os

    with pkunit.save_chdir_work():
        c = cache.Cache("c", 1000, min_interval=0)
        p = c.path("d", "a")
        pkio.mkdir_parent_only(p)
        pkio.write_text(p, "x" * 100)
        c.trim()
        pkunit.pkok(os.path.exists(p), "file under limit removed")
