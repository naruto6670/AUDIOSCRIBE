"""Application configuration with JSON persistence."""

from __future__ import annotations

from dataclasses import asdict, dataclass
import json
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG_PATH = PROJECT_ROOT / "config.json"
DEFAULT_OUTPUT_DIR = PROJECT_ROOT / "outputs"
DEFAULT_MODEL_CACHE_DIR = PROJECT_ROOT / "models"

SUPPORTED_MODELS: list[tuple[str, str]] = [
    ("large-v3-turbo", "large-v3-turbo（推荐 · 1.6GB）"),
    ("medium", "medium（均衡 · 1.5GB）"),
    ("small", "small（轻量 · 500MB）"),
]

SUPPORTED_LANGUAGES: list[tuple[str, str]] = [
    ("auto", "自动检测"),
    ("en", "英文 (English)"),
    ("zh", "中文 (中文)"),
]

SUPPORTED_SPEAKER_COUNTS: list[tuple[int, str]] = [
    (0, "自动识别人数"),
    (2, "2 人（双人播客）"),
    (3, "3 人"),
    (4, "4 人"),
]


@dataclass
class AppConfig:
    device_name: str = ""
    model_size: str = "large-v3-turbo"
    language: str = "auto"
    auto_refine_on_stop: bool = True
    enable_diarization: bool = True
    speaker_count: int = 0
    auto_stop_on_silence: bool = True
    silence_stop_seconds: int = 15
    output_dir: str = str(DEFAULT_OUTPUT_DIR)
    model_cache_dir: str = str(DEFAULT_MODEL_CACHE_DIR)
    use_hf_mirror: bool = True
    hf_mirror_url: str = "https://hf-mirror.com"
    show_timestamps: bool = True
    theme: str = "light"

    @classmethod
    def load(cls, path: Path = DEFAULT_CONFIG_PATH) -> "AppConfig":
        if not path.exists():
            return cls()
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return cls()
        if not isinstance(raw, dict):
            return cls()

        defaults = asdict(cls())
        filtered = {k: v for k, v in raw.items() if k in defaults}
        merged = {**defaults, **filtered}
        # Clamp numeric fields defensively
        try:
            merged["silence_stop_seconds"] = max(5, min(300, int(merged["silence_stop_seconds"])))
        except (TypeError, ValueError):
            merged["silence_stop_seconds"] = 15
        return cls(**merged)

    def save(self, path: Path = DEFAULT_CONFIG_PATH) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(asdict(self), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
