"""Windows CUDA/cuDNN DLL discovery and compute device detection."""

from __future__ import annotations

from dataclasses import dataclass
import ctypes
import os
from pathlib import Path
import site
import subprocess
import sys

_DLL_HANDLES: list[object] = []


@dataclass(frozen=True)
class ComputeDeviceInfo:
    device: str          # "cuda" or "cpu"
    compute_type: str    # "float16" or "int8"
    label: str           # Human-readable badge for UI
    gpu_name: str = ""
    warning: str = ""


def _candidate_nvidia_bin_dirs() -> list[Path]:
    roots: list[Path] = []
    try:
        roots.extend(Path(p) for p in site.getsitepackages())
    except Exception:
        pass
    roots.append(Path(sys.prefix) / "Lib" / "site-packages")

    seen: set[str] = set()
    bin_dirs: list[Path] = []
    for root in roots:
        nvidia_dir = root / "nvidia"
        if not nvidia_dir.is_dir():
            continue
        for sub in sorted(nvidia_dir.iterdir()):
            bin_dir = sub / "bin"
            if bin_dir.is_dir():
                norm = str(bin_dir.resolve()).lower()
                if norm not in seen:
                    seen.add(norm)
                    bin_dirs.append(bin_dir.resolve())
    return bin_dirs


def configure_cuda_dll_paths() -> list[str]:
    """Register pip-installed NVIDIA cuBLAS/cuDNN DLL directories on Windows."""
    added: list[str] = []
    current_path = os.environ.get("PATH", "")
    path_parts = [p for p in current_path.split(os.pathsep) if p]
    lower_existing = {p.lower() for p in path_parts}

    for bin_dir in _candidate_nvidia_bin_dirs():
        bin_str = str(bin_dir)
        if hasattr(os, "add_dll_directory"):
            try:
                handle = os.add_dll_directory(bin_str)
                _DLL_HANDLES.append(handle)
            except OSError:
                pass
        if bin_str.lower() not in lower_existing:
            path_parts.insert(0, bin_str)
            lower_existing.add(bin_str.lower())
        added.append(bin_str)

    if added:
        os.environ["PATH"] = os.pathsep.join(path_parts)
    return added


def _query_nvidia_gpu_name() -> str:
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        out = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=name", "--format=csv,noheader"],
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=3,
            creationflags=creationflags,
        )
        first_line = out.strip().splitlines()[0].strip() if out.strip() else ""
        return first_line
    except Exception:
        return ""


def _verify_cuda_runtime_dlls() -> tuple[bool, str]:
    """Verify cuBLAS 12 and cuDNN 9 DLLs can be loaded on Windows."""
    if os.name != "nt":
        return True, ""

    required = ["cublas64_12.dll"]
    for dll_name in required:
        try:
            ctypes.WinDLL(dll_name)
        except OSError as exc:
            return False, f"缺少 {dll_name}: {exc}"

    cudnn_candidates = ["cudnn_ops64_9.dll", "cudnn64_9.dll", "cudnn_ops_infer64_8.dll"]
    for dll_name in cudnn_candidates:
        try:
            ctypes.WinDLL(dll_name)
            return True, ""
        except OSError:
            continue
    return False, "未找到可用的 cuDNN 动态库 (cudnn_ops64_9.dll)"


def detect_compute_device() -> ComputeDeviceInfo:
    """Detect whether CUDA GPU inference is ready, else gracefully fall back to CPU."""
    configure_cuda_dll_paths()
    try:
        import ctranslate2

        cuda_count = ctranslate2.get_cuda_device_count()
    except Exception as exc:
        return ComputeDeviceInfo(
            device="cpu",
            compute_type="int8",
            label="CPU (int8)",
            warning=f"CUDA 探测失败，已回退至 CPU: {exc}",
        )

    if cuda_count > 0:
        ok, err = _verify_cuda_runtime_dlls()
        if ok:
            gpu_name = _query_nvidia_gpu_name() or "NVIDIA CUDA GPU"
            short_name = gpu_name.replace("NVIDIA GeForce ", "")
            return ComputeDeviceInfo(
                device="cuda",
                compute_type="float16",
                label=f"GPU: {short_name} (CUDA float16)",
                gpu_name=gpu_name,
            )
        return ComputeDeviceInfo(
            device="cpu",
            compute_type="int8",
            label="CPU (int8)",
            warning=f"检测到 GPU 但运行库未就绪，已回退至 CPU: {err}",
        )

    return ComputeDeviceInfo(
        device="cpu",
        compute_type="int8",
        label="CPU (int8)",
        warning="未检测到可用 CUDA 设备，已使用 CPU 模式。",
    )
