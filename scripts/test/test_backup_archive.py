"""Offline run of docker/backup.sh with its database and Qdrant steps stubbed.

The archive that backup.sh packs must hold every file docker/check-backup.sh requires,
including the environment template (issue #178: the template was copied after the archive
was packed). Docker, PostgreSQL and Qdrant are not used: the steps that talk to them write
small placeholder files instead, and check-backup.sh's own verify_required_files reads the
archive.
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
import tarfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
DOCKER = ROOT / "docker"

pytestmark = pytest.mark.skipif(
    os.name == "nt" or not all(shutil.which(tool) for tool in ("bash", "tar", "sha256sum")),
    reason="runs docker/backup.sh, which needs bash, tar and sha256sum on a POSIX system",
)

# Replaces the steps of main() that need Docker, PostgreSQL or Qdrant.
STUBS = """
check_dependencies() { :; }
check_containers_running() { :; }
check_public_dump_guard() { :; }
get_db_stats() { echo "N/A|N/A|N/A"; }
backup_postgresql() {
    mkdir -p "${BACKUP_PATH}/postgresql"
    echo "placeholder dump" > "${BACKUP_PATH}/postgresql/${POSTGRES_DB}.dump"
}
backup_qdrant() {
    mkdir -p "${BACKUP_PATH}/qdrant"
    echo "placeholder snapshot" > "${BACKUP_PATH}/qdrant/${QDRANT_COLLECTION}.snapshot"
}
"""


def _without_main_call(script: Path) -> str:
    """The script's functions, without the final `main "$@"` that would run it."""
    text = script.read_text(encoding="utf-8")
    body, last = text.rstrip("\n").rsplit("\n", 1)
    assert last == 'main "$@"', script
    return body + "\n"


def _required_files() -> list[str]:
    """The list verify_required_files in check-backup.sh checks."""
    text = (DOCKER / "check-backup.sh").read_text(encoding="utf-8")
    block = re.search(r"local required_files=\((.*?)\)", text, re.S)
    assert block
    return re.findall(r'"([^"]+)"', block.group(1))


def _run_backup(tmp_path: Path, with_template: bool) -> Path:
    """Runs backup.sh main() in a copy of the repository layout; returns the archive."""
    docker = tmp_path / "docker"
    docker.mkdir()
    (docker / "backup_lib.sh").write_text(
        _without_main_call(DOCKER / "backup.sh"), encoding="utf-8"
    )
    if with_template:
        shutil.copyfile(ROOT / ".env.example", tmp_path / ".env.example")
    # If main() gains a step the stubs miss, it fails here instead of reaching real services.
    shims = tmp_path / "bin"
    shims.mkdir()
    for tool in ("docker", "curl"):
        (shims / tool).write_text(f"#!/bin/sh\necho '{tool} called offline' >&2\nexit 97\n")
        (shims / tool).chmod(0o755)
    run = subprocess.run(
        ["bash", "-c", 'source "$1"\n' + STUBS + "main", "bash", str(docker / "backup_lib.sh")],
        capture_output=True,
        text=True,
        env={
            **os.environ,
            "LAW7_BACKUP_DB": "law7",
            "PATH": str(shims) + os.pathsep + os.environ.get("PATH", ""),
        },
    )
    assert run.returncode == 0, run.stdout + run.stderr
    archives = list((docker / "backups").glob("law7_backup_*.tar.gz"))
    assert len(archives) == 1, archives
    return archives[0]


def _check_required_files(archive: Path) -> subprocess.CompletedProcess:
    """Runs verify_required_files from check-backup.sh against the archive."""
    lib = archive.parent / "check_lib.sh"
    lib.write_text(_without_main_call(DOCKER / "check-backup.sh"), encoding="utf-8")
    return subprocess.run(
        ["bash", "-c", 'source "$1"\nBACKUP_FILE="$2"\nverify_required_files', "bash"]
        + [str(lib), str(archive)],
        capture_output=True,
        text=True,
        # check-backup.sh unpacks into mktemp -d; keep that inside the test's directory.
        env={**os.environ, "TMPDIR": str(archive.parent)},
    )


def _members(archive: Path) -> set[str]:
    with tarfile.open(archive) as tar:
        root = archive.name.removesuffix(".tar.gz")
        return {name.removeprefix(root + "/") for name in tar.getnames()}


def test_the_archive_contains_the_env_template_and_passes_check_backup(tmp_path):
    archive = _run_backup(tmp_path, with_template=True)
    assert ".env.example" in _members(archive)
    check = _check_required_files(archive)
    assert check.returncode == 0, check.stdout + check.stderr
    assert "All required files are present." in check.stdout


def test_the_archive_holds_every_required_file_and_matches_its_checksum(tmp_path):
    archive = _run_backup(tmp_path, with_template=True)
    required = _required_files()
    assert ".env.example" in required
    assert set(required) <= _members(archive)
    recorded = archive.with_name(archive.name + ".sha256").read_text(encoding="utf-8").split()
    assert recorded == [hashlib.sha256(archive.read_bytes()).hexdigest(), archive.name]


def test_check_backup_still_reports_a_missing_template(tmp_path):
    """Without a template to copy, backup.sh still finishes and the check names what is missing."""
    archive = _run_backup(tmp_path, with_template=False)
    assert ".env.example" not in _members(archive)
    check = _check_required_files(archive)
    assert check.returncode == 1
    assert "[MISSING] .env.example" in check.stdout + check.stderr


def _db_stats(tmp_path: Path) -> subprocess.CompletedProcess:
    """Runs the real get_db_stats with docker and curl answering as the services would."""
    lib = tmp_path / "backup_lib.sh"
    lib.write_text(_without_main_call(DOCKER / "backup.sh"), encoding="utf-8")
    shims = tmp_path / "bin"
    shims.mkdir()
    # psql -t prints the count with leading spaces; the collection info is one JSON line.
    (shims / "docker").write_text(
        "#!/bin/sh\ncase \"$*\" in\n"
        "  *documents*) echo '  1136605';;\n"
        "  *code_article_versions*) echo '    6234';;\n"
        "  *) exit 97;;\nesac\n"
    )
    (shims / "curl").write_text(
        "#!/bin/sh\necho '{\"result\":{\"status\":\"green\",\"indexed_vectors_count\":0,"
        "\"points_count\":265,\"segments_count\":4},\"status\":\"ok\"}'\n"
    )
    for tool in ("docker", "curl"):
        (shims / tool).chmod(0o755)
    return subprocess.run(
        ["bash", "-c", 'source "$1"\nget_db_stats', "bash", str(lib)],
        capture_output=True,
        text=True,
        env={**os.environ, "PATH": str(shims) + os.pathsep + os.environ.get("PATH", "")},
    )


def test_db_stats_prints_only_the_counts_line(tmp_path):
    """The README table is built from this stdout: a log line in it broke every row."""
    run = _db_stats(tmp_path)
    assert run.returncode == 0, run.stderr
    assert run.stdout == "1136605|6234|265\n"
    assert "Gathering database statistics" in run.stderr
