"""Command-line interface for Chassis."""

from __future__ import annotations

import argparse
import asyncio
import sys
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path

import uvicorn

from app import __version__
from app.core.config import ChassisConfig, load_config
from app.core.exceptions import ChassisError, ConfigurationError
from app.core.lifecycle import (
    ensure_port_available,
    ensure_single_instance,
    read_running_pid,
    remove_pid_file,
    stop_pid,
    write_pid_file,
)
from app.gateway.app import create_gateway_app
from app.main import create_app


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="chassis",
        description=(
            "Chassis: manage local models (llama.cpp, Ollama), cloud GPUs, and remote "
            "OpenAI-compatible providers through one local OpenAI-compatible gateway"
        ),
    )
    parser.add_argument("--config", type=Path, default=None, help="Optional YAML config override")

    subparsers = parser.add_subparsers(dest="command", required=False)

    start_parser = subparsers.add_parser("start", help="Start the local Chassis server")
    start_parser.add_argument("--host", type=str, default=None, help="Override bind host")
    start_parser.add_argument("--port", type=int, default=None, help="Override bind port")
    start_parser.add_argument(
        "--open", action="store_true", help="Open the local dashboard in the default browser"
    )

    subparsers.add_parser("stop", help="Stop a running local Chassis server")
    subparsers.add_parser("status", help="Show Chassis local server status")
    subparsers.add_parser("version", help="Print Chassis version")
    return parser


async def _wait_and_open_browser(
    control_server: uvicorn.Server,
    gateway_server: uvicorn.Server,
    dashboard_url: str,
) -> None:
    """Open the dashboard only after both servers are listening."""
    for _ in range(150):
        if control_server.started and gateway_server.started:
            webbrowser.open(dashboard_url)
            return
        if control_server.should_exit or gateway_server.should_exit:
            return
        await asyncio.sleep(0.1)


async def _serve_dual_servers(
    config: ChassisConfig,
    *,
    open_browser: bool = False,
    dashboard_url: str = "",
) -> None:
    control_app = create_app(config)
    control_app.state.gateway_active = True
    gateway_app = create_gateway_app(config, shared_app=control_app)

    control_server = uvicorn.Server(
        uvicorn.Config(
            control_app,
            host=config.app.host,
            port=config.app.port,
            log_level=config.app.log_level.lower(),
        )
    )
    gateway_server = uvicorn.Server(
        uvicorn.Config(
            gateway_app,
            host=config.gateway.host,
            port=config.gateway.port,
            log_level=config.app.log_level.lower(),
        )
    )

    control_task = asyncio.create_task(control_server.serve())
    while not control_server.started and not control_task.done():
        await asyncio.sleep(0.02)
    if control_task.done():
        await control_task
        return
    gateway_task = asyncio.create_task(gateway_server.serve())
    browser_task: asyncio.Task[None] | None = None
    if open_browser and dashboard_url:
        browser_task = asyncio.create_task(
            _wait_and_open_browser(control_server, gateway_server, dashboard_url)
        )
    try:
        done, pending = await asyncio.wait(
            {control_task, gateway_task},
            return_when=asyncio.FIRST_COMPLETED,
        )
        if browser_task is not None and not browser_task.done():
            browser_task.cancel()
        control_server.should_exit = True
        gateway_server.should_exit = True
        for task in pending:
            await task
        for task in done:
            exc = task.exception()
            if exc is not None:
                raise exc
    except BaseException:
        if browser_task is not None and not browser_task.done():
            browser_task.cancel()
        control_server.should_exit = True
        gateway_server.should_exit = True
        await asyncio.gather(control_task, gateway_task, return_exceptions=True)
        raise


def _format_url_host(host: str, for_client_probe: bool = False) -> str:
    cleaned = host.strip()
    if for_client_probe and cleaned in ("0.0.0.0", "::"):
        return "127.0.0.1"
    if ":" in cleaned and not cleaned.startswith("["):
        return f"[{cleaned}]"
    return cleaned


def _cmd_start(args: argparse.Namespace) -> int:
    config = load_config(config_path=args.config)
    host_override = getattr(args, "host", None)
    port_override = getattr(args, "port", None)
    open_browser = getattr(args, "open", False)

    if host_override is not None:
        cleaned_host = host_override.strip()
        if not cleaned_host:
            raise ConfigurationError("app.host cannot be empty")
        local_hosts = ("127.0.0.1", "localhost", "::1")
        if not config.security.external_access and cleaned_host not in local_hosts:
            raise ConfigurationError(
                "app.host must remain local unless security.external_access is true"
            )
        config.app.host = cleaned_host
    if port_override is not None:
        if port_override < 1 or port_override > 65535:
            raise ConfigurationError("app.port must be between 1 and 65535")
        config.app.port = port_override

    config.ensure_directories()
    ensure_single_instance(config.pid_file)
    ensure_port_available(config.app.host, config.app.port, setting_name="app.port")
    ensure_port_available(config.gateway.host, config.gateway.port, setting_name="gateway.port")

    write_pid_file(config.pid_file)
    dashboard_url = f"http://{_format_url_host(config.app.host)}:{config.app.port}"
    gateway_url = f"http://{_format_url_host(config.gateway.host)}:{config.gateway.port}/v1"

    print(f"Chassis control plane listening on {dashboard_url}")
    print(f"Chassis OpenAI gateway listening on {gateway_url}")
    print("Press Ctrl+C to stop.")
    try:
        asyncio.run(
            _serve_dual_servers(
                config,
                open_browser=open_browser,
                dashboard_url=dashboard_url,
            )
        )
    except KeyboardInterrupt:
        print("\nChassis stopped.")
    finally:
        remove_pid_file(config.pid_file)
    return 0


def _cmd_stop(args: argparse.Namespace) -> int:
    config = load_config(config_path=args.config)
    stopped = stop_pid(config.pid_file)
    if stopped:
        print("Chassis stopped.")
        return 0
    print("Chassis is not running.")
    return 0


def _cmd_status(args: argparse.Namespace) -> int:
    config = load_config(config_path=args.config)
    pid = read_running_pid(config.pid_file)
    probe_host = _format_url_host(config.app.host, for_client_probe=True)
    url = f"http://{probe_host}:{config.app.port}/health"
    try:
        with urllib.request.urlopen(url, timeout=2.0) as response:
            body = response.read().decode("utf-8")
        print(
            f"Chassis is running (PID {pid or 'unknown'}) at "
            f"http://{probe_host}:{config.app.port}"
        )
        print(body)
        return 0
    except (urllib.error.URLError, TimeoutError):
        if pid is not None:
            print(f"Chassis process found (PID {pid}), but HTTP health endpoint is not responding.")
            return 1
        print("Chassis is stopped.")
        return 1


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    try:
        command = args.command or "start"
        if command == "version":
            print(f"chassis {__version__}")
            return 0
        if command == "start":
            return _cmd_start(args)
        if command == "stop":
            return _cmd_stop(args)
        if command == "status":
            return _cmd_status(args)
    except ChassisError as exc:
        print(f"Error [{exc.code}]: {exc.message}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
