"""Tests for Hugging Face GGUF search, validation, and resumable downloads."""

from __future__ import annotations

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from app.core.config import ChassisConfig
from app.main import create_app
from app.models.download_job import DownloadJob
from app.models.model import Model
from app.services.download_service import DownloadManager

_VALID_GGUF = b"GGUF" + b"\x03\x00\x00\x00" + (b"0123456789abcdef" * 64)
_BAD_GGUF = b"NOTG" + b"\x00" * 128


class FakeHubServer:
    """Mock Hugging Face Hub API + GGUF file server with HTTP Range support."""

    def __init__(self) -> None:
        self.range_headers: list[str] = []
        self.throttle_once = False
        self._throttle_event = threading.Event()
        owner = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                return

            def do_GET(self) -> None:  # noqa: N802
                if self.path.startswith("/api/models?"):
                    items = [
                        {
                            "id": "Qwen/Qwen3-4B-GGUF",
                            "author": "Qwen",
                            "downloads": 50000,
                            "likes": 1200,
                            "lastModified": "2026-11-01T00:00:00Z",
                            "pipeline_tag": "text-generation",
                            "tags": ["gguf", "license:apache-2.0"],
                            "gated": False,
                        }
                    ]
                    self._send_json(200, items)
                    return

                if self.path == "/api/models/Qwen/Qwen3-4B-GGUF":
                    self._send_json(
                        200,
                        {
                            "id": "Qwen/Qwen3-4B-GGUF",
                            "downloads": 50000,
                            "tags": ["gguf", "license:apache-2.0"],
                            "gated": False,
                        },
                    )
                    return

                if self.path.startswith("/api/models/Qwen/Qwen3-4B-GGUF/tree/main"):
                    self._send_json(
                        200,
                        [
                            {
                                "type": "file",
                                "path": "README.md",
                                "size": 100,
                            },
                            {
                                "type": "file",
                                "path": "Qwen3-4B-Q4_K_M.gguf",
                                "lfs": {"size": len(_VALID_GGUF)},
                            },
                            {
                                "type": "file",
                                "path": "mmproj-Qwen3-4B-f16.gguf",
                                "size": 512,
                            },
                            {
                                "type": "file",
                                "path": "corrupt.gguf",
                                "size": len(_BAD_GGUF),
                            },
                        ],
                    )
                    return

                if self.path == "/Qwen/Qwen3-4B-GGUF/resolve/main/Qwen3-4B-Q4_K_M.gguf":
                    self._serve_bytes(_VALID_GGUF)
                    return

                if self.path == "/Qwen/Qwen3-4B-GGUF/resolve/main/corrupt.gguf":
                    self._serve_bytes(_BAD_GGUF)
                    return

                self._send_json(404, {"error": "not found"})

            def _send_json(self, code: int, payload: Any) -> None:
                data = json.dumps(payload).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def _serve_bytes(self, blob: bytes) -> None:
                range_hdr = self.headers.get("Range")
                if range_hdr and range_hdr.startswith("bytes="):
                    owner.range_headers.append(range_hdr)
                    start_str = range_hdr[6:].split("-", 1)[0]
                    start = int(start_str) if start_str.isdigit() else 0
                    if start >= len(blob):
                        self.send_response(416)
                        self.send_header("Content-Range", f"bytes */{len(blob)}")
                        self.end_headers()
                        return
                    sliced = blob[start:]
                    self.send_response(206)
                    self.send_header("Content-Type", "application/octet-stream")
                    self.send_header(
                        "Content-Range",
                        f"bytes {start}-{len(blob) - 1}/{len(blob)}",
                    )
                    self.send_header("Content-Length", str(len(sliced)))
                    self.end_headers()
                    self.wfile.write(sliced)
                    return

                self.send_response(200)
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header("Content-Length", str(len(blob)))
                self.end_headers()
                if owner.throttle_once:
                    owner.throttle_once = False
                    self.wfile.write(blob[:128])
                    self.wfile.flush()
                    owner._throttle_event.wait(timeout=2.0)
                    self.wfile.write(blob[128:])
                    return
                self.wfile.write(blob)

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.base_url = f"http://127.0.0.1:{self._server.server_address[1]}"
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)

    def __enter__(self) -> FakeHubServer:
        self._thread.start()
        return self

    def __exit__(self, *args: object) -> None:
        self._throttle_event.set()
        self._server.shutdown()
        self._server.server_close()


def _wait_for_status(
    ctrl: TestClient,
    job_id: str,
    target_statuses: set[str],
    timeout_s: float = 5.0,
) -> dict[str, Any]:
    deadline = time.monotonic() + timeout_s
    last: dict[str, Any] = {}
    while time.monotonic() < deadline:
        res = ctrl.get(f"/api/v1/models/downloads/{job_id}")
        assert res.status_code == 200
        last = res.json()["job"]
        if last["status"] in target_statuses:
            return last
        time.sleep(0.05)
    raise AssertionError(f"Job {job_id} did not reach {target_statuses}; last={last}")


def test_hf_search_list_files_and_validation(test_config: ChassisConfig) -> None:
    with FakeHubServer() as hub:
        app = create_app(test_config)
        with TestClient(app) as ctrl:
            app.state.download_manager = DownloadManager(
                test_config,
                app.state.session_factory,
                hf_base_url=hub.base_url,
            )

            search = ctrl.post("/api/v1/models/search", json={"query": "qwen3", "limit": 5})
            assert search.status_code == 200
            results = search.json()["results"]
            assert len(results) == 1
            assert results[0]["id"] == "Qwen/Qwen3-4B-GGUF"
            assert results[0]["license"] == "apache-2.0"

            files_res = ctrl.get("/api/v1/models/hf/Qwen/Qwen3-4B-GGUF/files")
            assert files_res.status_code == 200
            data = files_res.json()
            assert data["license"] == "apache-2.0"
            names = [f["filename"] for f in data["files"]]
            assert "README.md" not in names
            assert "Qwen3-4B-Q4_K_M.gguf" in names
            mmproj = [f for f in data["files"] if f["filename"] == "mmproj-Qwen3-4B-f16.gguf"][0]
            assert mmproj["is_mmproj"] is True
            q4 = [f for f in data["files"] if f["filename"] == "Qwen3-4B-Q4_K_M.gguf"][0]
            assert q4["quantization"] == "Q4_K_M"
            assert q4["parameters"] == "4B"

            # Path traversal / invalid format rejected
            bad_repo = ctrl.post(
                "/api/v1/models/download",
                json={"repo_id": "../evil", "filename": "model.gguf"},
            )
            assert bad_repo.status_code == 400

            bad_file = ctrl.post(
                "/api/v1/models/download",
                json={"repo_id": "Qwen/Qwen3-4B-GGUF", "filename": "../secret.gguf"},
            )
            assert bad_file.status_code == 400

            bad_ext = ctrl.post(
                "/api/v1/models/download",
                json={"repo_id": "Qwen/Qwen3-4B-GGUF", "filename": "weights.safetensors"},
            )
            assert bad_ext.status_code == 400


def test_download_complete_duplicate_and_corrupt_gguf(test_config: ChassisConfig) -> None:
    with FakeHubServer() as hub:
        app = create_app(test_config)
        with TestClient(app) as ctrl:
            app.state.download_manager = DownloadManager(
                test_config,
                app.state.session_factory,
                hf_base_url=hub.base_url,
            )

            # Successful download + auto-register
            res = ctrl.post(
                "/api/v1/models/download",
                json={
                    "repo_id": "Qwen/Qwen3-4B-GGUF",
                    "filename": "Qwen3-4B-Q4_K_M.gguf",
                    "size_bytes": len(_VALID_GGUF),
                    "license": "apache-2.0",
                },
            )
            assert res.status_code == 202
            job_id = res.json()["job"]["id"]
            done = _wait_for_status(ctrl, job_id, {"completed"})
            assert done["progress_percent"] == 100.0
            dest = Path(done["destination_path"])
            assert dest.is_file()
            assert dest.read_bytes() == _VALID_GGUF
            assert not Path(f"{dest}.part").exists()

            models = ctrl.get("/api/v1/models").json()["models"]
            matched = [m for m in models if m["filename"] == "Qwen3-4B-Q4_K_M.gguf"]
            assert len(matched) == 1
            assert matched[0]["provider"] == "huggingface"
            assert matched[0]["license"] == "apache-2.0"
            assert matched[0]["file_exists"] is True

            # Duplicate download short-circuits without creating a second DownloadJob row
            count_before = len(ctrl.get("/api/v1/models/downloads").json()["downloads"])
            dup = ctrl.post(
                "/api/v1/models/download",
                json={
                    "repo_id": "Qwen/Qwen3-4B-GGUF",
                    "filename": "Qwen3-4B-Q4_K_M.gguf",
                    "size_bytes": len(_VALID_GGUF),
                },
            )
            assert dup.status_code == 202
            assert dup.json()["already_exists"] is True
            assert dup.json()["job"]["id"] == job_id
            assert len(ctrl.get("/api/v1/models/downloads").json()["downloads"]) == count_before

            # Invalid GGUF header fails and does not promote .part
            bad = ctrl.post(
                "/api/v1/models/download",
                json={
                    "repo_id": "Qwen/Qwen3-4B-GGUF",
                    "filename": "corrupt.gguf",
                    "size_bytes": len(_BAD_GGUF),
                },
            )
            assert bad.status_code == 202
            bad_done = _wait_for_status(ctrl, bad.json()["job"]["id"], {"failed"})
            assert "GGUF header" in (bad_done["error"] or "")
            assert not Path(bad_done["destination_path"]).exists()


def test_resumable_download_from_partial_file(test_config: ChassisConfig) -> None:
    with FakeHubServer() as hub:
        app = create_app(test_config)
        with TestClient(app) as ctrl:
            app.state.download_manager = DownloadManager(
                test_config,
                app.state.session_factory,
                hf_base_url=hub.base_url,
            )

            dest = (
                test_config.models_dir / "Qwen" / "Qwen3-4B-GGUF" / "Qwen3-4B-Q4_K_M.gguf"
            ).resolve()
            dest.parent.mkdir(parents=True, exist_ok=True)
            part = Path(f"{dest}.part")
            split = 200
            part.write_bytes(_VALID_GGUF[:split])

            with app.state.session_factory() as db:
                model = Model(
                    id="m-resume",
                    name="Qwen3-4B-Q4_K_M",
                    provider="huggingface",
                    repository="Qwen/Qwen3-4B-GGUF",
                    filename="Qwen3-4B-Q4_K_M.gguf",
                    local_path=str(dest),
                    format="GGUF",
                    download_status="cancelled",
                )
                db.add(model)
                db.flush()
                job = DownloadJob(
                    id="job-resume",
                    model_id=model.id,
                    source_url=f"{hub.base_url}/Qwen/Qwen3-4B-GGUF/resolve/main/Qwen3-4B-Q4_K_M.gguf",
                    destination_path=str(dest),
                    total_bytes=len(_VALID_GGUF),
                    downloaded_bytes=split,
                    status="cancelled",
                )
                db.add(job)
                db.commit()

            res = ctrl.post("/api/v1/models/downloads/job-resume/resume")
            assert res.status_code == 202
            done = _wait_for_status(ctrl, "job-resume", {"completed"})
            assert done["downloaded_bytes"] == len(_VALID_GGUF)
            assert f"bytes={split}-" in hub.range_headers
            assert dest.read_bytes() == _VALID_GGUF


def test_disk_space_check_and_reconcile_interrupted(test_config: ChassisConfig) -> None:
    app = create_app(test_config)
    with TestClient(app) as ctrl:
        # Huge file size exceeds available disk
        huge = ctrl.post(
            "/api/v1/models/download",
            json={
                "repo_id": "Qwen/Qwen3-4B-GGUF",
                "filename": "huge.gguf",
                "size_bytes": 1024**6,
            },
        )
        assert huge.status_code == 507

        # Reconcile stale downloading job marks it failed & resumable
        with app.state.session_factory() as db:
            m = Model(
                id="m-stale",
                name="Stale",
                provider="huggingface",
                repository="Qwen/Qwen3-4B-GGUF",
                filename="stale.gguf",
                local_path=str(test_config.models_dir / "stale.gguf"),
                format="GGUF",
                download_status="downloading",
            )
            db.add(m)
            db.flush()
            db.add(
                DownloadJob(
                    id="job-stale",
                    model_id=m.id,
                    source_url="https://huggingface.co/Qwen/Qwen3-4B-GGUF/resolve/main/stale.gguf",
                    destination_path=str(test_config.models_dir / "stale.gguf"),
                    total_bytes=1024,
                    downloaded_bytes=0,
                    status="downloading",
                )
            )
            db.commit()

        # Deleting a model with active download is blocked (409)
        del_res = ctrl.delete("/api/v1/models/m-stale")
        assert del_res.status_code == 409

        with app.state.session_factory() as db:
            count = app.state.download_manager.reconcile_interrupted_jobs(db)
            assert count == 1
        job_after = ctrl.get("/api/v1/models/downloads/job-stale").json()["job"]
        assert job_after["status"] == "failed"
        assert job_after["resumable"] is True

        # Removing a failed download entry clears both the job and unfinished model placeholder
        part = Path(f"{test_config.models_dir / 'stale.gguf'}.part")
        part.write_bytes(b"GGUF\x03\x00\x00\x00")
        removed = ctrl.delete("/api/v1/models/downloads/job-stale?delete_partial=true&remove=true")
        assert removed.status_code == 200
        assert removed.json()["removed"] is True
        assert not part.exists()
        assert ctrl.get("/api/v1/models/downloads/job-stale").status_code == 404
        assert ctrl.get("/api/v1/models/m-stale").status_code == 404
