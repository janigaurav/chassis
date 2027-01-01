"""llama.cpp (llama-server) runtime adapter."""

from __future__ import annotations

import logging
import os
import re
import shutil
import subprocess
import threading
import time
from datetime import UTC, datetime
from pathlib import Path

import httpx

from app.core.exceptions import ChassisError
from app.hardware import parse_llama_devices
from app.runtimes.base import (
    RuntimeAdapter,
    RuntimeCapabilities,
    RuntimeHealth,
    RuntimeInfo,
    RuntimeInstanceHandle,
    RuntimeLaunchConfig,
    RuntimeState,
    format_http_endpoint,
)

logger = logging.getLogger("chassis.runtime.llama_cpp")

_VERSION_RE = re.compile(
    r"version:\s*([^\s]+)\s*\(build\s*(\d+),\s*commit\s*([a-f0-9]+)\)",
    re.IGNORECASE,
)
_FLAG_RE = re.compile(r"(?<!\w)(--[a-z0-9][a-z0-9-]*|-[a-zA-Z]{1,4})(?!\w)")


class RuntimeExecutionError(ChassisError):
    """Raised when llama-server cannot be located, configured, or started."""

    def __init__(self, message: str, code: str = "runtime_execution_error") -> None:
        super().__init__(message, code=code)


def find_llama_server(configured_executable: str = "auto") -> Path | None:
    """Locate the llama-server executable safely without shell resolution."""
    if configured_executable and configured_executable != "auto":
        candidate = Path(configured_executable).expanduser()
        if candidate.is_file():
            return candidate.resolve()
        resolved = shutil.which(configured_executable)
        return Path(resolved).resolve() if resolved else None

    on_path = shutil.which("llama-server")
    if on_path:
        return Path(on_path).resolve()

    candidates: list[Path] = []
    if os.name == "nt":
        local_app_data = os.environ.get("LOCALAPPDATA")
        if local_app_data:
            candidates.append(
                Path(local_app_data) / "Microsoft" / "WinGet" / "Links" / "llama-server.exe"
            )
    else:
        candidates.extend(
            [
                Path("/opt/homebrew/bin/llama-server"),
                Path("/usr/local/bin/llama-server"),
                Path("/usr/bin/llama-server"),
            ]
        )

    for candidate in candidates:
        if candidate.is_file():
            return candidate.resolve()
    return None


def parse_version_output(output: str) -> tuple[str | None, str | None]:
    """Extract version and build metadata from `llama-server --version`."""
    match = _VERSION_RE.search(output)
    if match:
        return match.group(1), f"{match.group(2)} ({match.group(3)})"
    for line in output.splitlines():
        cleaned = line.strip()
        if cleaned:
            return cleaned[:64], None
    return None, None


def parse_supported_flags(help_output: str) -> set[str]:
    """Extract CLI flags advertised by `llama-server --help`."""
    flags: set[str] = set()
    for line in help_output.splitlines():
        stripped = line.lstrip()
        if not stripped.startswith("-"):
            continue
        flag_section = re.split(r"\s{2,}(?![-\s])", stripped, maxsplit=1)[0]
        for flag in _FLAG_RE.findall(flag_section):
            flags.add(flag)
    return flags


def _flag_supported(supported_flags: set[str] | None, *candidates: str) -> bool:
    # ``None`` means probing did not run (tests/standalone callers): allow flags.
    # An empty set means probing ran but found no flags, so do not guess.
    if supported_flags is None:
        return True
    return any(flag in supported_flags for flag in candidates)


def build_launch_args(
    executable: Path,
    config: RuntimeLaunchConfig,
    supported_flags: set[str] | None = None,
) -> list[str]:
    """Construct structured llama-server CLI arguments (no shell=True)."""
    if config.model_path is None:
        raise RuntimeExecutionError(
            "llama.cpp requires a local model file path.",
            code="model_file_missing",
        )
    if not config.model_path.is_file():
        raise RuntimeExecutionError(
            f"Model file not found: {config.model_path}",
            code="model_file_missing",
        )

    args: list[str] = [
        str(executable),
        "--model",
        str(config.model_path),
        "--host",
        config.host,
        "--port",
        str(config.port),
        "-c",
        str(config.ctx_size),
        "--parallel",
        str(config.parallel),
    ]

    if config.mmproj_path is not None:
        if not config.mmproj_path.is_file():
            raise RuntimeExecutionError(
                f"Multimodal projector file not found: {config.mmproj_path}",
                code="mmproj_file_missing",
            )
        if _flag_supported(supported_flags, "--mmproj", "-mm"):
            args.extend(["--mmproj", str(config.mmproj_path)])

    if config.n_gpu_layers and _flag_supported(supported_flags, "-ngl", "--n-gpu-layers"):
        args.extend(["-ngl", str(config.n_gpu_layers)])

    if (
        config.device
        and config.device.lower() != "auto"
        and _flag_supported(supported_flags, "-dev", "--device")
    ):
        args.extend(["-dev", config.device])

    if config.flash_attn and _flag_supported(supported_flags, "-fa", "--flash-attn"):
        args.extend(["-fa", config.flash_attn])

    if config.cache_type_k and _flag_supported(supported_flags, "-ctk", "--cache-type-k"):
        args.extend(["-ctk", config.cache_type_k])

    if config.cache_type_v and _flag_supported(supported_flags, "-ctv", "--cache-type-v"):
        args.extend(["-ctv", config.cache_type_v])

    if (
        config.threads
        and config.threads > 0
        and _flag_supported(supported_flags, "-t", "--threads")
    ):
        args.extend(["-t", str(config.threads)])

    if config.fit and _flag_supported(supported_flags, "--fit", "-fit"):
        args.extend(["--fit", config.fit])

    if config.fit_target is not None and _flag_supported(
        supported_flags, "--fit-target", "-fitt"
    ):
        args.extend(["--fit-target", str(config.fit_target)])

    if config.fit_ctx is not None and _flag_supported(supported_flags, "--fit-ctx", "-fitc"):
        args.extend(["--fit-ctx", str(config.fit_ctx)])

    if config.mmproj_offload is False and _flag_supported(supported_flags, "--no-mmproj-offload"):
        args.append("--no-mmproj-offload")
    elif config.mmproj_offload is True and _flag_supported(supported_flags, "--mmproj-offload"):
        args.append("--mmproj-offload")

    if config.image_max_tokens is not None and _flag_supported(
        supported_flags, "--image-max-tokens"
    ):
        args.extend(["--image-max-tokens", str(config.image_max_tokens)])

    if config.reasoning and _flag_supported(supported_flags, "--reasoning", "-rea"):
        args.extend(["--reasoning", config.reasoning])

    if config.embeddings and _flag_supported(supported_flags, "--embeddings", "--embedding"):
        args.append("--embeddings")

    if config.pooling and _flag_supported(supported_flags, "--pooling"):
        args.extend(["--pooling", config.pooling])

    if config.temp is not None and _flag_supported(supported_flags, "--temp", "--temperature"):
        args.extend(["--temp", str(config.temp)])

    if config.top_p is not None and _flag_supported(supported_flags, "--top-p"):
        args.extend(["--top-p", str(config.top_p)])

    if config.top_k is not None and _flag_supported(supported_flags, "--top-k"):
        args.extend(["--top-k", str(config.top_k)])

    if config.min_p is not None and _flag_supported(supported_flags, "--min-p"):
        args.extend(["--min-p", str(config.min_p)])

    if config.presence_penalty is not None and _flag_supported(
        supported_flags, "--presence-penalty"
    ):
        args.extend(["--presence-penalty", str(config.presence_penalty)])

    if config.repeat_penalty is not None and _flag_supported(supported_flags, "--repeat-penalty"):
        args.extend(["--repeat-penalty", str(config.repeat_penalty)])

    if config.spec_type and _flag_supported(supported_flags, "--spec-type"):
        args.extend(["--spec-type", config.spec_type])
        if config.spec_type != "none":
            if config.spec_ngram_mod_n_match is not None and _flag_supported(
                supported_flags, "--spec-ngram-mod-n-match"
            ):
                args.extend(["--spec-ngram-mod-n-match", str(config.spec_ngram_mod_n_match)])
            if config.spec_ngram_mod_n_min is not None and _flag_supported(
                supported_flags, "--spec-ngram-mod-n-min"
            ):
                args.extend(["--spec-ngram-mod-n-min", str(config.spec_ngram_mod_n_min)])
            if config.spec_ngram_mod_n_max is not None and _flag_supported(
                supported_flags, "--spec-ngram-mod-n-max"
            ):
                args.extend(["--spec-ngram-mod-n-max", str(config.spec_ngram_mod_n_max)])

    if config.jinja and _flag_supported(supported_flags, "--jinja"):
        args.append("--jinja")

    return args


def _tail_lines(path: Path, max_lines: int = 20) -> str:
    if not path.is_file():
        return ""
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return ""
    return "\n".join(lines[-max_lines:])


class LlamaCppAdapter(RuntimeAdapter):
    """Supervises local llama-server child processes."""

    def __init__(self, configured_executable: str = "auto", logs_dir: Path | None = None) -> None:
        self.configured_executable = configured_executable
        self.logs_dir = (logs_dir or Path("logs")) / "runtimes"
        self._lock = threading.Lock()
        self._processes: dict[str, subprocess.Popen[bytes]] = {}
        self._handles: dict[str, RuntimeInstanceHandle] = {}
        self._monotonic_start: dict[str, float] = {}
        self._supported_flags_cache: set[str] | None = None
        self._cached_exe_path: Path | None = None

    def _run_probe(self, executable: Path, query_args: list[str]) -> str:
        try:
            completed = subprocess.run(
                [str(executable), *query_args],
                capture_output=True,
                text=True,
                timeout=5,
                check=False,
            )
            return f"{completed.stdout}\n{completed.stderr}".strip()
        except (OSError, subprocess.SubprocessError) as exc:
            logger.warning("llama-server probe %s failed: %s", query_args, exc)
            return ""

    def get_capabilities(self) -> RuntimeCapabilities:
        return RuntimeCapabilities(
            streaming=True,
            tool_calling=True,
            vision=True,
            reasoning=True,
            embeddings=True,
            cancellation=True,
            managed_lifecycle=True,
        )

    def detect(self) -> RuntimeInfo:
        executable = find_llama_server(self.configured_executable)
        if executable is None:
            return RuntimeInfo(
                name="llama.cpp",
                type="llama.cpp",
                available=False,
                capabilities=self.get_capabilities(),
            )

        version_out = self._run_probe(executable, ["--version"])
        version, build = parse_version_output(version_out)

        devices_out = self._run_probe(executable, ["--list-devices"])
        devices, backends = parse_llama_devices(devices_out)

        help_out = self._run_probe(executable, ["--help"])
        supported_flags = parse_supported_flags(help_out) if help_out.strip() else None

        with self._lock:
            self._cached_exe_path = executable
            self._supported_flags_cache = supported_flags

        return RuntimeInfo(
            name="llama.cpp",
            type="llama.cpp",
            available=True,
            version=version,
            build=build,
            executable_path=str(executable),
            devices=devices,
            backends=backends,
            supported_flags=sorted(supported_flags) if supported_flags else [],
            capabilities=self.get_capabilities(),
        )

    def get_version(self) -> str:
        info = self.detect()
        if not info.available:
            return "unavailable"
        return info.version or "unknown"

    def _ensure_executable_and_flags(self) -> tuple[Path, set[str] | None]:
        with self._lock:
            exe = self._cached_exe_path
            flags = self._supported_flags_cache
        if exe is not None and exe.is_file():
            return exe, flags
        info = self.detect()
        if not info.available or not info.executable_path:
            raise RuntimeExecutionError(
                "llama-server executable was not found. Install llama.cpp or set "
                "runtimes.llama_cpp.executable in config.",
                code="runtime_not_installed",
            )
        with self._lock:
            return Path(info.executable_path), self._supported_flags_cache

    def start(self, config: RuntimeLaunchConfig) -> RuntimeInstanceHandle:
        executable, supported_flags = self._ensure_executable_and_flags()
        args = build_launch_args(executable, config, supported_flags)

        log_path = self.logs_dir / f"llama_cpp-{config.instance_id}.log"

        creation_flags = 0
        if os.name == "nt":
            creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)

        try:
            self.logs_dir.mkdir(parents=True, exist_ok=True)
            log_fh = log_path.open("wb")
        except OSError as exc:
            raise RuntimeExecutionError(
                f"Failed to open llama-server log file '{log_path}': {exc}",
                code="runtime_log_error",
            ) from exc
        try:
            proc = subprocess.Popen(
                args,
                stdout=log_fh,
                stderr=subprocess.STDOUT,
                shell=False,
                creationflags=creation_flags,
            )
        except OSError as exc:
            log_fh.close()
            raise RuntimeExecutionError(
                f"Failed to start llama-server: {exc}",
                code="runtime_spawn_failed",
            ) from exc
        finally:
            log_fh.close()

        handle = RuntimeInstanceHandle(
            instance_id=config.instance_id,
            runtime_id=config.runtime_id,
            model_id=config.model_id,
            pid=proc.pid,
            port=config.port,
            host=config.host,
            endpoint=format_http_endpoint(config.host, config.port),
            log_path=log_path,
            command_args=args,
            state=RuntimeState.STARTING,
            started_at=datetime.now(UTC),
        )

        with self._lock:
            self._processes[config.instance_id] = proc
            self._handles[config.instance_id] = handle
            self._monotonic_start[config.instance_id] = time.monotonic()

        logger.info(
            "Started llama-server instance=%s pid=%s port=%s model=%s",
            config.instance_id,
            proc.pid,
            config.port,
            config.model_path.name,
        )
        return handle

    def stop(self, instance_id: str, timeout_seconds: float = 10.0) -> bool:
        with self._lock:
            proc = self._processes.get(instance_id)
            handle = self._handles.get(instance_id)

        if handle is None and proc is None:
            return False

        if handle is not None:
            handle.state = RuntimeState.STOPPING

        if proc is not None and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=timeout_seconds)
            except subprocess.TimeoutExpired:
                logger.warning(
                    "llama-server instance=%s did not exit within %.1fs; killing",
                    instance_id,
                    timeout_seconds,
                )
                proc.kill()
                proc.wait(timeout=3.0)

        if handle is not None:
            handle.exit_code = proc.returncode if proc is not None else handle.exit_code
            handle.state = RuntimeState.STOPPED

        with self._lock:
            self._processes.pop(instance_id, None)
            self._monotonic_start.pop(instance_id, None)
            stopped_ids = [
                key
                for key, item in self._handles.items()
                if item.state in (RuntimeState.STOPPED, RuntimeState.FAILED)
            ]
            for stale_id in stopped_ids[:-20]:
                self._handles.pop(stale_id, None)

        logger.info("Stopped llama-server instance=%s", instance_id)
        return True

    def stop_all(self, timeout_seconds: float = 10.0) -> None:
        with self._lock:
            active_ids = list(self._processes.keys())
        for instance_id in active_ids:
            self.stop(instance_id, timeout_seconds=timeout_seconds)

    def health(self, instance_id: str) -> RuntimeHealth:
        with self._lock:
            proc = self._processes.get(instance_id)
            handle = self._handles.get(instance_id)
            started_mono = self._monotonic_start.get(instance_id, 0.0)

        if handle is None:
            return RuntimeHealth(state=RuntimeState.STOPPED, detail="Instance not tracked")

        if handle.state == RuntimeState.STOPPED:
            return RuntimeHealth(
                state=RuntimeState.STOPPED,
                pid=handle.pid,
                port=handle.port,
                exit_code=handle.exit_code,
            )

        if proc is not None:
            rc = proc.poll()
            if rc is not None:
                handle.exit_code = rc
                tail = _tail_lines(handle.log_path, max_lines=8)
                handle.last_error = f"Process exited with code {rc}" + (
                    f": {tail}" if tail else ""
                )
                handle.state = RuntimeState.FAILED
                return RuntimeHealth(
                    state=RuntimeState.FAILED,
                    detail=handle.last_error,
                    pid=handle.pid,
                    port=handle.port,
                    exit_code=rc,
                )

        health_url = f"{handle.endpoint}/health"
        try:
            response = httpx.get(health_url, timeout=1.5)
            if response.status_code == 200:
                handle.state = RuntimeState.READY
                return RuntimeHealth(
                    state=RuntimeState.READY,
                    http_status=200,
                    detail="ready",
                    pid=handle.pid,
                    port=handle.port,
                )
            if response.status_code == 503:
                handle.state = RuntimeState.LOADING
                return RuntimeHealth(
                    state=RuntimeState.LOADING,
                    http_status=503,
                    detail="Loading model",
                    pid=handle.pid,
                    port=handle.port,
                )
            handle.state = RuntimeState.UNHEALTHY
            handle.last_error = f"Unexpected health status HTTP {response.status_code}"
            return RuntimeHealth(
                state=RuntimeState.UNHEALTHY,
                http_status=response.status_code,
                detail=handle.last_error,
                pid=handle.pid,
                port=handle.port,
            )
        except httpx.RequestError as exc:
            elapsed = time.monotonic() - started_mono
            still_alive = proc is not None and proc.poll() is None
            if (
                still_alive
                and elapsed < 120.0
                and handle.state in (RuntimeState.STARTING, RuntimeState.LOADING)
            ):
                return RuntimeHealth(
                    state=RuntimeState.STARTING,
                    detail="Waiting for llama-server HTTP listener",
                    pid=handle.pid,
                    port=handle.port,
                )
            handle.state = RuntimeState.UNHEALTHY
            handle.last_error = str(exc)
            return RuntimeHealth(
                state=RuntimeState.UNHEALTHY,
                detail=handle.last_error,
                pid=handle.pid,
                port=handle.port,
            )

    def get_endpoint(self, instance_id: str) -> str:
        with self._lock:
            handle = self._handles.get(instance_id)
        if handle is None:
            raise RuntimeExecutionError(
                f"Runtime instance '{instance_id}' not found",
                code="instance_not_found",
            )
        return handle.endpoint

    def get_handle(self, instance_id: str) -> RuntimeInstanceHandle | None:
        with self._lock:
            return self._handles.get(instance_id)
