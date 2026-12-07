"""Entry point for running AudioScribe desktop GUI."""

from __future__ import annotations

import sys

from PySide6.QtWidgets import QApplication

from .config import AppConfig
from .cuda_env import configure_cuda_dll_paths
from .ui.main_window import MainWindow


def main() -> int:
    # Ensure pip-installed cuBLAS/cuDNN DLLs are registered before any ML import
    configure_cuda_dll_paths()

    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setApplicationName("AudioScribe")
    app.setOrganizationName("AudioScribe")

    config = AppConfig.load()
    window = MainWindow(config)
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
