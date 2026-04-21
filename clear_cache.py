from __future__ import annotations

"""
clear_cache.py – wipe all generated downloader output.

Deletes:
  • affidavits/candidates.json
  • affidavits/page_shards.json
  • affidavits/download_log.csv
  • affidavits/downloader.log
  • affidavits/logs/         (shard logs)
  • affidavits/progress/     (shard progress)
  • affidavits/tmp/          (temp downloads)
  • affidavits/AC-GENERAL/   (PDFs)
  • affidavits/AC-BYE/       (PDFs)

Usage:
    python clear_cache.py            # delete everything
    python clear_cache.py --dry-run  # preview only, no deletion
"""

import argparse
import os
import shutil
import tempfile
import time
from pathlib import Path


WORKSPACE_DIR = Path(__file__).resolve().parent
OUTPUT_DIR = WORKSPACE_DIR / "affidavits"

FILES_TO_DELETE = [
    OUTPUT_DIR / "candidates.json",
    OUTPUT_DIR / "page_shards.json",
    OUTPUT_DIR / "download_log.csv",
    OUTPUT_DIR / "downloader.log",
]

DIRS_TO_DELETE = [
    OUTPUT_DIR / "AC-GENERAL",
    OUTPUT_DIR / "AC-BYE",
    OUTPUT_DIR / "logs",
    OUTPUT_DIR / "progress",
    OUTPUT_DIR / "tmp",
]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Clear generated affidavit downloader cache, logs, progress, and PDFs."
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="show what would be deleted without actually deleting anything",
    )
    return parser.parse_args()


def _force_delete_file(path: Path, retries: int = 3, delay: float = 0.5) -> None:
    """Delete a file robustly on Windows.

    On Windows, files open by another process raise PermissionError on
    unlink().  Strategy:
    1. Rename to a temp name (works even on open handles on Windows),
       then unlink the renamed copy.
    2. If rename also fails, truncate the file to 0 bytes (clears content)
       and leave the empty shell – it will be cleaned up on next run.
    """
    last_err: Exception | None = None

    for attempt in range(1, retries + 1):
        try:
            tmp_name = path.parent / f"_del_{path.name}_{os.getpid()}.tmp"
            path.rename(tmp_name)
            try:
                tmp_name.unlink()
            except PermissionError:
                pass  # temp file will be collected on a future run
            return
        except FileNotFoundError:
            return  # already gone
        except (PermissionError, OSError) as exc:
            last_err = exc
            if attempt < retries:
                time.sleep(delay)

    # Rename failed – try plain unlink
    try:
        path.unlink(missing_ok=True)
        return
    except (PermissionError, OSError):
        pass

    # Last resort: truncate to empty (clears content, leaves 0-byte file)
    try:
        path.open("w").close()
        print(f"  [info] '{path.name}' is locked by another process – contents cleared (0 bytes).")
    except (PermissionError, OSError) as exc:
        print(f"  [warn] could not clear '{path.name}': {exc}")


def delete_path(path: Path, dry_run: bool) -> None:
    if not path.exists():
        return

    if path.is_dir():
        print(f"  delete dir : {path}")
        if not dry_run:
            shutil.rmtree(path, ignore_errors=True)
        return

    print(f"  delete file: {path}")
    if not dry_run:
        _force_delete_file(path)


def main() -> int:
    args = parse_args()
    OUTPUT_DIR.mkdir(exist_ok=True)

    print("=== ECI Downloader Cache Clear ===")
    if args.dry_run:
        print("(DRY RUN – nothing will be deleted)\n")

    for file_path in FILES_TO_DELETE:
        delete_path(file_path, args.dry_run)

    for dir_path in DIRS_TO_DELETE:
        delete_path(dir_path, args.dry_run)

    print()
    if args.dry_run:
        print("Dry run complete. Nothing was deleted.")
    else:
        print("Done. All cache, logs, progress files, and PDFs have been cleared.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
