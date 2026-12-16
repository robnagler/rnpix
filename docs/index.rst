Welcome to rnpix
=================

Photo library tools

rnpix works on an archive of photos organized as ``YYYY/MM-DD`` day
directories. Each day directory has an ``index.txt`` which captions
the images. Captions are never changed by rnpix.

Demo
----

https://rnpix.github.io shows the static mode (legacy, see below) on
public domain images from NASA on The Commons. Enter words
(e.g. Apollo), years (e.g. 1973), months (e.g. 196812), or days
(e.g. 19730208). The source for the demo is
https://github.com/rnpix/rnpix.github.io.

Local server mode
-----------------

Thumbnails and converted images are made with Pillow, which reads heic with
pillow-heif, so nothing else needs to be installed for photos. ``exiftool``
is needed for ``rnpix meta`` and for the previews inside raw files, and
``ffmpeg`` for movie thumbnails and for movies which browsers cannot play.
``magick`` is used only for formats which Pillow cannot read. A file which
cannot be converted is shown as a placeholder, and a jpg, gif, or png is
sent as it is.

The local server searches a SQLite database and makes thumbnails on demand
in a cache outside the archive. It does not need ``index.html`` or ``200/``.
Set ``$RNPIX_ROOT`` to the archive.

* ``rnpix meta`` writes ``meta.json`` in each day directory, with exif data,
  keywords from Claude (``haiku``) or a local Ollama model, and embeddings
  of the captions from Ollama (``nomic-embed-text``).
* ``rnpix db build`` builds ``$RNPIX_ROOT/rnpix.sqlite`` from ``index.txt``
  and ``meta.json``. Only days which changed are rebuilt.
* ``rnpix server`` serves the search at http://localhost:1625. Words match
  whole words, the search box suggests completions, and a query which
  matches no words is searched by meaning.
* ``rnpix db query`` searches from the command line.

Static mode
-----------

Static mode is legacy. It is kept working, but new features go into local
server mode, which is the preferred way to use rnpix. Static mode needs no
server, and the pages can be copied to any web host.

* ``rnpix generate`` writes an ``index.html`` and ``200/`` thumbnails in
  each day directory.
* ``rnpix indexer`` writes ``rnpix-index.js`` from the captions. The
  JavaScript search on the home page reads it.

.. autosummary::
   :toctree: _autosummary
   :recursive:

.. toctree::
   :maxdepth: 2

   rnpix
   modules

Indices and tables
==================

* :ref:`genindex`
* :ref:`modindex`
* :ref:`search`
