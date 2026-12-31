"""Tests for CLI commands, PID locking, and port conflict detection."""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import psutil
import pytest

from app.cli import _build_parser, main
from app.core.exceptions import InstanceAlreadyRunningError, PortConflictError
from app.core.lifecycle import ensure_port_available, ensure_single_instance, stop_pid


def test_cli_defaults_to_start() -> None:
    args = _build_parser().parse_args([])
    assert args.command is None


def test_cli_version(capsys: pytest.CaptureFixture[str]) -> None:
    code = main(["version"])
    captured = capsys.readouterr()
    assert code == 0
    assert "chassis 0.1.0" in captured.out


def test_instance_lock_detects_active_pid(tmp_path: Path) -> None:
    pid_file = tmp_path / "chassis.pid"
    # Use a distinct live PID (parent process) to simulate another running instance.
    other_pid = os.getppid()
    if other_pid == os.getpid():
        pytest.skip("Parent PID matches current PID in this runner")
    pid_file.write_text(str(other_pid), encoding="utf-8")

    with pytest.raises(InstanceAlreadyRunningError):
        ensure_single_instance(pid_file)


def test_stale_pid_file_is_cleaned(tmp_path: Path) -> None:
    pid_file = tmp_path / "chassis.pid"
    pid_file.write_text("99999999", encoding="utf-8")
    ensure_single_instance(pid_file)
    assert not pid_file.exists()


def test_port_conflict_raises_clear_error() -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as occupied:
        occupied.bind(("127.0.0.1", 0))
        occupied.listen(1)
        port = occupied.getsockname()[1]

        with pytest.raises(PortConflictError):
            ensure_port_available("127.0.0.1", port)


def test_stop_pid_terminates_child_process_tree(tmp_path: Path) -> None:
    parent_script = (
        "import subprocess, sys, time; "
        "c = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)']); "
        "time.sleep(60)"
    )
    parent = subprocess.Popen([sys.executable, "-c", parent_script])
    try:
        deadline = time.monotonic() + 5.0
        children: list[psutil.Process] = []
        ps_parent = psutil.Process(parent.pid)
        while time.monotonic() < deadline:
            children = ps_parent.children(recursive=True)
            if children:
                break
            time.sleep(0.1)
        assert len(children) >= 1
        child_pid = children[0].pid

        pid_file = tmp_path / "chassis.pid"
        pid_file.write_text(str(parent.pid), encoding="utf-8")

        assert stop_pid(pid_file) is True
        assert not pid_file.exists()
        assert not psutil.pid_exists(parent.pid)
        assert not psutil.pid_exists(child_pid)
    finally:
        if parent.poll() is None:
            parent.kill()
            parent.wait(timeout=2)
