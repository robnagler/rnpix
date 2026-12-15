"""test generate

:copyright: Copyright (c) 2026 Robert Nagler.  All Rights Reserved.
:license: http://www.apache.org/licenses/LICENSE-2.0.html
"""


def test_click(monkeypatch):
    from pykern import pkio, pkunit
    from rnpix.pkcli import generate
    import subprocess

    def _convert(args):
        pkio.write_text(args[-1], "")

    monkeypatch.setattr(subprocess, "check_call", _convert)
    with pkunit.save_chdir_work():
        d = pkio.mkdir_parent("2006/11-02")
        for n in ("a.jpg", "b.heic", "c.mov", "d.avi", "e.arw", "e.jpg"):
            d.join(n).write("")
        d.join("index.txt").write(
            "a.jpg A\nb.heic B\nc.mov C\nd.avi D\ne.arw E\n",
        )
        with pkio.save_chdir(d):
            generate.default_command()
        r = pkio.read_text(d.join("index.html"))
        for x in (
            """this.src="a.jpg\"""",
            """this.src="web-cache/b.jpg\"""",
            """<video controls autoplay src=\\"c.mov\\">""",
            """<video controls autoplay src=\\"web-cache/d.mp4\\">""",
            """this.src="e.jpg\"""",
        ):
            pkunit.pkok(x in r, "missing={} in html={}", x, r)
