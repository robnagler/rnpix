"""Convert images and movies to what browsers can show

:copyright: Copyright (c) 2026 Robert Nagler.  All Rights Reserved.
:license: http://www.apache.org/licenses/LICENSE-2.0.html
"""

from pykern.pkcollections import PKDict
from pykern.pkdebug import pkdc, pkdlog, pkdp
import os
import PIL.Image
import PIL.ImageOps
import pillow_heif
import pykern.pkio
import re
import rnpix.common
import shutil
import subprocess

# What browsers can show without conversion
BROWSER_MOVIE = re.compile(r"\.(m4v|mov|mp4)$", flags=re.IGNORECASE)
BROWSER_STILL = re.compile(r"\.(gif|jpeg|jpg|png)$", flags=re.IGNORECASE)

_GALLERY_HEIGHT = 600

# Programs which are missing, so that each is reported once
_REPORTED = set()

# Wide enough to mail
_SAVE_WIDTH = 1500

_STILL_LONG_EDGE = 2000

_THUMB_HEIGHT = 200

pillow_heif.register_heif_opener()


class Unavailable(Exception):
    """A file cannot be converted, because a program is missing or it is unreadable"""


def gallery(src, dst):
    """Jpg of an image or the first frame of a movie, larger than `thumb`

    Args:
        src (str): image or movie
        dst (str): jpg to write
    """
    _thumb(src, dst, _GALLERY_HEIGHT, 80, "2")


def movie(src, dst):
    """Convert movie to mp4

    Args:
        src (str): movie
        dst (str): mp4 to write
    """
    _need("ffmpeg")
    _write(
        dst,
        lambda p: subprocess.check_call(
            _ffmpeg(src) + ["-pix_fmt", "yuv420p", "-f", "mp4", p],
        ),
    )


def save(src, dst):
    """Reduced jpg of an image to be mailed, which is never enlarged

    Args:
        src (str): image
        dst (str): jpg to write
    """
    _image(src, dst, quality=92, width=_SAVE_WIDTH)


def still(src, dst):
    """Convert image to a large jpg

    Args:
        src (str): image
        dst (str): jpg to write
    """
    _image(src, dst, long_edge=_STILL_LONG_EDGE, quality=92)


def thumb(src, dst):
    """Small jpg of an image or the first frame of a movie

    Args:
        src (str): image or movie
        dst (str): jpg to write
    """
    _thumb(src, dst, _THUMB_HEIGHT, 50, "4")


def _ffmpeg(src):
    return ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", src]


def _image(src, dst, quality, height=None, long_edge=None, width=None):
    def _convert(image, path):
        try:
            with PIL.Image.open(image) as i:
                _save(i, path)
        except (OSError, PIL.Image.DecompressionBombError) as e:
            # pdf and other formats which only ImageMagick reads
            if not shutil.which("magick"):
                raise Unavailable(f"unable to read image={image}: {e}")
            _magick(image, path)

    def _magick(image, path):
        o = (
            ["-thumbnail", f"x{height}", "-background", "white", "-alpha", "remove"]
            if height
            else ["-resize", f"{width}x>" if width else f"{long_edge}x{long_edge}>"]
        )
        subprocess.check_call(
            ["magick", image + "[0]", *o, "-quality", f"{quality}%", "jpg:" + path],
        )

    def _preview(path):
        """Raw files are shown as the camera or editor previewed them"""
        _need("exiftool")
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

    def _save(image, path):
        i = PIL.ImageOps.exif_transpose(image)
        i.thumbnail(
            (width or long_edge or 1 << 20, height or long_edge or 1 << 20),
        )
        if i.mode in ("RGBA", "LA") or (i.mode == "P" and "transparency" in i.info):
            i = i.convert("RGBA")
            b = PIL.Image.new("RGB", i.size, "white")
            b.paste(i, mask=i.getchannel("A"))
            i = b
        elif i.mode != "RGB":
            i = i.convert("RGB")
        i.save(path, "JPEG", quality=quality)

    if os.path.splitext(src)[1][1:].lower() in rnpix.common.EXIFTOOL_PREVIEW_EXT:
        _write(dst, _preview)
    else:
        _write(dst, lambda p: _convert(src, p))


def _need(program):
    if shutil.which(program):
        return
    if program not in _REPORTED:
        _REPORTED.add(program)
        pkdlog("{} not found; files which need it are shown as placeholders", program)
    raise Unavailable(f"{program} not found")


def _thumb(src, dst, height, quality, qscale):
    if rnpix.common.MOVIE.search(src):
        _need("ffmpeg")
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
    _image(src, dst, quality, height=height)


def _write(dst, writer):
    pykern.pkio.mkdir_parent_only(dst)
    pykern.pkio.atomic_write(dst, writer=lambda p: writer(str(p)))
