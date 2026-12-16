"""Directory of converted files limited in size, least recently used removed first

:copyright: Copyright (c) 2026 Robert Nagler.  All Rights Reserved.
:license: http://www.apache.org/licenses/LICENSE-2.0.html
"""

from pykern.pkcollections import PKDict
from pykern.pkdebug import pkdc, pkdlog, pkdp
import os
import pykern.pkio
import threading
import time

# Files are removed down to this fraction of the limit, so trimming is not needed again soon
_LOW_WATER = 0.8

# Seconds between scans of the directory
_MIN_INTERVAL = 60

# The names atomic_write gives files which are being written
_TMP = "pkio-tmp"


class Cache:
    """Files under a directory, the oldest by access time removed over a limit

    Access time is set by `use`, not by the operating system, which may not
    update it. Modification time is left alone, because it says whether the
    file is older than the image it came from.

    Args:
        root (str): directory of the files
        limit (int): bytes
        min_interval (float): seconds between scans [60]
    """

    def __init__(self, root, limit, min_interval=_MIN_INTERVAL):
        self.root = str(root)
        self.limit = int(limit)
        self._min_interval = min_interval
        self._lock = threading.Lock()
        self._next = 0

    def path(self, *names):
        return os.path.join(self.root, *names)

    def trim(self, keep=None):
        """Remove least recently used files if over the limit

        Args:
            keep (str): file which is never removed
        """
        with self._lock:
            if time.time() < self._next:
                return
            self._next = time.time() + self._min_interval
            files, total = self._scan()
            if total <= self.limit:
                return
            for atime, size, p in sorted(files):
                if total <= self.limit * _LOW_WATER:
                    break
                if p == keep:
                    continue
                pykern.pkio.unchecked_remove(p)
                total -= size
                self._remove_empty(os.path.dirname(p))

    def use(self, path):
        """Mark path as just used"""
        os.utime(path, (time.time(), os.path.getmtime(path)))

    def _remove_empty(self, d):
        try:
            if d != self.root:
                os.rmdir(d)
        except OSError:
            pass

    def _scan(self):
        files = []
        total = 0
        for d, _, names in os.walk(self.root):
            for n in names:
                if _TMP in n:
                    continue
                p = os.path.join(d, n)
                try:
                    s = os.stat(p)
                except OSError:
                    continue
                files.append((s.st_atime, s.st_size, p))
                total += s.st_size
        return files, total
