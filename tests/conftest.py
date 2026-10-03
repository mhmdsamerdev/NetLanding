import os
import tempfile

import pytest

# database.py reads these at import time
os.environ["NETLANDING_DATA_DIR"] = tempfile.mkdtemp(prefix="netlanding-test-")
os.environ.pop("NETLANDING_DB_URL", None)


@pytest.fixture
def client():
    """API client on an empty database (default USD settings, no snapshots)."""
    from fastapi.testclient import TestClient
    from helpers import reset_db

    from netlanding.main import app

    reset_db()
    return TestClient(app)
