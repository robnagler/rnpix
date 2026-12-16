"""Convert images and movies to what browsers can show

:copyright: Copyright (c) 2026 Robert Nagler.  All Rights Reserved.
:license: http://www.apache.org/licenses/LICENSE-2.0.html
"""

from pykern.pkcollections import PKDict
from pykern.pkdebug import pkdc, pkdlog, pkdp
import os
import pykern.pkio
import re
import rnpix.common
import subprocess

# What browsers can show without conversion
BROWSER_MOVIE = re.compile(r"\.(m4v|mov|mp4)$", flags=re.IGNORECASE)
BROWSER_STILL = re.compile(r"\.(gif|jpeg|jpg|png)$", flags=re.IGNORECASE)

_GALLERY_HEIGHT = "600"

_THUMB_HEIGHT = "200"

# The temporary names of atomic_write do not give the format, so commands must


def gallery(src, dst):
    """Jpg for the rows of a day, larger than thumb

    Args:
        src (str): image or movie
        dst (str): jpg to write
    """
    _thumb(src, dst, _GALLERY_HEIGHT, "80%", "2")


def movie(src, dst):
    """Convert movie to mp4

    Args:
        src (str): movie
        dst (str): mp4 to write
    """
    _write(
        dst,
        lambda p: subprocess.check_call(
            _ffmpeg(src) + ["-pix_fmt", "yuv420p", "-f", "mp4", p],
        ),
    )


def still(src, dst):
    """Convert image to a large jpg

    Args:
        src (str): image
        dst (str): jpg to write
    """
    _magick(src, dst, ["-resize", "2000x2000>"])


def thumb(src, dst):
    """Small jpg of an image or the first frame of a movie

    Args:
        src (str): image or movie
        dst (str): jpg to write
    """
    _thumb(src, dst, _THUMB_HEIGHT, "50%", "4")


def _ffmpeg(src):
    return ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", src]


def _magick(src, dst, options):
    def _convert(image, path):
        subprocess.check_call(["magick", image + "[0]", *options, "jpg:" + path])

    def _preview(path):
        """Raw files are shown as the camera or editor previewed them"""
        j = path + "-preview.jpg"
        try:
            pykern.pkio.py_path(j).write_binary(
                subprocess.check_output(["exiftool", "-b", "-PreviewImage", src]),
            )
            # the preview does not always say how it is rotated
            subprocess.check_call(
                ["exiftool", "-q", "-overwrite_original", "-TagsFromFile", src]
                + ["-Orientation", j],
            )
            _convert(j, path)
        finally:
            pykern.pkio.unchecked_remove(j)

    if os.path.splitext(src)[1][1:].lower() in rnpix.common.EXIFTOOL_PREVIEW_EXT:
        _write(dst, _preview)
    else:
        _write(dst, lambda p: _convert(src, p))


def _thumb(src, dst, height, quality, qscale):
    if rnpix.common.MOVIE.search(src):
        _write(
            dst,
            lambda p: subprocess.check_call(
                _ffmpeg(src)
                # qscale is 1-31 with 1 best
                + ["-frames:v", "1", "-qscale:v", qscale]
                + ["-vf", f"scale=-1:{height}", "-f", "mjpeg", p],
            ),
        )
        return
    _magick(
        src,
        dst,
        ["-thumbnail", "x" + height, "-quality", quality]
        + ["-background", "white", "-alpha", "remove"],
    )


def _write(dst, writer):
    pykern.pkio.mkdir_parent_only(dst)
    pykern.pkio.atomic_write(dst, writer=lambda p: writer(str(p)))
