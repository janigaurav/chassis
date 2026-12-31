"""Application instance locking and port availability checks."""

from __future__ import annotations

import os
import signal
import socket
from pathlib import Path

import psutil

from app.core.exceptions import InstanceAlreadyRunningError, PortConflictError


def read_running_pid(pid_file: Path) -> int | None:
    """Return PID from pid_file if that process is currently running, else None."""
    if not pid_file.is_file():
        return None
    try:
        raw = pid_file.read_text(encoding="utf-8").strip()
        pid = int(raw)
    except (OSError, ValueError):
        return None

    if pid <= 0 or not psutil.pid_exists(pid):
        return None
    try:
        if psutil.Process(pid).status() == psutil.STATUS_ZOMBIE:
            return None
    except psutil.Error:
        return None
    return pid


def ensure_single_instance(pid_file: Path) -> None:
    """Verify no active Chassis instance owns pid_file; clear stale locks."""
    running_pid = read_running_pid(pid_file)
    if running_pid is not None and running_pid != os.getpid():
        raise InstanceAlreadyRunningError(running_pid)
    if pid_file.exists():
        pid_file.unlink(missing_ok=True)


def write_pid_file(pid_file: Path) -> None:
    pid_file.parent.mkdir(parents=True, exist_ok=True)
    pid_file.write_text(str(os.getpid()), encoding="utf-8")


def remove_pid_file(pid_file: Path) -> None:
    pid_file.unlink(missing_ok=True)


def ensure_port_available(host: str, port: int, setting_name: str = "app.port") -> None:
    """Check whether a TCP port can be bound before launching the server."""
    try:
        addr_infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise PortConflictError(host, port, setting_name=setting_name) from exc

    family, socktype, proto, _, sockaddr = addr_infos[0]
    with socket.socket(family, socktype, proto) as sock:
        if os.name == "nt":
            if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        else:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind(sockaddr)
        except OSError as exc:
            raise PortConflictError(host, port, setting_name=setting_name) from exc


def stop_pid(pid_file: Path, timeout_seconds: float = 5.0) -> bool:
    """Gracefully terminate a running Chassis process and its managed children."""
    pid = read_running_pid(pid_file)
    if pid is None:
        remove_pid_file(pid_file)
        return False

    try:
        proc = psutil.Process(pid)
        children = proc.children(recursive=True)
    except psutil.NoSuchProcess:
        remove_pid_file(pid_file)
        return False

    if os.name == "nt":
        # Windows SIGTERM hard-terminates the parent without running lifespan cleanup,
        # so terminate child runtimes (e.g., llama-server) before terminating the parent.
        for child in children:
            try:
                child.terminate()
            except psutil.NoSuchProcess:
                pass
        _, alive_children = psutil.wait_procs(children, timeout=3.0)
        for child in alive_children:
            try:
                child.kill()
            except psutil.NoSuchProcess:
                pass
        proc.terminate()
    else:
        try:
            os.kill(pid, signal.SIGTERM)
        except OSError:
            proc.terminate()

    try:
        proc.wait(timeout=timeout_seconds)
    except psutil.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=2.0)

    if os.name != "nt" and children:
        _, alive_children = psutil.wait_procs(children, timeout=2.0)
        for child in alive_children:
            try:
                child.kill()
            except psutil.NoSuchProcess:
                pass

    remove_pid_file(pid_file)
    return True
