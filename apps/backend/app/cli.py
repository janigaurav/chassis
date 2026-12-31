"""Command-line interface for Chassis."""

from __future__ import annotations

import argparse
import sys
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path

import uvicorn

from app import __version__
from app.core.config import load_config
from app.core.exceptions import ChassisError, ConfigurationError
from app.core.lifecycle import (
    ensure_port_available,
    ensure_single_instance,
    read_running_pid,
    remove_pid_file,
    stop_pid,
    write_pid_file,
)
from app.main import create_app


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="chassis",
        description="Chassis — Local-first LLM orchestrator for coding agents",
    )
    parser.add_argument("--config", type=Path, default=None, help="Optional YAML config override")

    subparsers = parser.add_subparsers(dest="command", required=True)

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


def _cmd_start(args: argparse.Namespace) -> int:
    config = load_config(config_path=args.config)
    if args.host:
        local_hosts = ("127.0.0.1", "localhost", "::1")
        if not config.security.external_access and args.host not in local_hosts:
            raise ConfigurationError(
                "app.host must remain local unless security.external_access is true"
            )
        config.app.host = args.host
    if args.port:
        config.app.port = args.port

    config.ensure_directories()
    ensure_single_instance(config.pid_file)
    ensure_port_available(config.app.host, config.app.port)

    write_pid_file(config.pid_file)
    dashboard_url = f"http://{config.app.host}:{config.app.port}"

    if args.open:
        webbrowser.open(dashboard_url)

    print(f"Chassis control plane listening on {dashboard_url}")
    try:
        app = create_app(config)
        uvicorn.run(
            app,
            host=config.app.host,
            port=config.app.port,
            log_level=config.app.log_level.lower(),
        )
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
    url = f"http://{config.app.host}:{config.app.port}/health"
    try:
        with urllib.request.urlopen(url, timeout=2.0) as response:
            body = response.read().decode("utf-8")
        print(f"Chassis is running (PID {pid or 'unknown'}) at http://{config.app.host}:{config.app.port}")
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
        if args.command == "version":
            print(f"chassis {__version__}")
            return 0
        if args.command == "start":
            return _cmd_start(args)
        if args.command == "stop":
            return _cmd_stop(args)
        if args.command == "status":
            return _cmd_status(args)
    except ChassisError as exc:
        print(f"Error [{exc.code}]: {exc.message}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
