"""test meta

:copyright: Copyright (c) 2026 Robert Nagler.  All Rights Reserved.
:license: http://www.apache.org/licenses/LICENSE-2.0.html
"""

import os
import pytest
import shutil
import struct


@pytest.mark.skipif(shutil.which("exiftool") is None, reason="exiftool not available")
def test_default_command(monkeypatch):
    from pykern import pkio, pkjson, pkunit
    from pykern.pkcollections import PKDict
    from pykern.pkdebug import pkdp
    from rnpix import common
    from rnpix.pkcli import indexer, meta
    import contextlib
    import io
    import subprocess
    import urllib.request

    captions = []
    embedded = []

    @contextlib.contextmanager
    def _urlopen(request):
        if isinstance(request, str):
            yield io.BytesIO()
            return
        d = pkjson.load_any(request.data)
        if request.full_url.endswith("/embed"):
            embedded.extend(d.input)
            # not of length 1, so that the vector is seen to be made so
            yield io.BytesIO(
                pkjson.dump_bytes(PKDict(embeddings=[[3, 4]] * len(d.input)))
            )
            return
        captions.append(d.prompt.split("Caption: ")[1])
        yield io.BytesIO(
            pkjson.dump_bytes(
                PKDict(
                    response='{"nouns": [{"categories": ["Bird", "water bird"], "noun": "pelican"}]}',
                ),
            ),
        )

    monkeypatch.setattr(urllib.request, "urlopen", _urlopen)
    with pkunit.save_chdir_work():
        monkeypatch.setenv("RNPIX_ROOT", os.getcwd())
        d = pkio.mkdir_parent("2006/11-02")
        for n in ("a.jpg", "b.jpg", "raw.jpg", "unindexed.jpg"):
            pkunit.data_dir().join("1.jpg").copy(d.join(n))
        for a in (
            ("-Rating=4", "a.xmp"),
            ("-time:all=", "-Model=", "b.jpg"),
            ("-time:all=", "-Model=other", "raw.jpg"),
        ):
            subprocess.check_call(
                ["exiftool", "-q", "-overwrite_original", *a[:-1], d.join(a[-1])],
            )
        # exiftool will not write a jpg named dng
        d.join("raw.jpg").rename(d.join("b.dng"))
        d.join("index.txt").write(
            "a.jpg A brown pelican\nb.jpg ?\nmissing.jpg A heron\n",
        )
        meta.default_command(model="qwen3:8b")
        m = common.meta_read(d)
        pkunit.pkeq(["a.jpg", "b.jpg", "missing.jpg"], sorted(m))
        pkunit.pkeq(4, m["a.jpg"].rating)
        pkunit.pkeq(["a.jpg", "a.xmp"], sorted(m["a.jpg"].files))
        pkunit.pkeq(["bird", "water"], m["a.jpg"].keywords)
        pkunit.pkeq("other", m["b.jpg"].camera)
        pkunit.pkeq("2006-11-02T12:00:00", m["b.jpg"].date)
        pkunit.pkeq(["b.dng", "b.jpg"], sorted(m["b.jpg"].files))
        pkunit.pkeq(["A brown pelican", "A heron"], captions)
        pkunit.pkeq(
            ["search_document: A brown pelican", "search_document: A heron"], embedded
        )
        pkunit.pkeq(common.embedding_pack([0.6, 0.8]), m["a.jpg"].embedding)
        pkunit.pkeq(
            common.embedding_blob(m["a.jpg"].embedding), struct.pack("<2e", 0.6, 0.8)
        )
        pkunit.pkok("embedding" not in m["b.jpg"], "no caption, so no embedding")
        meta.default_command(model="qwen3:8b")
        pkunit.pkeq(2, len(captions))
        pkunit.pkeq(2, len(embedded))
        subprocess.check_call(
            ["exiftool", "-q", "-overwrite_original", "-Rating=5", d.join("a.xmp")],
        )
        meta.default_command(model="qwen3:8b")
        pkunit.pkeq(5, common.meta_read(d)["a.jpg"].rating)
        pkunit.pkeq(2, len(captions))
        d.join("index.txt").write("a.jpg A white pelican\n")
        meta.default_command(model="qwen3:8b")
        pkunit.pkeq("A white pelican", captions[-1])
        d.join("index.txt").write("a.jpg ?\n")
        meta.default_command(model="qwen3:8b")
        # nothing of the caption is left to be found by
        pkunit.pkeq(
            [],
            [
                k
                for k in ("caption", "embedding", "keywords")
                if k in common.meta_read(d)["a.jpg"]
            ],
        )
        d.join("index.txt").write("a.jpg A white pelican\n")
        meta.default_command(model="qwen3:8b")
        pkunit.pkeq("search_document: A white pelican", embedded[-1])
        pkunit.pkeq(5, common.meta_read(d)["a.jpg"].rating)
        indexer.default_command()
        pkunit.pkok(
            '"bird":[0]' in pkio.read_text("rnpix-index.js"),
            "keyword not in rnpix-index.js",
        )


def test_claude(monkeypatch):
    from pykern import pkjson, pkunit
    from pykern.pkcollections import PKDict
    from rnpix.pkcli import meta
    import subprocess

    def _run(args, **kwargs):
        pkunit.pkeq("claude", args[0])
        pkunit.pkeq({"0": "A pelican", "1": "A dog"}, pkjson.load_any(kwargs["input"]))
        return subprocess.CompletedProcess(
            args,
            0,
            stdout=pkjson.dump_bytes(
                PKDict(
                    structured_output=PKDict(
                        images=[
                            PKDict(id="1", keywords=["pet"]),
                            PKDict(id="0", keywords=["Bird", "sea bird"]),
                        ],
                    ),
                ),
            ),
        )

    monkeypatch.setattr(subprocess, "run", _run)
    pkunit.pkeq(
        {"A dog": ["pet"], "A pelican": ["bird", "sea"]},
        meta._Claude("haiku").keywords(["A pelican", "A dog"]),
    )


def test_cli_model(monkeypatch):
    from pykern import pkcli, pkio, pkjson, pkunit
    from pykern.pkcollections import PKDict
    from rnpix import common
    import rnpix.ollama
    import subprocess

    def _run(*args, **kwargs):
        if args[0][0] != "claude":
            return r(*args, **kwargs)
        pkunit.pkeq("haiku", args[0][args[0].index("--model") + 1])
        return subprocess.CompletedProcess(
            args[0],
            0,
            stdout=pkjson.dump_bytes(
                PKDict(
                    structured_output=PKDict(
                        images=[PKDict(id="0", keywords=["bird"])],
                    ),
                ),
            ),
        )

    r = subprocess.run
    monkeypatch.setattr(subprocess, "run", _run)
    monkeypatch.setattr(
        rnpix.ollama.Server, "embed", lambda self, texts, kind: [[1.0]] * len(texts)
    )
    with pkunit.save_chdir_work():
        d = pkio.mkdir_parent("x/2006/11-02")
        d.join("index.txt").write("a.jpg A pelican\n")
        pkunit.pkeq(0, pkcli.main("rnpix", ["rnpix", "meta", "--model", "haiku", "x"]))
        pkunit.pkeq(["bird"], common.meta_read(d)["a.jpg"].keywords)


def test_start_ollama(monkeypatch):
    from pykern import pkio, pkunit
    import contextlib
    import rnpix.ollama
    import urllib.error
    import urllib.request

    @contextlib.contextmanager
    def _urlopen(url):
        if not os.path.exists("started"):
            raise urllib.error.URLError("refused")
        yield

    monkeypatch.setattr(urllib.request, "urlopen", _urlopen)
    with pkunit.save_chdir_work():
        pkio.write_text("ollama", "#!/bin/sh\ntouch started\nexec sleep 60\n")
        os.chmod("ollama", 0o755)
        monkeypatch.setenv("PATH", os.getcwd() + os.pathsep + os.environ["PATH"])
        with rnpix.ollama.Server() as o:
            o._start()
            p = o._process
        pkunit.pkok(p.returncode is not None, "ollama not stopped")


@pytest.mark.skipif(
    shutil.which("ollama") is None
    or not os.path.exists(
        os.path.expanduser(
            "~/.ollama/models/manifests/registry.ollama.ai/library/qwen3/8b",
        ),
    ),
    reason="ollama qwen3:8b not available",
)
def test_real_ollama():
    from pykern import pkunit
    from rnpix.pkcli import meta
    import rnpix.ollama

    with rnpix.ollama.Server() as o:
        c = "A brown pelican flying past a motorboat"
        k = meta._Ollama(o, "qwen3:8b").keywords([c])[c]
    pkunit.pkok("bird" in k, "bird not in keywords={}", k)


@pytest.mark.skipif(
    shutil.which("ollama") is None
    or not os.path.exists(
        os.path.expanduser(
            "~/.ollama/models/manifests/registry.ollama.ai/library/nomic-embed-text",
        ),
    ),
    reason="ollama nomic-embed-text not available",
)
def test_real_embedding():
    from pykern import pkunit
    import rnpix.ollama

    with rnpix.ollama.Server() as o:
        q, p, t = o.embed(["bird"], "query") + o.embed(
            ["A brown pelican flying past a motorboat", "Kids eating tacos"],
            "document",
        )
    pkunit.pkok(
        sum(x * y for x, y in zip(q, p)) > sum(x * y for x, y in zip(q, t)),
        "pelican is not closer to bird than tacos",
    )


@pytest.mark.skipif(shutil.which("exiftool") is None, reason="exiftool not available")
def test_exif_fallbacks(monkeypatch):
    from pykern import pkio, pkunit
    from rnpix import common
    from rnpix.pkcli import meta
    import subprocess

    def _image(path, *args):
        x = d.join("x.jpg")
        pkunit.data_dir().join("1.jpg").copy(x)
        subprocess.check_call(
            ["exiftool", "-q", "-overwrite_original", "-time:all=", "-Model=", x],
        )
        subprocess.check_call(["exiftool", "-q", "-overwrite_original", *args, x])
        x.rename(d.join(path))

    with pkunit.save_chdir_work():
        d = pkio.mkdir_parent("2006/11-02")
        monkeypatch.setenv("RNPIX_ROOT", os.getcwd())
        _image("created.jpg", "-CreateDate=2006:11:02 08:09:10")
        _image("zero.jpg", "-CreateDate=0000:00:00 00:00:00")
        _image("late.jpg", "-Rating=1")
        d.join("index.txt").write("created.jpg ?\nzero.jpg ?\nlate.jpg ?\n")
        meta.default_command()
        m = common.meta_read(d)
        pkunit.pkeq("2006-11-02T08:09:10", m["created.jpg"].date)
        pkunit.pkeq("2006-11-02T12:00:00", m["zero.jpg"].date)
        _image("late.dng", "-Model=late")
        meta.default_command()
        pkunit.pkeq("late", common.meta_read(d)["late.jpg"].get("camera"))


def test_claude_error(monkeypatch):
    from pykern import pkjson, pkunit
    from pykern.pkcollections import PKDict
    from rnpix.pkcli import meta
    import subprocess

    def _reply(code, stdout):
        def _run(args, **kwargs):
            if kwargs.get("check") and code:
                raise subprocess.CalledProcessError(code, args)
            return subprocess.CompletedProcess(args, code, stdout=stdout)

        monkeypatch.setattr(subprocess, "run", _run)

    e = pkjson.dump_bytes(PKDict(is_error=True, result="usage limit reached"))
    for c, o, x in (
        (1, e, "exit=1 message=usage limit reached"),
        (0, e, "exit=0 message=usage limit reached"),
        (2, b"not json", "exit=2 message=not json"),
    ):
        _reply(c, o)
        with pkunit.pkexcept(x):
            meta._Claude("haiku").keywords(["A pelican"])


def test_start_ollama_threads(monkeypatch):
    from pykern import pkio, pkunit
    import contextlib
    import rnpix.ollama
    import threading
    import urllib.error
    import urllib.request

    @contextlib.contextmanager
    def _urlopen(url):
        if not os.path.exists("started"):
            raise urllib.error.URLError("refused")
        yield

    monkeypatch.setattr(urllib.request, "urlopen", _urlopen)
    with pkunit.save_chdir_work():
        pkio.write_text(
            "ollama",
            "#!/bin/sh\necho x >> launches\nsleep 1\ntouch started\nexec sleep 60\n",
        )
        os.chmod("ollama", 0o755)
        monkeypatch.setenv("PATH", os.getcwd() + os.pathsep + os.environ["PATH"])
        with rnpix.ollama.Server() as o:
            ready = []

            def _start():
                o._start()
                # a request which returns is one whose server is up
                ready.append(os.path.exists("started"))

            t = [threading.Thread(target=_start) for _ in range(4)]
            for x in t:
                x.start()
            for x in t:
                x.join()
            pkunit.pkeq([True] * 4, ready)
            pkunit.pkeq(1, len(pkio.read_text("launches").splitlines()))


def test_interrupted_write(monkeypatch):
    from pykern import pkcli, pkio, pkjson, pkunit
    from pykern.pkcollections import PKDict
    from rnpix import common
    import py.path
    import rnpix.ollama
    import subprocess

    def _run(*args, **kwargs):
        if args[0][0] != "claude":
            return r(*args, **kwargs)
        return subprocess.CompletedProcess(
            args[0],
            0,
            stdout=pkjson.dump_bytes(
                PKDict(
                    structured_output=PKDict(
                        images=[PKDict(id="0", keywords=["bird"])],
                    ),
                ),
            ),
        )

    r = subprocess.run
    monkeypatch.setattr(subprocess, "run", _run)
    monkeypatch.setattr(
        rnpix.ollama.Server, "embed", lambda self, texts, kind: [[1.0]] * len(texts)
    )
    with pkunit.save_chdir_work():
        d = pkio.mkdir_parent("x/2006/11-02")
        d.join("index.txt").write("a.jpg A pelican\n")
        pkcli.main("rnpix", ["rnpix", "meta", "x"])
        before = d.join(common.META_FILE).read()
        d.join("index.txt").write("a.jpg A heron\n")
        with monkeypatch.context() as m:
            # an interrupt after the new contents are written, before they replace
            m.setattr(
                py.path.local,
                "rename",
                lambda *a, **k: (_ for _ in ()).throw(KeyboardInterrupt()),
            )
            with pytest.raises(KeyboardInterrupt):
                pkcli.main("rnpix", ["rnpix", "meta", "x"])
        pkunit.pkeq(before, d.join(common.META_FILE).read())
        pkunit.pkeq(
            ["index.txt", common.META_FILE], sorted(x.basename for x in d.listdir())
        )
