# Better-Snipping-Tool

A source-code-based Python / PySide6 replacement for Windows 11 Snipping Tool with live editable text objects, unlimited undo/redo, local Windows OCR, quick redaction, Light/Dark themes, and `.bstproject` session persistence — no unsigned `.exe` required (Windows Smart App Control friendly).

## One-Click Setup (Windows 11)

1. Make sure **Python 3.10+** is installed from [python.org](https://www.python.org/downloads/).
2. Double-click **`setup.bat`**. It automatically:
   - Creates a local `.venv`
   - Installs `PySide6`, `mss`, and `Pillow` via `python -m pip` (SAC-safe)
   - Creates the **`Better Snipping Tool`** shortcut with its icon and taskbar AppID
3. Double-click **`Better Snipping Tool`** to run — or right-click it → **Show more options** → **Pin to taskbar**.

## Manual Launch

```powershell
# Launch the editor
.\.venv\Scripts\python.exe main.py

# Or launch directly into capture mode
.\.venv\Scripts\python.exe main.py --snip
```

## Key Features

- **Capture Modes**: Rectangle, Freeform (transparent outside polygon), Window (DWM bounds highlight), Full Screen, plus 0/3/5/10s Delay.
- **Multi-Monitor & Crisp 1:1 Rendering**: Per-monitor overlays mapped to exact Win32 physical pixel bounds, 1:1 crisp display without auto-upscaling, and bit-exact lossless base-image export.
- **Editable Text Objects**: Click with the Text tool (`T`) to type immediately; automatically wraps and stays inside image bounds; double-click anytime to re-edit; supports all installed Windows fonts, size, color, bold/italic/underline, alignment, background fill, outline, and drop shadow.
- **Non-Destructive Markup**: Pen, Highlighter, Annotation Eraser, Rectangle, Rounded Rectangle, Ellipse, Line, Arrow, Emoji/Symbol Stamps, Number Callouts, Manual Redaction, and Undoable Crop.
- **Graphical Object Inspector & Unlimited Undo/Redo**: Visual stroke thickness presets + live stroke preview, plus unlimited `Ctrl+Z` / `Ctrl+Y`.
- **Light & Dark Themes**: Switch anytime in **⚙ Settings** (`Ctrl+,`).
- **Local Windows OCR & Quick Redact**: Uses built-in Windows 11 `Windows.Media.Ocr` locally to copy all/selected text, export `.txt`, and one-click redact detected emails & phone numbers.
- **`.bstproject` Persistence & Export**: Save/reopen fully editable sessions, or export to PNG, JPG, BMP, or WebP.

## Why Python?

This project was built specifically to run directly from Python source in response to **Windows Smart App Control (SAC)**, which blocks any `.exe` that isn't signed with a trusted code-signing certificate. By running directly through the official signed `python.exe` / `pythonw.exe` interpreters (and using Windows 11's built-in `Windows.Media.Ocr` locally), Better-Snipping-Tool works cleanly under SAC without requiring executable packaging or a paid certificate.

## Credits

- **Implementation**: Built with **Antigravity** using **Gemini 4 Neon (Medium)**.
- **Specification**: Initial product and functional specification drafted with **Windows Copilot**.

## License

MIT License — see [LICENSE](LICENSE) and [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
