"""test generate

:copyright: Copyright (c) 2026 Robert Nagler.  All Rights Reserved.
:license: http://www.apache.org/licenses/LICENSE-2.0.html
"""


def test_click(monkeypatch):
    from pykern import pkio, pkunit
    from rnpix.pkcli import generate
    import shutil
    import subprocess

    def _convert(args):
        # magick takes a format prefix on the output
        pkio.write_text(args[-1].removeprefix("jpg:"), "")

    monkeypatch.setattr(subprocess, "check_call", _convert)
    # the programs need not be installed, because they are not run
    monkeypatch.setattr(shutil, "which", lambda x: x)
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
            """this.src="web-cache/b.heic.jpg\"""",
            """<video controls autoplay src=\\"c.mov\\">""",
            """<video controls autoplay src=\\"web-cache/d.avi.mp4\\">""",
            """this.src="e.jpg\"""",
        ):
            pkunit.pkok(x in r, "missing={} in html={}", x, r)


def test_failed_conversion(monkeypatch):
    from pykern import pkio, pkunit
    from rnpix.pkcli import generate
    import shutil
    import subprocess

    def _convert(args):
        o = args[-1].removeprefix("jpg:")
        pkio.write_text(o, "")
        if "web-cache" in o:
            raise subprocess.CalledProcessError(1, args)

    monkeypatch.setattr(subprocess, "check_call", _convert)
    # the programs need not be installed, because they are not run
    monkeypatch.setattr(shutil, "which", lambda x: x)
    with pkunit.save_chdir_work():
        d = pkio.mkdir_parent("2006/11-02")
        d.join("a.avi").write("")
        d.join("index.txt").write("a.avi A\n")
        with pkio.save_chdir(d):
            with pkunit.pkexcept(subprocess.CalledProcessError):
                generate.default_command()
        pkunit.pkeq([], pkio.sorted_glob(d.join("web-cache", "*")))
