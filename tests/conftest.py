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

    from netlanding import backup, models
    from netlanding.database import SessionLocal
    from netlanding.main import app

    with SessionLocal() as db:
        for m in (models.Entry, models.Source, models.BankAccount, models.Settings):
            db.query(m).delete()
        db.add(models.Settings(base_currency="USD"))
        db.commit()
    for p in backup.backups_dir().iterdir():
        p.unlink()
    return TestClient(app)
