"""Start a throwaway PostgreSQL server in a temporary folder, and remove it afterwards."""
from __future__ import annotations

import glob
import os
import shutil
import subprocess
import tempfile
from contextlib import contextmanager
from pathlib import Path

import psycopg

SETTINGS = {
    "listen_addresses": "", "shared_buffers": "1GB", "work_mem": "64MB", "max_wal_size": "8GB",
    "autovacuum": "off",                        # nothing may run in the background during a timing
    "max_parallel_workers_per_gather": "0",     # one core, so plans are compared like for like
    "jit": "off", "track_io_timing": "off",
}


def find_bin() -> Path | None:
    """The folder holding initdb and pg_ctl, newest version first."""
    versions = sorted(glob.glob("/usr/lib/postgresql/*/bin"), key=lambda p: float(p.split("/")[-2]), reverse=True)
    on_path = shutil.which("pg_ctl")
    for folder in versions + ([str(Path(on_path).parent)] if on_path else []):
        if (Path(folder) / "initdb").exists():
            return Path(folder)
    return None


@contextmanager
def server():
    """Yield a connection. PostgreSQL refuses to run as root, so root hands over to the postgres user."""
    binaries = find_bin()
    if binaries is None:
        raise RuntimeError("PostgreSQL is not installed (on Ubuntu: sudo apt install postgresql)")
    home = Path(tempfile.mkdtemp(prefix="pglab-", dir="/tmp"))
    as_user = ["runuser", "-u", "postgres", "--"] if os.geteuid() == 0 else []
    if as_user:
        shutil.chown(home, "postgres")

    def call(*command: str) -> None:
        subprocess.run([*as_user, *command], check=True, stdout=subprocess.DEVNULL, cwd=home)

    options = " ".join(f"-c {k}='{v}'" for k, v in SETTINGS.items()) + f" -k {home}"
    try:
        call(str(binaries / "initdb"), "-D", f"{home}/data", "-U", "lab", "-A", "trust", "--no-sync")
        call(str(binaries / "pg_ctl"), "-D", f"{home}/data", "-l", f"{home}/log", "-w", "-o", options, "start")
        try:
            with psycopg.connect(host=str(home), user="lab", dbname="postgres", autocommit=True) as con:
                yield con
        finally:
            call(str(binaries / "pg_ctl"), "-D", f"{home}/data", "-m", "immediate", "stop")
    finally:
        shutil.rmtree(home, ignore_errors=True)
