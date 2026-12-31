"""test render

:copyright: Copyright (c) 2026 Robert Nagler.  All Rights Reserved.
:license: http://www.apache.org/licenses/LICENSE-2.0.html
"""


def test_sizes():
    from pykern import pkunit
    from rnpix import render
    import PIL.Image

    def _size(path):
        with PIL.Image.open(path) as i:
            return i.format, i.mode, i.size

    with pkunit.save_chdir_work():
        PIL.Image.new("RGB", (1200, 800), "blue").save("a.jpg")
        PIL.Image.new("RGB", (4000, 3000), "blue").save("big.png")
        PIL.Image.new("RGB", (100, 50), "blue").save("small.jpg")
        render.thumb("a.jpg", "t.jpg")
        pkunit.pkeq(("JPEG", "RGB", (300, 200)), _size("t.jpg"))
        render.gallery("a.jpg", "g.jpg")
        pkunit.pkeq(("JPEG", "RGB", (900, 600)), _size("g.jpg"))
        render.still("big.png", "s.jpg")
        pkunit.pkeq(("JPEG", "RGB", (2000, 1500)), _size("s.jpg"))
        render.save("big.png", "m.jpg")
        pkunit.pkeq(("JPEG", "RGB", (1500, 1125)), _size("m.jpg"))
        # only the width is limited
        PIL.Image.new("RGB", (1000, 3000), "blue").save("tall.jpg")
        render.save("tall.jpg", "n.jpg")
        pkunit.pkeq(("JPEG", "RGB", (1000, 3000)), _size("n.jpg"))
        # nothing is enlarged
        render.thumb("small.jpg", "u.jpg")
        pkunit.pkeq(("JPEG", "RGB", (100, 50)), _size("u.jpg"))


def test_alpha_and_orientation():
    from pykern import pkunit
    from rnpix import render
    import PIL.Image

    with pkunit.save_chdir_work():
        PIL.Image.new("RGBA", (100, 100), (0, 0, 0, 0)).save("a.png")
        render.thumb("a.png", "t.jpg")
        with PIL.Image.open("t.jpg") as i:
            # transparent is white, not black
            pkunit.pkok(min(i.getpixel((5, 5))) > 250, "pixel={}", i.getpixel((5, 5)))
        i = PIL.Image.new("RGB", (400, 200), "red")
        e = PIL.Image.Exif()
        # rotated a quarter turn when shown
        e[0x0112] = 6
        i.save("r.jpg", exif=e)
        render.still("r.jpg", "s.jpg")
        with PIL.Image.open("s.jpg") as i:
            pkunit.pkeq((200, 400), i.size)


def test_heic():
    from pykern import pkunit
    from rnpix import render
    import PIL.Image
    import pillow_heif

    with pkunit.save_chdir_work():
        PIL.Image.new("RGB", (600, 400), "green").save("a.heic")
        render.thumb("a.heic", "t.jpg")
        with PIL.Image.open("t.jpg") as i:
            pkunit.pkeq(("JPEG", (300, 200)), (i.format, i.size))


def test_unavailable(monkeypatch):
    from pykern import pkio, pkunit
    from rnpix import render
    import shutil

    monkeypatch.setattr(shutil, "which", lambda x: None)
    with pkunit.save_chdir_work():
        pkio.write_text("a.mov", "x")
        pkio.write_text("b.jpg", "not an image")
        for f, c in (
            (render.thumb, "a.mov"),
            (render.gallery, "a.mov"),
            (render.movie, "a.mov"),
            (render.thumb, "b.jpg"),
            (render.still, "b.jpg"),
        ):
            with pkunit.pkexcept(render.Unavailable):
                f(c, "x.out")
        pkunit.pkok(not pkio.py_path("x.out").exists(), "partial output written")
