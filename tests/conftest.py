"""pytest fixtures

:copyright: Copyright (c) 2026 Robert Nagler.  All Rights Reserved.
:license: http://www.apache.org/licenses/LICENSE-2.0.html
"""

import pytest


@pytest.fixture(autouse=True)
def _rnpix_root(monkeypatch, request):
    """A test never sees the archive of whoever runs it"""
    from pykern import pkunit

    monkeypatch.setenv(
        "RNPIX_ROOT",
        str(pkunit.test_path_to_work_dir(str(request.path))),
    )
