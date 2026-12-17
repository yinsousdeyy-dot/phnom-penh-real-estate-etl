"""Create compressed PostgreSQL warehouse backups and prune old snapshots.

Usage:
    python scripts/backup_warehouse.py                  # Uses docker exec pp_realestate_postgres
    python scripts/backup_warehouse.py --keep 14        # Retain newest 14 backups
    python scripts/backup_warehouse.py --local          # Uses local pg_dump CLI directly
"""

from __future__ import annotations

import argparse
import gzip
import os
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import List

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.config import PROJECT_ROOT as _ROOT  # noqa: E402 (loads .env)

DEFAULT_BACKUP_DIR = _ROOT / "data" / "backups"


def prune_old_backups(backup_dir: Path, keep: int = 7, pattern: str = "*.sql.gz") -> List[Path]:
    """Delete oldest backup files beyond `keep` newest (sorted by filename descending)."""
    if keep < 1 or not backup_dir.exists():
        return []
    files = sorted(backup_dir.glob(pattern), key=lambda p: p.name, reverse=True)
    removed: List[Path] = []
    for old_file in files[keep:]:
        old_file.unlink()
        removed.append(old_file)
    return removed


def create_backup(
    backup_dir: Path = DEFAULT_BACKUP_DIR,
    container_name: str = "pp_realestate_postgres",
    use_local_pg_dump: bool = False,
    keep: int = 7,
) -> Path:
    """Dump the PostgreSQL warehouse database to a gzip-compressed SQL file."""
    pg_user = os.getenv("POSTGRES_USER", "etl_admin")
    pg_password = os.getenv("POSTGRES_PASSWORD", "")
    pg_db = os.getenv("POSTGRES_DB", "phnom_penh_realestate")
    pg_host = os.getenv("POSTGRES_HOST", "localhost")
    pg_port = os.getenv("POSTGRES_PORT", "5432")

    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    final_path = backup_dir / f"{pg_db}_{stamp}.sql.gz"
    tmp_path = backup_dir / f".{pg_db}_{stamp}.sql.gz.tmp"

    env = os.environ.copy()
    if pg_password:
        env["PGPASSWORD"] = pg_password

    if use_local_pg_dump:
        if not shutil.which("pg_dump"):
            raise FileNotFoundError("`pg_dump` not found on PATH. Install PostgreSQL client tools or omit --local.")
        cmd = ["pg_dump", "-h", pg_host, "-p", pg_port, "-U", pg_user, "-d", pg_db, "--clean", "--if-exists"]
    else:
        if not shutil.which("docker"):
            raise FileNotFoundError("`docker` not found on PATH. Start Docker or pass --local.")
        cmd = [
            "docker",
            "exec",
            "-e",
            f"PGPASSWORD={pg_password}",
            container_name,
            "pg_dump",
            "-U",
            pg_user,
            "-d",
            pg_db,
            "--clean",
            "--if-exists",
        ]

    try:
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
        assert proc.stdout is not None and proc.stderr is not None
        with gzip.open(tmp_path, "wb") as gz_out:
            shutil.copyfileobj(proc.stdout, gz_out)
        stderr_text = proc.stderr.read().decode("utf-8", errors="replace").strip()
        return_code = proc.wait()
        if return_code != 0:
            raise RuntimeError(f"pg_dump failed (exit {return_code}): {stderr_text}")
        os.replace(tmp_path, final_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()

    prune_old_backups(backup_dir, keep=keep, pattern=f"{pg_db}_*.sql.gz")
    return final_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Create a compressed PostgreSQL warehouse backup.")
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_BACKUP_DIR, help="Backup directory")
    parser.add_argument("--container", default="pp_realestate_postgres", help="PostgreSQL Docker container name")
    parser.add_argument("--local", action="store_true", help="Use local pg_dump instead of docker exec")
    parser.add_argument("--keep", type=int, default=7, help="Number of newest backups to keep")
    args = parser.parse_args()

    out_path = create_backup(
        backup_dir=args.out_dir,
        container_name=args.container,
        use_local_pg_dump=args.local,
        keep=args.keep,
    )
    size_kb = out_path.stat().st_size / 1024.0
    print(f"Backup created: {out_path} ({size_kb:.1f} KB, retaining newest {args.keep})")


if __name__ == "__main__":
    main()
