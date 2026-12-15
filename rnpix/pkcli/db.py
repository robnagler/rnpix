"""build and query the search index

:copyright: Copyright (c) 2026 Robert Nagler.  All Rights Reserved.
:license: http://www.apache.org/licenses/LICENSE-2.0.html
"""

from pykern.pkcollections import PKDict
from pykern.pkdebug import pkdc, pkdlog, pkdp
import rnpix.common
import rnpix.database


def build(*dirs, db_path=None):
    """Replace the database with the days of dirs

    Args:
        dirs (str): roots to search [$RNPIX_ROOT]
        db_path (str): database [$RNPIX_ROOT/rnpix.sqlite]
    """
    rnpix.database.build(dirs or [rnpix.common.root()], db_path)


def query(
    *words, camera=None, db_path=None, km=10, limit=10, min_rating=None, near=None
):
    """Find day folders matching all words, most recent first

    A word which is a year, month, or day (2006, 200611, 20061102) matches
    the date of the folder.

    Args:
        words (str): each must be in some caption or keyword of the folder
        camera (str): only images whose camera contains this
        db_path (str): database [$RNPIX_ROOT/rnpix.sqlite]
        km (float): distance for near [10]
        limit (int): folders to show [10]
        min_rating (int): only images rated at least this
        near (str): only images within km of "latitude,longitude"

    Returns:
        str: one line for each folder, with its best matching image and caption
    """
    return "\n".join(
        f"{v.date} {v.name}: {v.caption}"
        for v in rnpix.database.search(
            words,
            db_path,
            camera=camera,
            km=km,
            limit=limit,
            min_rating=min_rating,
            near=near,
        )
    )
