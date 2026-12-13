"""Give the complete static module tree a new URL when its contents change."""

from hashlib import sha256
from pathlib import Path

STATIC_DIRECTORY = Path(__file__).resolve().parents[1] / "static"


def asset_version() -> str:
    fingerprint = sha256()
    for asset in sorted(STATIC_DIRECTORY.rglob("*")):
        if asset.is_file():
            fingerprint.update(asset.relative_to(STATIC_DIRECTORY).as_posix().encode())
            fingerprint.update(b"\0")
            fingerprint.update(asset.read_bytes())
            fingerprint.update(b"\0")
    return fingerprint.hexdigest()[:16]


ASSET_VERSION = asset_version()
