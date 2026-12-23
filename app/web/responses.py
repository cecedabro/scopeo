import hashlib
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent.parent
TEMPLATES_DIR = APP_DIR / "templates"


def _static_version() -> str:
    """Changes with any static file. Addresses carry it, so a browser can keep the files for good and
    still gets the new ones after an update."""
    files = sorted((APP_DIR / "static").iterdir())
    return hashlib.sha256(b"".join(f.read_bytes() for f in files)).hexdigest()[:10]


STATIC_VERSION = _static_version()
