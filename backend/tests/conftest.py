"""Test settings, applied before any app module is imported.

Tests use a throwaway SQLite directory and never a real database, provider or model.
"""

import os
import tempfile

os.environ["DATA_DIR"] = tempfile.mkdtemp(prefix="researchdesk-tests-")
for name in ("DATABASE_URL", "POSTGRES_URL", "VERCEL"):
    os.environ.pop(name, None)
