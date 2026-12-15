"""Entrypoint for Better-Snipping-Tool (runs directly from Python source, no .exe required)."""

from __future__ import annotations

import argparse
import sys

from bst.capture.screen_capture import enable_dpi_awareness


def main(argv: list[str] | None = None) -> int:
    enable_dpi_awareness()
    try:
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("BetterSnippingTool.App.1")
    except Exception:
        pass

    parser = argparse.ArgumentParser(description="Better Snipping Tool")
    parser.add_argument("file", nargs="?", help="Optional image or .bstproject file to open")
    parser.add_argument("--snip", action="store_true", help="Start immediately in capture mode")
    args = parser.parse_args(argv)

    from PySide6.QtCore import Qt, QTimer
    from PySide6.QtWidgets import QApplication

    from bst import APP_NAME
    from bst.ui.main_window import MainWindow

    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )

    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)

    window = MainWindow()
    if args.file:
        window.show()
        window.open_path(args.file)
    elif args.snip:
        QTimer.singleShot(80, window.start_capture)
    else:
        window.show()

    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
