"""Create a backend-only ECS archive. No environment or signing files are included."""
import argparse
import gzip
import sys
import tarfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
REQUIRED = (
    ".dockerignore", "docker-compose.production.yml", "backend/Dockerfile",
    "backend/requirements.txt", "backend/admin/index.html", "backend/alembic.ini",
    "backend/alembic/env.py", "backend/scripts/release_preflight.py", "backend/app/main.py",
    "backend/web/delete-account.html",
)


def package(root, stream):
    sources = {root / name for name in REQUIRED}
    sources.update((root / "backend/app").rglob("*.py"))
    versions = list((root / "backend/alembic/versions").glob("*.py"))
    if not versions:
        raise ValueError("No database migrations found")
    sources.update(versions)
    with gzip.GzipFile(fileobj=stream, mode="wb", filename="", mtime=0) as gz:
        with tarfile.open(fileobj=gz, mode="w|", format=tarfile.PAX_FORMAT) as archive:
            for path in sorted(sources):
                name = path.relative_to(root)
                if path.resolve(strict=True) != path or not path.is_file():
                    raise ValueError(f"Expected a regular file, without symlinks: {name}")
                hidden = any(
                    part.startswith(".") or part in {"__pycache__", "uploads", "logs"}
                    for part in name.parts
                )
                if hidden and name.as_posix() != ".dockerignore":
                    raise ValueError(f"Unexpected source path: {name}")
                info = tarfile.TarInfo(name.as_posix())
                info.size = path.stat().st_size
                with path.open("rb") as source:
                    archive.addfile(info, source)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="New .tar.gz file, or - to stream to SSH")
    destination = parser.parse_args().output
    if str(destination) == "-":
        package(ROOT, sys.stdout.buffer)
    else:
        with destination.open("xb") as output:
            package(ROOT, output)
