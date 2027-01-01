"""Generate self-contained Google Colab free-GPU worker notebooks."""

from __future__ import annotations

import json
import pprint
import re
import secrets
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

from app.core.exceptions import ChassisError

_HF_REPO_RE = re.compile(
    r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,95}/[A-Za-z0-9][A-Za-z0-9_.-]{0,95}$"
)
_HF_QUANT_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,31}$")
_MODEL_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}$")
_GGUF_FILENAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,120}\.gguf$", re.IGNORECASE)
_SLUG_RE = re.compile(r"[^a-z0-9]+")

_MAX_URL_LENGTH = 1000
_MAX_TOKEN_LENGTH = 512
_DEFAULT_PORT = 8080


class ColabBundleError(ChassisError):
    """Raised when a Colab notebook bundle request is invalid."""

    def __init__(self, message: str, code: str = "colab_bundle_error") -> None:
        super().__init__(message, code=code)


def _validate_hf_repo(raw: str | None) -> str:
    cleaned = (raw or "").strip()
    if not cleaned:
        raise ColabBundleError(
            "Hugging Face repository is required (for example 'unsloth/Qwen3-4B-GGUF').",
            code="colab_invalid_source",
        )
    if len(cleaned) > 200 or not _HF_REPO_RE.fullmatch(cleaned):
        raise ColabBundleError(
            "Hugging Face repository must look like 'owner/repo' using letters, digits, "
            "dots, dashes, or underscores.",
            code="colab_invalid_source",
        )
    return cleaned


def _validate_hf_quant(raw: str | None) -> str:
    cleaned = (raw or "").strip()
    if not cleaned:
        raise ColabBundleError(
            "Quantization is required for Hugging Face repositories (for example 'Q4_K_M').",
            code="colab_invalid_source",
        )
    if not _HF_QUANT_RE.fullmatch(cleaned):
        raise ColabBundleError(
            "Quantization must use letters, digits, dots, dashes, or underscores "
            "(for example 'Q4_K_M').",
            code="colab_invalid_source",
        )
    return cleaned


def _validate_gguf_url(raw: str | None) -> str:
    cleaned = (raw or "").strip()
    if not cleaned:
        raise ColabBundleError(
            "Direct GGUF URL is required.",
            code="colab_invalid_source",
        )
    if len(cleaned) > _MAX_URL_LENGTH:
        raise ColabBundleError(
            f"GGUF URL must be {_MAX_URL_LENGTH} characters or fewer.",
            code="colab_invalid_source",
        )
    parsed = urlparse(cleaned)
    if parsed.scheme != "https" or not parsed.hostname:
        raise ColabBundleError(
            "GGUF URL must be a valid https:// URL.",
            code="colab_invalid_source",
        )
    if parsed.username or parsed.password:
        raise ColabBundleError(
            "GGUF URL must not include embedded credentials; use the optional token field.",
            code="colab_invalid_source",
        )
    if parsed.fragment:
        raise ColabBundleError(
            "GGUF URL must not include a URL fragment.",
            code="colab_invalid_source",
        )
    return cleaned


def _derive_gguf_filename(raw_filename: str | None, gguf_url: str) -> str:
    if raw_filename and raw_filename.strip():
        cleaned = raw_filename.strip()
        if "/" in cleaned or "\\" in cleaned or not _GGUF_FILENAME_RE.fullmatch(cleaned):
            raise ColabBundleError(
                "GGUF filename must be a plain filename ending in .gguf (no folders or path "
                "separators).",
                code="colab_invalid_filename",
            )
        return cleaned

    url_name = Path(unquote(urlparse(gguf_url).path)).name
    safe = re.sub(r"[^A-Za-z0-9._-]+", "-", url_name).strip(".-")
    if not safe:
        safe = "model.gguf"
    if not safe.lower().endswith(".gguf"):
        safe = f"{safe}.gguf"
    if len(safe) > 128:
        stem = safe[:-5][:122]
        safe = f"{stem}.gguf"
    if not re.match(r"^[A-Za-z0-9]", safe):
        safe = f"model-{safe}"
    return safe


def _validate_model_name(raw: str | None, fallback: str) -> str:
    cleaned = (raw or "").strip()
    if not cleaned:
        cleaned = fallback
    if not _MODEL_NAME_RE.fullmatch(cleaned):
        raise ColabBundleError(
            "Remote model ID must start with a letter or digit and may contain letters, "
            "digits, '.', '_', ':', '/', and '-' (max 128 characters).",
            code="colab_invalid_model_name",
        )
    return cleaned


def _derive_model_name(
    *,
    source_type: str,
    hf_repo: str | None,
    hf_quant: str | None,
    gguf_url: str | None,
    gguf_filename: str | None,
) -> str:
    if source_type == "hf_repo" and hf_repo and hf_quant:
        candidate = f"{hf_repo.rsplit('/', 1)[-1]}-{hf_quant}"
    else:
        name = gguf_filename or Path(unquote(urlparse(gguf_url or "").path)).name
        if name.lower().endswith(".gguf"):
            name = name[:-5]
        candidate = name or "colab-model"
    safe = re.sub(r"[^A-Za-z0-9._:/-]+", "-", candidate).strip("-._:")
    if not safe:
        safe = "colab-model"
    if not re.match(r"^[A-Za-z0-9]", safe):
        safe = f"model-{safe}"
    return safe[:128]


def _validate_hf_token(raw: str | None) -> str:
    if not raw:
        return ""
    cleaned = raw.strip()
    if not cleaned:
        return ""
    if len(cleaned) > _MAX_TOKEN_LENGTH or any(ch.isspace() for ch in cleaned):
        raise ColabBundleError(
            "Hugging Face token must be a single token without whitespace "
            f"(max {_MAX_TOKEN_LENGTH} characters).",
            code="colab_invalid_token",
        )
    return cleaned


def _slugify(value: str) -> str:
    slug = _SLUG_RE.sub("-", value.lower()).strip("-")
    return slug[:60] or "model"


def _script_template() -> str:
    return r'''# Chassis Google Colab free GPU worker (generated by Chassis).
# This single cell installs llama.cpp, downloads the model, starts llama-server,
# opens a Cloudflare Quick Tunnel, checks the public endpoint, and keeps serving.
import json
import os
import platform
import re
import shutil
import socket
import subprocess
import sys
import tarfile
import time
import urllib.parse
import urllib.request
from pathlib import Path

CONFIG = __CONFIG__

WORK_DIR = Path(CONFIG.get("work_dir", "/content/chassis-colab"))
BIN_DIR = WORK_DIR / "bin"
MODEL_DIR = WORK_DIR / "models"
LOG_DIR = WORK_DIR / "logs"
LLAMA_DIR = WORK_DIR / "llama.cpp"
LOG_PREFIX = CONFIG.get("log_prefix", "chassis-colab")
for _directory in (BIN_DIR, MODEL_DIR, LOG_DIR):
    _directory.mkdir(parents=True, exist_ok=True)


def log(message):
    print(f"[{LOG_PREFIX}] {message}", flush=True)


def log_tail(path, lines=40):
    try:
        text = Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    if not text.strip():
        return ""
    return "\n".join(text.splitlines()[-lines:])


def run_checked(args, **kwargs):
    log("$ " + " ".join(str(arg) for arg in args))
    return subprocess.run(args, check=True, **kwargs)


def http_json(url, api_key=None, timeout=10):
    headers = {"Accept": "application/json", "User-Agent": "chassis-colab/1.0"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    request = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.status, json.loads(response.read().decode("utf-8"))


def find_nvidia_smi():
    candidates = [
        shutil.which("nvidia-smi"),
        "/usr/local/nvidia/bin/nvidia-smi",
        "/usr/bin/nvidia-smi",
        "/usr/local/bin/nvidia-smi",
    ]
    return next((str(path) for path in candidates if path and Path(path).is_file()), None)


def detect_cuda_arch():
    smi = find_nvidia_smi()
    if smi:
        try:
            output = subprocess.check_output(
                [smi, "--query-gpu=compute_cap", "--format=csv,noheader"],
                text=True,
                timeout=15,
            ).strip().splitlines()
            if output:
                major, minor = output[0].strip().split(".")
                return f"{int(major)}{int(minor)}"
        except Exception:
            pass
    try:
        import torch

        if torch.cuda.is_available():
            major, minor = torch.cuda.get_device_capability(0)
            return f"{int(major)}{int(minor)}"
    except Exception:
        pass
    return None


def find_nvcc():
    candidates = [shutil.which("nvcc")]
    candidates.extend(
        str(path)
        for path in (
            Path("/usr/local/cuda/bin/nvcc"),
            *sorted(Path("/usr/local").glob("cuda-*/bin/nvcc")),
            Path("/usr/bin/nvcc"),
        )
    )
    return next(
        (str(path) for path in candidates if path and Path(path).is_file()),
        None,
    )


def host_glibc_version():
    try:
        _, version = platform.libc_ver()
        match = re.match(r"(\d+)\.(\d+)", version or "")
        if match:
            return (int(match.group(1)), int(match.group(2)))
    except Exception:
        pass
    try:
        output = subprocess.check_output(
            ["ldd", "--version"],
            stderr=subprocess.STDOUT,
            text=True,
            timeout=10,
        )
        match = re.search(r"(\d+)\.(\d+)", output)
        if match:
            return (int(match.group(1)), int(match.group(2)))
    except Exception:
        pass
    return None


def binary_runs(server, env):
    try:
        result = subprocess.run(
            [str(server), "--version"],
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            timeout=60,
        )
    except Exception as exc:
        log(f"Prebuilt llama-server failed to run: {exc}")
        return False
    if result.returncode != 0:
        tail = "\n".join((result.stdout or "").splitlines()[-10:])
        log(f"Prebuilt llama-server failed to run (code {result.returncode}): {tail}")
        return False
    return True


def check_gpu():
    smi = find_nvidia_smi()
    if smi:
        try:
            output = subprocess.check_output(
                [smi, "--query-gpu=name,memory.total", "--format=csv,noheader"],
                text=True,
                timeout=15,
            ).strip()
            first_line = output.splitlines()[0] if output else "unknown"
            log(f"GPU detected: {first_line}")
            os.environ["PATH"] = (
                str(Path(smi).parent) + os.pathsep + os.environ.get("PATH", "")
            )
            return
        except Exception as exc:
            log(f"nvidia-smi failed ({exc}); trying PyTorch CUDA detection...")
    else:
        log("nvidia-smi not found; trying PyTorch CUDA detection...")
    try:
        import torch
    except Exception:
        torch = None
    if torch is not None and torch.cuda.is_available():
        props = torch.cuda.get_device_properties(0)
        total_gib = props.total_memory / (1024 ** 3)
        device_name = torch.cuda.get_device_name(0)
        log(f"GPU detected via PyTorch: {device_name} ({total_gib:.1f} GiB)")
        return
    colab_gpu = os.environ.get("COLAB_GPU", "<unset>")
    cuda_visible = os.environ.get("CUDA_VISIBLE_DEVICES", "<unset>")
    driver_present = Path("/proc/driver/nvidia/version").is_file()
    target_name = CONFIG.get("target", "colab")
    if target_name == "kaggle":
        gpu_hint = (
            "In Kaggle open Settings > Accelerator and select GPU T4 x2 or GPU P100, "
            "then turn the session on and rerun this cell. "
        )
    else:
        gpu_hint = (
            "In Colab choose Runtime > Change runtime type > Hardware accelerator: T4 GPU, "
            "click Save, then Runtime > Disconnect and delete runtime (or Reconnect) and "
            "rerun this cell. GPU assignment is not guaranteed on free Colab; retry later "
            "if no GPU is available. "
        )
    raise RuntimeError(
        "No GPU runtime detected (nvidia-smi and PyTorch CUDA are unavailable). "
        + gpu_hint
        + "Diagnostics: "
        f"COLAB_GPU={colab_gpu}, CUDA_VISIBLE_DEVICES={cuda_visible}, "
        f"nvidia_driver={'yes' if driver_present else 'no'}."
    )


def download_file(url, destination, headers=None):
    destination = Path(destination)
    partial = destination.with_suffix(destination.suffix + ".part")
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "chassis-colab/1.0", **(headers or {})},
    )
    with urllib.request.urlopen(request, timeout=120) as response, partial.open("wb") as fh:
        shutil.copyfileobj(response, fh)
    partial.replace(destination)
    return destination


def extract_tar(archive, destination):
    with tarfile.open(archive, "r:gz") as tar:
        try:
            tar.extractall(destination, filter="data")
        except TypeError:
            tar.extractall(destination)


def install_llama_server():
    existing = shutil.which("llama-server")
    if existing:
        log(f"Using llama-server from PATH: {existing}")
        return existing, os.environ.copy()

    latest_tag = None
    glibc_version = host_glibc_version()
    prebuilt_block_reason = None
    if glibc_version is not None and glibc_version < (2, 38):
        prebuilt_block_reason = (
            f"this host has glibc {glibc_version[0]}.{glibc_version[1]}, but the official "
            "Ubuntu 24.04 llama.cpp CUDA binaries require glibc 2.38+"
        )

    # Prefer a prebuilt Linux CUDA 12.x release when this host's glibc supports it;
    # otherwise (for example Ubuntu 22.04 on Colab) build from source.
    try:
        if prebuilt_block_reason:
            log(f"Skipping prebuilt llama.cpp: {prebuilt_block_reason}.")
            raise RuntimeError(prebuilt_block_reason)
        request = urllib.request.Request(
            "https://api.github.com/repos/ggml-org/llama.cpp/releases?per_page=10",
            headers={
                "User-Agent": "chassis-colab/1.0",
                "Accept": "application/vnd.github+json",
            },
        )
        with urllib.request.urlopen(request, timeout=30) as response:
            releases = json.loads(response.read().decode("utf-8"))
        for release in releases:
            assets = {
                asset["name"]: asset["browser_download_url"]
                for asset in (release.get("assets") or [])
            }
            main_name = next(
                (
                    name
                    for name in assets
                    if re.match(r"llama-.*-bin-ubuntu-cuda-12\.[0-9]+-x64\.tar\.gz$", name)
                ),
                None,
            )
            if not main_name:
                continue
            latest_tag = release.get("tag_name")
            cudart_name = next(
                (
                    name
                    for name in assets
                    if re.match(r"cudart-.*-bin-ubuntu-cuda-12\.[0-9]+-x64\.tar\.gz$", name)
                ),
                None,
            )
            if LLAMA_DIR.exists():
                shutil.rmtree(LLAMA_DIR)
            LLAMA_DIR.mkdir(parents=True, exist_ok=True)
            log(f"Downloading prebuilt llama.cpp {latest_tag} ({main_name})")
            for asset_name in [main_name] + ([cudart_name] if cudart_name else []):
                archive = download_file(assets[asset_name], WORK_DIR / asset_name)
                extract_tar(archive, LLAMA_DIR)
            server = next(LLAMA_DIR.rglob("llama-server"), None)
            if server is None:
                raise RuntimeError("llama-server was not found in the downloaded archive")
            server.chmod(server.stat().st_mode | 0o111)
            env = os.environ.copy()
            lib_dirs = sorted({str(path.parent) for path in LLAMA_DIR.rglob("*.so*")})
            if lib_dirs:
                existing_path = env.get("LD_LIBRARY_PATH", "")
                library_path = lib_dirs + ([existing_path] if existing_path else [])
                env["LD_LIBRARY_PATH"] = ":".join(library_path)
            if binary_runs(server, env):
                log(f"Using prebuilt llama-server: {server}")
                return str(server), env
            raise RuntimeError("prebuilt llama-server failed to start on this host")
    except Exception as exc:
        log(f"Prebuilt llama.cpp unavailable ({exc}); building from source...")

    if latest_tag:
        source_url = (
            f"https://github.com/ggml-org/llama.cpp/archive/refs/tags/{latest_tag}.tar.gz"
        )
    else:
        source_url = (
            "https://github.com/ggml-org/llama.cpp/archive/refs/heads/master.tar.gz"
        )
    log(f"Downloading llama.cpp source ({source_url})...")
    archive = download_file(source_url, WORK_DIR / "llama.cpp-src.tar.gz")
    extract_root = WORK_DIR / "llama.cpp-extract"
    if extract_root.exists():
        shutil.rmtree(extract_root)
    extract_root.mkdir(parents=True, exist_ok=True)
    extract_tar(archive, extract_root)
    source_dirs = [
        path.parent
        for path in extract_root.rglob("CMakeLists.txt")
        if (path.parent / "ggml").is_dir()
    ]
    if not source_dirs:
        raise RuntimeError("Could not locate the extracted llama.cpp source tree.")
    source_dir = source_dirs[0]

    cmake = shutil.which("cmake")
    if not cmake:
        log("cmake not found; installing cmake via pip...")
        run_checked([sys.executable, "-m", "pip", "install", "-q", "cmake"])
        os.environ["PATH"] = (
            str(Path(sys.executable).parent) + os.pathsep + os.environ.get("PATH", "")
        )
        cmake = shutil.which("cmake")
    if not cmake:
        raise RuntimeError("cmake is required to build llama.cpp but was not found.")

    nvcc = find_nvcc()
    if not nvcc:
        raise RuntimeError(
            "No CUDA compiler (nvcc) was found, so llama.cpp cannot be compiled from source "
            "on this runtime. Use a Colab GPU runtime with the CUDA toolkit (for example "
            "T4 GPU) and rerun the cell."
        )
    env = os.environ.copy()
    env["PATH"] = str(Path(nvcc).parent) + os.pathsep + env.get("PATH", "")
    env.setdefault("CUDACXX", nvcc)
    build_dir = source_dir / "build"
    configure = [
        cmake,
        "-S",
        str(source_dir),
        "-B",
        str(build_dir),
        "-DGGML_CUDA=ON",
        "-DCMAKE_BUILD_TYPE=Release",
        "-DLLAMA_CURL=OFF",
        "-DLLAMA_BUILD_TESTS=OFF",
        "-DLLAMA_BUILD_EXAMPLES=OFF",
    ]
    cuda_arch = detect_cuda_arch()
    if cuda_arch:
        configure.append(f"-DCMAKE_CUDA_ARCHITECTURES={cuda_arch}")
        log(
            f"Building llama.cpp from source with CUDA sm_{cuda_arch} "
            "(this can take several minutes on Colab)..."
        )
    else:
        log("Building llama.cpp from source with CUDA (this can take several minutes)...")
    try:
        run_checked(configure, env=env)
        run_checked(
            [
                cmake,
                "--build",
                str(build_dir),
                "--target",
                "llama-server",
                "-j",
                str(os.cpu_count() or 2),
            ],
            env=env,
        )
    except subprocess.CalledProcessError as exc:
        raise RuntimeError(
            f"llama.cpp source build failed (exit code {exc.returncode}). "
            "See the build output above for details."
        ) from exc
    server = build_dir / "bin" / "llama-server"
    if not server.exists():
        server = next(build_dir.rglob("llama-server"), None)
    if server is None or not server.exists():
        raise RuntimeError("llama.cpp source build did not produce llama-server.")
    log(f"Built llama-server: {server}")
    return str(server), env


def resolve_hf_model(config):
    try:
        from huggingface_hub import HfApi, hf_hub_download
    except ImportError:
        run_checked([sys.executable, "-m", "pip", "install", "-q", "huggingface_hub"])
        from huggingface_hub import HfApi, hf_hub_download

    repo_id = config["hf_repo"]
    quant = config["hf_quant"]
    token = config.get("hf_token") or os.environ.get("HF_TOKEN") or None
    log(f"Resolving GGUF file in {repo_id} for quant '{quant}'...")
    api = HfApi(token=token)
    files = api.list_repo_files(repo_id)
    gguf_files = [
        name
        for name in files
        if name.lower().endswith(".gguf") and "mmproj" not in name.lower()
    ]
    quant_pattern = re.compile(
        rf"(?:^|[-.]){re.escape(quant)}(?:$|[-.])",
        re.IGNORECASE,
    )
    matches = [name for name in gguf_files if quant_pattern.search(Path(name).stem)]
    if not matches:
        matches = [name for name in gguf_files if quant.lower() in name.lower()]
    if not matches:
        raise RuntimeError(
            f"No GGUF file matching quant '{quant}' in {repo_id}. "
            f"Available GGUF files: {gguf_files[:20]}"
        )
    matches.sort(key=lambda name: (name.count("-0000"), len(name), name))
    filename = matches[0]
    shard_match = re.match(r"^(.*)-(\d{5})-of-(\d{5})(\.gguf)$", filename, re.IGNORECASE)
    files_to_download = [filename]
    if shard_match:
        prefix, _idx, total_shards, ext = shard_match.groups()
        shard_re = re.compile(
            rf"^{re.escape(prefix)}-\d{{5}}-of-{re.escape(total_shards)}{re.escape(ext)}$",
            re.IGNORECASE,
        )
        shard_group = sorted(name for name in gguf_files if shard_re.match(name))
        if shard_group:
            files_to_download = shard_group
            filename = shard_group[0]

    log(f"Downloading {repo_id}/{filename} ({len(files_to_download)} file(s))...")
    first_path = None
    for idx, target_file in enumerate(files_to_download):
        dl_path = hf_hub_download(
            repo_id=repo_id,
            filename=target_file,
            local_dir=str(MODEL_DIR),
            token=token,
        )
        if idx == 0:
            first_path = dl_path
    path = first_path
    log(f"Model file ready: {path}")
    return Path(path)


def download_gguf(config):
    url = config["gguf_url"]
    destination = MODEL_DIR / config["gguf_filename"]
    if destination.is_file() and destination.stat().st_size >= 4:
        with destination.open("rb") as chk:
            if chk.read(4) == b"GGUF":
                size_gb = destination.stat().st_size / 1e9
                log(f"Reusing existing model file {destination} ({size_gb:.2f} GB)")
                return destination

    headers = {}
    token = config.get("hf_token") or os.environ.get("HF_TOKEN")
    host = (urllib.parse.urlparse(url).hostname or "").lower()
    if token and (host == "huggingface.co" or host.endswith(".huggingface.co")):
        headers["Authorization"] = f"Bearer {token}"
    log(f"Downloading GGUF model from {url}...")
    partial = destination.with_suffix(destination.suffix + ".part")
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "chassis-colab/1.0", **headers},
    )
    last_report = time.time()
    downloaded = 0
    with urllib.request.urlopen(request, timeout=120) as response, partial.open("wb") as fh:
        total = int(response.headers.get("Content-Length") or 0)
        while True:
            chunk = response.read(8 * 1024 * 1024)
            if not chunk:
                break
            fh.write(chunk)
            downloaded += len(chunk)
            if time.time() - last_report >= 15:
                last_report = time.time()
                if total:
                    log(
                        f"Downloaded {downloaded / 1e9:.2f}/{total / 1e9:.2f} GB "
                        f"({downloaded * 100 // total}%)"
                    )
                else:
                    log(f"Downloaded {downloaded / 1e9:.2f} GB")
    if total and downloaded != total:
        raise RuntimeError(
            f"Incomplete download for {destination.name}: got {downloaded} of {total} bytes."
        )
    with partial.open("rb") as chk:
        if chk.read(4) != b"GGUF":
            raise RuntimeError(
                f"Downloaded file {destination.name} is not a valid GGUF (bad magic header)."
            )
    partial.replace(destination)
    log(f"Model saved to {destination} ({destination.stat().st_size / 1e9:.2f} GB)")
    return destination


def install_cloudflared():
    existing = shutil.which("cloudflared")
    if existing:
        return existing
    binary = BIN_DIR / "cloudflared"
    if not binary.is_file():
        log("Downloading cloudflared...")
        download_file(
            "https://github.com/cloudflare/cloudflared/releases/latest/download/"
            "cloudflared-linux-amd64",
            binary,
        )
        binary.chmod(0o755)
    return str(binary)


def pick_port(preferred):
    candidates = [preferred] + list(range(preferred + 1, preferred + 21))
    for candidate in candidates:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                sock.bind(("0.0.0.0", candidate))
            except OSError:
                continue
            return candidate
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("0.0.0.0", 0))
        return int(sock.getsockname()[1])


def wait_for_local_server(port, api_key, process, timeout=600):
    deadline = time.time() + timeout
    url = f"http://127.0.0.1:{port}/v1/models"
    while time.time() < deadline:
        if process.poll() is not None:
            log_path = LOG_DIR / "llama-server.log"
            tail = log_tail(log_path)
            raise RuntimeError(
                f"llama-server exited early with code {process.returncode}. "
                f"See {log_path}"
                + (f"\n--- {log_path.name} (last lines) ---\n{tail}" if tail else "")
            )
        try:
            status, _ = http_json(url, api_key=api_key, timeout=5)
            if status == 200:
                return
        except Exception:
            pass
        time.sleep(2)
    raise RuntimeError("Timed out waiting for llama-server to become ready.")


def post_chat_completion(port, api_key, model_name, max_tokens):
    payload = {
        "model": model_name,
        "messages": [{"role": "user", "content": "Reply with OK."}],
        "max_tokens": max_tokens,
        "temperature": 0,
        "stream": False,
    }
    request = urllib.request.Request(
        f"http://127.0.0.1:{port}/v1/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
            "User-Agent": "chassis-colab/1.0",
        },
        method="POST",
    )
    started = time.time()
    with urllib.request.urlopen(request, timeout=300) as response:
        data = json.loads(response.read().decode("utf-8"))
    elapsed = max(time.time() - started, 1e-6)
    usage = data.get("usage") or {}
    completion_tokens = int(usage.get("completion_tokens") or 0)
    return elapsed, completion_tokens


def warmup_and_benchmark(port, api_key, model_name):
    log("Warming up the model (the first request can be slow on a cold CUDA cache)...")
    post_chat_completion(port, api_key, model_name, max_tokens=16)
    elapsed, completion_tokens = post_chat_completion(port, api_key, model_name, max_tokens=48)
    if completion_tokens <= 0:
        log(f"Warmup completion finished in {elapsed:.2f}s.")
        return None
    tokens_per_second = completion_tokens / elapsed
    log(
        f"Warm output speed: {completion_tokens} tokens in {elapsed:.2f}s "
        f"(~{tokens_per_second:.1f} tok/s)"
    )
    return tokens_per_second


def start_tunnel(cloudflared, port):
    log_path = LOG_DIR / "cloudflared.log"
    if log_path.exists():
        log_path.unlink()
    log_file = log_path.open("ab")
    process = subprocess.Popen(
        [cloudflared, "tunnel", "--url", f"http://127.0.0.1:{port}", "--no-autoupdate"],
        stdout=log_file,
        stderr=subprocess.STDOUT,
    )
    url_pattern = re.compile(r"https://[a-z0-9-]+\.trycloudflare\.com")
    deadline = time.time() + 90
    while time.time() < deadline:
        if process.poll() is not None:
            raise RuntimeError(
                f"cloudflared exited early with code {process.returncode}. "
                f"See {log_path}"
            )
        text = log_path.read_text(encoding="utf-8", errors="replace") if log_path.exists() else ""
        match = url_pattern.search(text)
        if match:
            return process, match.group(0)
        time.sleep(1)
    process.terminate()
    raise RuntimeError(f"Timed out waiting for a Cloudflare Quick Tunnel URL. See {log_path}")


def main():
    max_session_minutes = int(CONFIG["max_session_minutes"])
    idle_timeout_minutes = int(CONFIG["idle_timeout_minutes"])
    configured_port = int(CONFIG["port"])
    api_key = CONFIG["api_key"]
    model_name = CONFIG["model_name"]

    check_gpu()
    server_bin, server_env = install_llama_server()
    if CONFIG["source_type"] == "hf_repo":
        model_path = resolve_hf_model(CONFIG)
    else:
        model_path = download_gguf(CONFIG)
    cloudflared = install_cloudflared()
    port = pick_port(configured_port)
    if port != configured_port:
        log(f"Port {configured_port} is busy; using port {port} instead.")

    server_log = LOG_DIR / "llama-server.log"

    def server_command(extra_flags):
        return [
            server_bin,
            "-m",
            str(model_path),
            "--host",
            "0.0.0.0",
            "--port",
            str(port),
            "-c",
            str(int(CONFIG["ctx_size"])),
            "-ngl",
            CONFIG["n_gpu_layers"],
            "-np",
            str(int(CONFIG["parallel"])),
            "-a",
            model_name,
            "--api-key",
            api_key,
            "--jinja",
            "--no-webui",
            *extra_flags,
        ]

    tuned_flags = [
        "-fa",
        CONFIG["flash_attn"],
        "-ctk",
        CONFIG["cache_type_k"],
        "-ctv",
        CONFIG["cache_type_v"],
    ]
    log("Starting llama-server...")
    server_log_fh = server_log.open("ab")
    server_process = None
    tunnel_process = None
    active_extra_flags = []
    try:
        for attempt, extra_flags in enumerate([tuned_flags, []]):
            server_process = subprocess.Popen(
                server_command(extra_flags),
                stdout=server_log_fh,
                stderr=subprocess.STDOUT,
                env=server_env,
            )
            try:
                wait_for_local_server(port, api_key, server_process, timeout=600)
                active_extra_flags = extra_flags
                break
            except RuntimeError:
                exited = server_process.poll() is not None
                if attempt == 0 and exited:
                    tail = log_tail(server_log)
                    log(
                        "llama-server exited with the tuned flags; retrying with default "
                        "KV cache and flash-attention settings..."
                    )
                    if tail:
                        log("Last llama-server log lines:\n" + tail)
                    server_process = None
                    continue
                raise
        warm_tps = warmup_and_benchmark(port, api_key, model_name)
        log("llama-server is ready locally. Starting Cloudflare Quick Tunnel...")
        tunnel_process, public_url = start_tunnel(cloudflared, port)
        log("Waiting for the public tunnel to respond...")
        deadline = time.time() + 120
        last_error = None
        while time.time() < deadline:
            if server_process.poll() is not None:
                raise RuntimeError("llama-server exited while the tunnel was starting.")
            if tunnel_process.poll() is not None:
                raise RuntimeError(
                    f"cloudflared exited early. See {LOG_DIR / 'cloudflared.log'}"
                )
            try:
                status, _ = http_json(f"{public_url}/v1/models", api_key=api_key, timeout=10)
                if status == 200:
                    break
            except Exception as exc:
                last_error = exc
            time.sleep(3)
        else:
            raise RuntimeError(f"Tunnel did not become ready: {last_error}")

        print("\n" + "=" * 72, flush=True)
        banner_label = CONFIG.get("target", "colab").upper()
        print(f"CHASSIS {banner_label} WORKER IS READY", flush=True)
        print(f"CHASSIS_ENDPOINT={public_url}", flush=True)
        print(f"CHASSIS_API_KEY={api_key}", flush=True)
        print(f"CHASSIS_MODEL_ID={model_name}", flush=True)
        if warm_tps is not None:
            print(f"CHASSIS_WARM_OUTPUT_TPS={warm_tps:.1f}", flush=True)
        print(f"LOCAL_ENDPOINT=http://127.0.0.1:{port}", flush=True)
        print("=" * 72, flush=True)
        print(
            "Paste CHASSIS_ENDPOINT into Chassis > Runtimes > Remote OpenAI Endpoints. "
            "Keep this cell running while you use the worker.",
            flush=True,
        )
        if max_session_minutes > 0:
            print(
                f"Auto-stop after {max_session_minutes} minutes"
                + (
                    f"; idle auto-stop after {idle_timeout_minutes} minutes."
                    if idle_timeout_minutes > 0
                    else "."
                ),
                flush=True,
            )
        else:
            print("Auto-stop timer disabled.", flush=True)
        print(flush=True)

        started_at = time.time()
        last_heartbeat = started_at
        server_restarts = 0
        tunnel_restarts = 0
        max_restarts = 3
        while True:
            time.sleep(10)
            if server_process.poll() is not None:
                tail = log_tail(server_log)
                if server_restarts < max_restarts:
                    server_restarts += 1
                    wait_s = min(15, 3 * server_restarts)
                    log(
                        f"llama-server exited with code {server_process.returncode}. "
                        f"Watchdog restarting in {wait_s}s ({server_restarts}/{max_restarts})..."
                    )
                    if tail:
                        log("Last llama-server log lines:\n" + tail)
                    time.sleep(wait_s)
                    server_process = subprocess.Popen(
                        server_command(active_extra_flags),
                        stdout=server_log_fh,
                        stderr=subprocess.STDOUT,
                        env=server_env,
                    )
                    wait_for_local_server(port, api_key, server_process, timeout=600)
                    log("llama-server restarted and ready.")
                    continue
                raise RuntimeError(
                    f"llama-server exited with code {server_process.returncode} "
                    f"after {max_restarts} watchdog restarts. See {server_log}"
                    + (f"\n--- {server_log.name} (last lines) ---\n{tail}" if tail else "")
                )
            if tunnel_process.poll() is not None:
                if tunnel_restarts < max_restarts:
                    tunnel_restarts += 1
                    wait_s = min(15, 3 * tunnel_restarts)
                    log(
                        f"cloudflared exited with code {tunnel_process.returncode}. "
                        f"Watchdog restarting tunnel in {wait_s}s "
                        f"({tunnel_restarts}/{max_restarts})..."
                    )
                    time.sleep(wait_s)
                    tunnel_process, public_url = start_tunnel(cloudflared, port)
                    print("\n" + "=" * 72, flush=True)
                    print("TUNNEL RESTARTED - UPDATE ENDPOINT IN CHASSIS", flush=True)
                    print(f"CHASSIS_ENDPOINT={public_url}", flush=True)
                    print(f"CHASSIS_API_KEY={api_key}", flush=True)
                    print(f"CHASSIS_MODEL_ID={model_name}", flush=True)
                    print("=" * 72, flush=True)
                    continue
                raise RuntimeError(
                    f"cloudflared exited with code {tunnel_process.returncode} "
                    f"after {max_restarts} watchdog restarts. "
                    f"See {LOG_DIR / 'cloudflared.log'}"
                )
            now = time.time()
            if max_session_minutes > 0 and now - started_at >= max_session_minutes * 60:
                log(f"Reached the {max_session_minutes}-minute session limit. Shutting down.")
                break
            if idle_timeout_minutes > 0:
                try:
                    idle_seconds = now - server_log.stat().st_mtime
                except OSError:
                    idle_seconds = 0
                if idle_seconds >= idle_timeout_minutes * 60:
                    log(
                        f"No inference activity for {idle_timeout_minutes} minutes. "
                        "Shutting down to save Colab GPU quota."
                    )
                    break
            if now - last_heartbeat >= 60:
                last_heartbeat = now
                elapsed = int(now - started_at)
                log(
                    f"Worker alive ({elapsed // 60}m {elapsed % 60}s elapsed): {public_url}"
                )
    except KeyboardInterrupt:
        log("Interrupted by user; shutting down.")
    finally:
        for process in (tunnel_process, server_process):
            if process is not None and process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
        try:
            server_log_fh.close()
        except Exception:
            pass
        log("Worker stopped.")


if __name__ == "__main__":
    main()
'''


def _md_code(value: str) -> str:
    return "`" + value.replace("`", "'") + "`"


def _build_markdown_cells(
    *,
    target: str,
    model_name: str,
    source_summary: str,
    max_session_minutes: int,
    idle_timeout_minutes: int,
) -> tuple[list[str], list[str]]:
    if target == "kaggle":
        intro = [
            "# Chassis — Kaggle Free GPU Worker (Experimental)\n",
            "\n",
            f"Generated for remote model ID {_md_code(model_name)}.\n",
            f"Model source: {_md_code(source_summary)}.\n",
            "\n",
            "## How to use\n",
            "1. In Kaggle, open **Settings → Accelerator** and choose **GPU T4 x2** or "
            "**GPU P100**, and ensure **Internet** is turned **On**.\n",
            "2. Run the single code cell below. It installs `llama.cpp`, downloads the model, "
            "starts `llama-server`, warms up and benchmarks the model, opens a free Cloudflare "
            "Quick Tunnel, health-checks the public endpoint, and prints `CHASSIS_ENDPOINT`, "
            "`CHASSIS_API_KEY`, `CHASSIS_MODEL_ID`, and `CHASSIS_WARM_OUTPUT_TPS`.\n",
            "3. Keep the cell running. Paste `CHASSIS_ENDPOINT` into Chassis → Runtimes → "
            "Remote OpenAI Endpoints. The matching API key is prefilled when you generate this "
            f"notebook; use remote model ID {_md_code(model_name)} when connecting the model.\n",
            "\n",
            "> **Kaggle policy warning (Experimental):** Kaggle documents free GPU access "
            "for notebook workloads and has warned against running persistent LLM hosting or "
            "inference APIs on free notebooks. Sessions can be terminated without warning and "
            "account restrictions are possible. Use only at your own risk for personal "
            "interactive experiments, and stop the session immediately when finished. Traffic "
            "between your machine and Kaggle passes through Cloudflare.\n",
            "\n",
            f"Auto-stop: {max_session_minutes} minute session limit"
            + (
                f", {idle_timeout_minutes} minute idle timeout.\n"
                if idle_timeout_minutes > 0
                else ", idle timeout disabled.\n"
            ),
        ]
        next_steps = [
            "## After the Kaggle cell prints the endpoint\n",
            "\n",
            "1. In Chassis → **Runtimes** → **Remote OpenAI Endpoints**, paste the printed "
            "endpoint URL into **Endpoint URL** (the API key field should already contain the "
            "generated key).\n",
            "2. Click **Save remote runtime**, select your registered model, set **Remote model "
            f"ID** to {_md_code(model_name)}, and click **Connect model**.\n",
            "3. Use **Check health** and **Quick Completion Check** to verify the tunnel and "
            "model are reachable.\n",
            "\n",
            "### Troubleshooting\n",
            "- If the cell says no GPU is available, enable GPU T4 x2 or P100 in **Settings → "
            "Accelerator** and rerun.\n",
            "- Make sure **Internet** is enabled in Kaggle notebook settings so downloads and "
            "Cloudflare Quick Tunnel can connect.\n",
            "- Logs stay in `/kaggle/working/chassis-kaggle/logs/`.\n",
            "- If the session disconnects, rerun the cell to print a new endpoint URL.\n",
        ]
        return intro, next_steps

    intro = [
        "# Chassis — Google Colab Free GPU Worker\n",
        "\n",
        f"Generated for remote model ID {_md_code(model_name)}.\n",
        f"Model source: {_md_code(source_summary)}.\n",
        "\n",
        "## How to use\n",
        "1. In Colab, open **Runtime → Change runtime type** and select a **GPU** "
        "(T4 is enough for small quantized models).\n",
        "2. Run the single code cell below. It installs `llama.cpp`, downloads the model, "
        "starts `llama-server`, warms up and benchmarks the model, opens a free Cloudflare "
        "Quick Tunnel, health-checks the public endpoint, and prints `CHASSIS_ENDPOINT`, "
        "`CHASSIS_API_KEY`, `CHASSIS_MODEL_ID`, and `CHASSIS_WARM_OUTPUT_TPS`.\n",
        "3. Keep the cell running. Paste `CHASSIS_ENDPOINT` into Chassis → Runtimes → "
        "Remote OpenAI Endpoints. The matching API key is prefilled when you generate this "
        f"notebook; use remote model ID {_md_code(model_name)} when connecting the model.\n",
        "\n",
        "> **Free Colab caveats:** free sessions can disconnect or be reclaimed without "
        "warning, and GPU availability/hours are not guaranteed (a T4 is typical, not "
        "guaranteed). Google's Colab FAQ restricts remote-control and web-service use on "
        "free managed runtimes without compute units; use this only for personal "
        "interactive work and stop the cell when you are done. Chassis cannot start or "
        "stop Colab for you because Colab has no provisioning API. The tunnel is public "
        "but the API is protected by the generated API key. Traffic between your machine "
        "and Colab passes through Cloudflare.\n",
        "\n",
        f"Auto-stop: {max_session_minutes} minute session limit"
        + (
            f", {idle_timeout_minutes} minute idle timeout.\n"
            if idle_timeout_minutes > 0
            else ", idle timeout disabled.\n"
        ),
    ]
    next_steps = [
        "## After the Colab cell prints the endpoint\n",
        "\n",
        "1. In Chassis → **Runtimes** → **Remote OpenAI Endpoints**, paste the printed "
        "endpoint URL into **Endpoint URL** (the API key field should already contain the "
        "generated key).\n",
        "2. Click **Save remote runtime**, select your registered model, set **Remote model "
        f"ID** to {_md_code(model_name)}, and click **Connect model**.\n",
        "3. Use **Check health** and **Quick Completion Check** to verify the tunnel and "
        "model are reachable.\n",
        "\n",
        "### Troubleshooting\n",
        "- If the cell says no GPU is available, switch the runtime to a GPU and rerun.\n",
        "- Official `llama.cpp` Linux CUDA binaries require glibc 2.38+ (Ubuntu 24.04), "
        "while Colab runs Ubuntu 22.04. On incompatible hosts the cell automatically "
        "compiles `llama.cpp` from source for the detected GPU architecture; the first run "
        "takes several extra minutes and the build is reused while `/content` survives.\n",
        "- If `llama-server` exits early, the cell prints the last lines of "
        "`/content/chassis-colab/logs/llama-server.log`; full logs stay in "
        "`/content/chassis-colab/logs/`.\n",
        "- If the tunnel URL does not respond from Chassis, rerun the cell; free Quick "
        "Tunnel hostnames can take a minute to become reachable.\n",
        "- If the Colab runtime disconnects, rerun the cell: it reuses the downloaded model "
        "while `/content` survives, then prints a new endpoint URL to paste into Chassis.\n",
        "- Keep the API key in sync: if you regenerate the notebook, update the remote "
        "runtime's stored API key in Chassis.\n",
    ]
    return intro, next_steps


def _cell(cell_type: str, cell_id: str, lines: list[str]) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "cell_type": cell_type,
        "id": cell_id,
        "metadata": {},
        "source": lines,
    }
    if cell_type == "code":
        payload["execution_count"] = None
        payload["outputs"] = []
    return payload


def build_colab_notebook(
    *,
    source_type: str,
    target: str = "colab",
    hf_repo: str | None = None,
    hf_quant: str | None = None,
    gguf_url: str | None = None,
    gguf_filename: str | None = None,
    hf_token: str | None = None,
    model_name: str | None = None,
    ctx_size: int = 8192,
    parallel: int = 2,
    max_session_minutes: int = 180,
    idle_timeout_minutes: int = 60,
) -> dict[str, Any]:
    """Build a downloadable .ipynb bundle and its standalone bootstrap script."""
    if target not in ("colab", "kaggle"):
        raise ColabBundleError(
            "Target platform must be 'colab' or 'kaggle'.",
            code="colab_invalid_target",
        )
    if source_type not in ("hf_repo", "gguf_url"):
        raise ColabBundleError(
            "Model source must be 'hf_repo' or 'gguf_url'.",
            code="colab_invalid_source",
        )
    if not 512 <= ctx_size <= 131072:
        raise ColabBundleError(
            "Context size must be between 512 and 131072.",
            code="colab_invalid_options",
        )
    if not 1 <= parallel <= 8:
        raise ColabBundleError(
            "Parallel slots must be between 1 and 8.",
            code="colab_invalid_options",
        )
    if max_session_minutes != 0 and not 15 <= max_session_minutes <= 720:
        raise ColabBundleError(
            "Max session minutes must be 0 (disabled) or between 15 and 720.",
            code="colab_invalid_options",
        )
    if not 0 <= idle_timeout_minutes <= 720:
        raise ColabBundleError(
            "Idle timeout minutes must be between 0 and 720.",
            code="colab_invalid_options",
        )

    if source_type == "hf_repo":
        repo = _validate_hf_repo(hf_repo)
        quant = _validate_hf_quant(hf_quant)
        url = None
        filename = None
        source_summary = f"HF repo {repo} ({quant})"
        fallback_name = _derive_model_name(
            source_type="hf_repo",
            hf_repo=repo,
            hf_quant=quant,
            gguf_url=None,
            gguf_filename=None,
        )
    else:
        repo = None
        quant = None
        url = _validate_gguf_url(gguf_url)
        filename = _derive_gguf_filename(gguf_filename, url)
        source_summary = f"GGUF URL {url}"
        fallback_name = _derive_model_name(
            source_type="gguf_url",
            hf_repo=None,
            hf_quant=None,
            gguf_url=url,
            gguf_filename=filename,
        )

    resolved_model_name = _validate_model_name(model_name, fallback_name)
    token = _validate_hf_token(hf_token)
    api_key = f"{target}_{secrets.token_urlsafe(24)}"
    work_dir = (
        "/kaggle/working/chassis-kaggle" if target == "kaggle" else "/content/chassis-colab"
    )
    log_prefix = f"chassis-{target}"

    config: dict[str, Any] = {
        "target": target,
        "work_dir": work_dir,
        "log_prefix": log_prefix,
        "source_type": source_type,
        "hf_repo": repo,
        "hf_quant": quant,
        "gguf_url": url,
        "gguf_filename": filename,
        "hf_token": token,
        "model_name": resolved_model_name,
        "api_key": api_key,
        "ctx_size": ctx_size,
        "parallel": parallel,
        "n_gpu_layers": "auto",
        "flash_attn": "auto",
        "cache_type_k": "q8_0",
        "cache_type_v": "q8_0",
        "max_session_minutes": max_session_minutes,
        "idle_timeout_minutes": idle_timeout_minutes,
        "port": _DEFAULT_PORT,
    }
    config_literal = pprint.pformat(config, width=96, sort_dicts=False)
    script = _script_template().replace("__CONFIG__", config_literal)

    intro_lines, next_steps_lines = _build_markdown_cells(
        target=target,
        model_name=resolved_model_name,
        source_summary=source_summary,
        max_session_minutes=max_session_minutes,
        idle_timeout_minutes=idle_timeout_minutes,
    )
    notebook = {
        "cells": [
            _cell("markdown", "chassis-intro", intro_lines),
            _cell("code", "chassis-bootstrap", script.splitlines(keepends=True)),
            _cell("markdown", "chassis-next-steps", next_steps_lines),
        ],
        "metadata": {
            "colab": {"provenance": [], "toc_visible": True},
            "kernelspec": {
                "display_name": "Python 3",
                "language": "python",
                "name": "python3",
            },
            "language_info": {"name": "python"},
        },
        "nbformat": 4,
        "nbformat_minor": 5,
    }
    filename_out = f"chassis-{target}-{_slugify(resolved_model_name)}.ipynb"
    return {
        "target": target,
        "filename": filename_out,
        "notebook": notebook,
        "script": script,
        "api_key": api_key,
        "model_name": resolved_model_name,
        "source_type": source_type,
        "source_summary": source_summary,
        "local_port": _DEFAULT_PORT,
        "ctx_size": ctx_size,
        "parallel": parallel,
        "max_session_minutes": max_session_minutes,
        "idle_timeout_minutes": idle_timeout_minutes,
        "notebook_json": json.dumps(notebook, indent=2),
    }
