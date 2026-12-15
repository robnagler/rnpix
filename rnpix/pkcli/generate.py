"""Generate html site

:copyright: Copyright (c) 2016 Robert Nagler.  All Rights Reserved.
:license: http://www.apache.org/licenses/LICENSE-2.0.html
"""

from pykern import pkcli
from pykern import pkio
from pykern.pkdebug import pkdp, pkdlog
import glob
import html
import os
import os.path
import py.path
import re
import subprocess
import rnpix.common

# for f in *.jpg; do magick -resize x200 -quality 50% $f t\
#    /$f; done
# https://github.com/cebe/js-search

# What browsers can show without conversion
_BROWSER_MOVIE = re.compile(r"\.(m4v|mov|mp4)$", flags=re.IGNORECASE)
_BROWSER_STILL = re.compile(r"\.(gif|jpeg|jpg|png)$", flags=re.IGNORECASE)

_DIR_RE = re.compile(r"/(\d{4})/(\d\d)-(\d\d)$")

_MM_DD = "[0-9][0-9]-[0-9][0-9]"
_YYYY_MM_DD = "[0-9][0-9][0-9][0-9]/" + _MM_DD

_HTML = """<html>
<head>
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<link rel="stylesheet" type="text/css" href="../../rnpix/package_data/static/rnpix.css">
<title>{title}</title>
</head>
<body class="rnpix_day">
<span class="rnpix_head"><span class="rnpix_title">{title}</span><a class="rnpix_button" href="../../index.html">Search</a></span>
{body}
</body>
</html>
"""

_IMG_HTML = (
    "<figure><img src='{thumb}' onclick='{onclick}' />"
    + "<figcaption>{caption}</figcaption></figure>\n"
)

_LINE_RE = re.compile(r"^(.+?):?\s+(.+)")

_INDEX_FILE = "index.html"


def default_command(force=False):
    """Generate index.html files in mm-dd subdirectories

    Args:
        force (bool): force thumbs and indexes even if they exist
    """
    if _DIR_RE.search(os.getcwd()):
        _one_dir(force)
    else:
        dirs = list(glob.iglob(_MM_DD))
        if not dirs:
            dirs = list(glob.iglob(_YYYY_MM_DD))
            if not dirs:
                pkcli.command_error("no directories matching YYYY or MM-DD")
        for d in sorted(dirs):
            with pkio.save_chdir(d):
                _one_dir(force)


def _index_parser(lines, err, force):
    body = ""
    for l in lines:
        if l.startswith("#"):
            continue
        m = _LINE_RE.search(l)
        if not m:
            if re.search(r"\S", l):
                err("invalid line: " + l)
            continue
        i = m.group(1)
        body += _IMG_HTML.format(
            caption=html.escape(m.group(2)),
            onclick=_onclick(i, force),
            thumb=_thumb(i, force),
        )
    return body


def _onclick(image, force):
    v = _view(image, force)
    if rnpix.common.MOVIE.search(image):
        return f'this.outerHTML="<video controls autoplay src=\\"{v}\\"></video>"'
    return f'this.src="{v}"'


def _one_dir(force):
    d = os.getcwd()

    def err(msg):
        pkdlog("{}: {}".format(d, msg))

    m = _DIR_RE.search(d)
    if not m:
        err("directory does not match date format")
        return
    title = "{:d}/{:d}/{:d}".format(int(m.group(2)), int(m.group(3)), int(m.group(1)))
    try:
        with open("index.txt") as f:
            lines = list(f)
    except IOError:
        err("no index.txt")
        return
    body = _index_parser(lines, err, force)
    with open(_INDEX_FILE, "w") as f:
        f.write(_HTML.format(title=title, body=body))


def _thumb(image, force):
    """Returns larger size"""
    width = "200"
    quality = "50"
    t = re.sub(r"\w+$", "jpg", image)
    if os.path.exists(t):
        image = t
    t = os.path.join(width, t)
    if force or not os.path.exists(t):
        d = pkio.mkdir_parent(py.path.local(t).dirname)
        try:
            if rnpix.common.MOVIE.search(image):
                subprocess.check_call(
                    [
                        "ffmpeg",
                        "-y",
                        "-i",
                        image,
                        "-frames:v",
                        "1",
                        "-qscale:v",
                        # qscale is 1-31 with 1 best
                        "4",
                        "-vf",
                        f"scale=-1:{width}",
                        "-hide_banner",
                        "-loglevel",
                        "error",
                        t,
                    ]
                )
            else:
                subprocess.check_call(
                    [
                        "magick",
                        image + "[0]",
                        "-thumbnail",
                        "x" + width,
                        "-quality",
                        quality + "%",
                        "-background",
                        "white",
                        "-alpha",
                        "remove",
                        t,
                    ]
                )
        except Exception:
            pkdlog("file={} thumb={} dir={}", image, t, d)
            raise
    return t


def _view(image, force):
    """File shown on click, converted if browsers cannot show image"""

    def _convert(ext, args, prefix):
        # full name of image, so that x.avi and x.mts do not collide
        t = os.path.join("web-cache", f"{image}.{ext}")
        if force or not os.path.exists(t):
            pkio.mkdir_parent("web-cache")
            # prefix or args give the format, because the temporary name does not
            pkio.atomic_write(
                t,
                writer=lambda p: subprocess.check_call(args + [prefix + str(p)]),
            )
        return t

    if rnpix.common.MOVIE.search(image):
        if _BROWSER_MOVIE.search(image):
            return image
        return _convert(
            "mp4",
            ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", image]
            + ["-pix_fmt", "yuv420p", "-f", "mp4"],
            "",
        )
    if _BROWSER_STILL.search(image):
        return image
    if os.path.exists(j := re.sub(r"\w+$", "jpg", image)):
        return j
    return _convert("jpg", ["magick", image + "[0]", "-resize", "2000x2000>"], "jpg:")
