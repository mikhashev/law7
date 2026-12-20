"""Offline run of restore_postgresql from docker/restore.sh with docker stubbed.

pg_restore loads no planner statistics, so restore.sh must run ANALYZE on the restored
database after pg_restore. Docker is never called: a stub on PATH records each call's
arguments to a file, and the script's final `main "$@"` is removed before it is sourced.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
RESTORE = ROOT / "docker" / "restore.sh"

pytestmark = pytest.mark.skipif(
    os.name == "nt" or not shutil.which("bash"),
    reason="runs docker/restore.sh, which needs bash on a POSIX system",
)

# Records one line per call; exits 3 on the call whose arguments contain $DOCKER_FAIL_ON.
DOCKER_STUB = """#!/bin/sh
printf '%s\\n' "$*" >> "$DOCKER_LOG"
if [ -n "$DOCKER_FAIL_ON" ]; then
    case "$*" in *"$DOCKER_FAIL_ON"*) exit 3;; esac
fi
exit 0
"""


def _without_main_call(script: Path) -> str:
    """The script's functions, without the final `main "$@"` that would run it."""
    text = script.read_text(encoding="utf-8")
    body, last = text.rstrip("\n").rsplit("\n", 1)
    assert last == 'main "$@"', script
    return body + "\n"


def _restore_postgresql(
    tmp_path: Path, container: str = "", db: str = "", fail_on: str = ""
) -> tuple[subprocess.CompletedProcess, list[str]]:
    """Runs the real restore_postgresql; an empty container or db keeps the script's own."""
    lib = tmp_path / "restore_lib.sh"
    lib.write_text(_without_main_call(RESTORE), encoding="utf-8")
    shims = tmp_path / "bin"
    shims.mkdir()
    for tool in ("docker", "docker-compose", "curl"):
        (shims / tool).write_text(DOCKER_STUB)
        (shims / tool).chmod(0o755)
    log = tmp_path / "docker.log"
    log.write_text("")
    run = subprocess.run(
        [
            "bash",
            "-c",
            'source "$1"\n'
            'BACKUP_PATH="$2"\n'
            '[ -n "$3" ] && POSTGRES_CONTAINER="$3"\n'
            '[ -n "$4" ] && POSTGRES_DB="$4"\n'
            "restore_postgresql",
            "bash",
            str(lib),
            str(tmp_path / "backup"),
            container,
            db,
        ],
        capture_output=True,
        text=True,
        env={
            **os.environ,
            "PATH": str(shims) + os.pathsep + os.environ.get("PATH", ""),
            "DOCKER_LOG": str(log),
            "DOCKER_FAIL_ON": fail_on,
        },
    )
    return run, log.read_text().splitlines()


def _index(calls: list[str], needle: str) -> int:
    found = [i for i, call in enumerate(calls) if needle in call]
    assert len(found) == 1, (needle, calls)
    return found[0]


def test_analyze_runs_on_the_restored_database_after_pg_restore(tmp_path):
    run, calls = _restore_postgresql(tmp_path)
    assert run.returncode == 0, run.stdout + run.stderr
    restore = _index(calls, "pg_restore")
    analyze = _index(calls, "ANALYZE")
    assert analyze > restore, calls
    assert calls[analyze] == (
        "exec law7-postgres psql -U law7 -d law7 -v ON_ERROR_STOP=1 -c ANALYZE;"
    )
    assert "-d law7 " in calls[restore]
    assert "Gathering planner statistics" in run.stdout


def test_analyze_follows_a_non_default_container_and_database(tmp_path):
    run, calls = _restore_postgresql(tmp_path, container="law7-pg-scratch", db="law7_scratch")
    assert run.returncode == 0, run.stdout + run.stderr
    restore = _index(calls, "pg_restore")
    analyze = _index(calls, "ANALYZE")
    assert analyze > restore, calls
    assert calls[analyze].startswith("exec law7-pg-scratch psql -U law7 -d law7_scratch "), calls
    assert "-d law7_scratch " in calls[restore]


def test_a_failed_analyze_lets_the_restore_go_on(tmp_path):
    run, calls = _restore_postgresql(tmp_path, fail_on="ANALYZE")
    assert run.returncode == 0, run.stdout + run.stderr
    assert "ANALYZE failed on database law7" in run.stdout
    assert "PostgreSQL restore completed" not in run.stdout
    assert "without planner statistics" in run.stdout
    # The dump copy inside the container is removed before ANALYZE runs.
    assert _index(calls, "rm -f /tmp/law7.dump") < _index(calls, "ANALYZE"), calls


# The steps main runs, replaced by markers except restore_postgresql itself.
MAIN_STEPS = (
    "check_dependencies",
    "validate_backup",
    "extract_backup",
    "check_required_files",
    "check_containers_running",
    "restore_qdrant",
    "verify_restore",
    "show_summary",
)


def _main(tmp_path: Path, fail_on: str) -> subprocess.CompletedProcess:
    """Runs the real main with every step but restore_postgresql stubbed by a marker."""
    lib = tmp_path / "restore_lib.sh"
    lib.write_text(_without_main_call(RESTORE), encoding="utf-8")
    shims = tmp_path / "bin"
    shims.mkdir()
    for tool in ("docker", "docker-compose", "curl"):
        (shims / tool).write_text(DOCKER_STUB)
        (shims / tool).chmod(0o755)
    log = tmp_path / "docker.log"
    log.write_text("")
    stubs = "".join(f"{step}() {{ echo STEP:{step}; }}\n" for step in MAIN_STEPS)
    return subprocess.run(
        [
            "bash",
            "-c",
            'source "$1"\nBACKUP_PATH="$2"\n' + stubs + "main backup_name",
            "bash",
            str(lib),
            str(tmp_path / "backup"),
        ],
        capture_output=True,
        text=True,
        stdin=subprocess.DEVNULL,
        env={
            **os.environ,
            "PATH": str(shims) + os.pathsep + os.environ.get("PATH", ""),
            "DOCKER_LOG": str(log),
            "DOCKER_FAIL_ON": fail_on,
        },
    )


def test_main_restores_qdrant_and_exits_1_at_the_end_when_analyze_fails(tmp_path):
    run = _main(tmp_path, fail_on="ANALYZE")
    assert run.returncode == 1, run.stdout + run.stderr
    for step in ("restore_qdrant", "verify_restore", "show_summary"):
        assert f"STEP:{step}" in run.stdout, run.stdout
    tail = run.stdout[run.stdout.index("STEP:show_summary") :]
    assert "ANALYZE failed on database law7" in tail, run.stdout


def test_main_exits_0_when_analyze_succeeds(tmp_path):
    run = _main(tmp_path, fail_on="")
    assert run.returncode == 0, run.stdout + run.stderr
    assert "STEP:show_summary" in run.stdout
    assert "ANALYZE failed" not in run.stdout
