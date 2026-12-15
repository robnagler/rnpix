"""Local Ollama server, which is started if it is not running

:copyright: Copyright (c) 2026 Robert Nagler.  All Rights Reserved.
:license: http://www.apache.org/licenses/LICENSE-2.0.html
"""

from pykern.pkcollections import PKDict
from pykern.pkdebug import pkdc, pkdlog, pkdp
import math
import pykern.pkjson
import subprocess
import threading
import time
import urllib.error
import urllib.request

EMBED_MODEL = "nomic-embed-text"

_BATCH = 64

_URL = "http://localhost:11434/api/"


class Server:
    """Ollama server, which is started on first use and stopped on exit"""

    def __init__(self):
        self._lock = threading.Lock()
        self._process = None
        self._ready = False

    def __enter__(self):
        return self

    def __exit__(self, *args):
        if self._process:
            self._process.terminate()
            self._process.wait()

    def embed(self, texts, kind):
        """Embed texts as vectors of length 1, so that a dot product is the cosine

        Args:
            texts (list): strings
            kind (str): "document" for what is searched, "query" for what is searched for

        Returns:
            list: a list of floats for each text
        """
        rv = []
        for i in range(0, len(texts), _BATCH):
            # the model is trained to expect the kind of text as a prefix
            for v in self.post(
                "embed",
                PKDict(
                    input=[f"search_{kind}: {t}" for t in texts[i : i + _BATCH]],
                    model=EMBED_MODEL,
                ),
            ).embeddings:
                n = math.sqrt(sum(x * x for x in v))
                rv.append([x / n for x in v])
        return rv

    def post(self, endpoint, payload):
        self._start()
        try:
            with urllib.request.urlopen(
                urllib.request.Request(
                    _URL + endpoint,
                    data=pykern.pkjson.dump_bytes(payload),
                    headers={"Content-Type": "application/json"},
                ),
            ) as r:
                return pykern.pkjson.load_any(r.read())
        except OSError:
            # it may have stopped, so the next call checks again
            self._ready = False
            raise

    def _is_up(self):
        try:
            with urllib.request.urlopen(_URL + "version"):
                return True
        except urllib.error.URLError:
            return False

    def _start(self):
        if self._ready:
            return
        # requests are in threads; the rest wait until the first has Ollama up
        with self._lock:
            if self._ready:
                return
            if not self._is_up():
                self._launch()
            self._ready = True

    def _launch(self):
        pkdlog("starting ollama serve")
        p = subprocess.Popen(
            ["ollama", "serve"],
            stderr=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
        )
        for _ in range(100):
            if self._is_up():
                self._process = p
                return
            if p.poll() is not None:
                break
            time.sleep(0.1)
        # so that a later request tries again
        p.terminate()
        p.wait()
        raise AssertionError(
            f"ollama serve did not start exit={p.returncode}; run it to see why"
        )
