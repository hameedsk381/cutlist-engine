"""Test environment setup.

Runs before any test module imports cutlist_engine. The engine loads a
repo-root .env if present (for API tokens etc.) — tests must be hermetic and
never depend on a developer's local secrets, so disable that loading here.
"""
import os

os.environ.setdefault("CUTLIST_NO_DOTENV", "1")
os.environ.pop("CUTLIST_API_TOKEN", None)
os.environ.setdefault("CUTLIST_RATE_LIMIT", "off")  # tests sign up many times from one address

# Password hashing is slow on purpose, and most tests sign somebody up. The cheapest setting
# keeps real bcrypt hashes while the suite runs; the app itself uses the library's default.
import bcrypt  # noqa: E402

_real_gensalt = bcrypt.gensalt
bcrypt.gensalt = lambda rounds=4, prefix=b"2b": _real_gensalt(4, prefix)

# Each test rebuilds its tables, and most of the suite's time was SQLite waiting for the disk.
# These databases are thrown away, so they do not need to survive a power cut.
from sqlalchemy import event  # noqa: E402
from sqlalchemy.engine import Engine  # noqa: E402


@event.listens_for(Engine, "connect")
def _no_disk_waits(connection, _record):
    if type(connection).__module__.startswith("sqlite3"):
        connection.execute("PRAGMA synchronous=OFF")
        connection.execute("PRAGMA journal_mode=MEMORY")
