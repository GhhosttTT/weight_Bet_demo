"""Private check-in photos live on the same volume for uploads, reads and erasure."""
from pathlib import Path


UPLOAD_ROOT = Path(__file__).resolve().parents[1] / "uploads" / "checkins"
PREFIX = "/uploads/checkins/"


def local_photo_path(check_in_id: str, photo_url: str | None) -> Path | None:
    if not photo_url or not photo_url.startswith(PREFIX):
        return None
    name = photo_url[len(PREFIX):]
    # A record can refer only to its own server-generated upload. Never follow
    # user-supplied paths or a symlink to a different record's photo.
    if not name.startswith(f"{check_in_id}_") or Path(name).name != name or "\x00" in name:
        return None
    path = UPLOAD_ROOT / name
    return None if path.is_symlink() else path
