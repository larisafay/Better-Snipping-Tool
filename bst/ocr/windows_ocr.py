"""Local Windows 11 OCR using built-in Windows.Media.Ocr.OcrEngine (zero unsigned binaries)."""

from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
from dataclasses import dataclass, field
from typing import Any, Dict, List

from PySide6.QtCore import QRectF
from PySide6.QtGui import QImage

from bst.models.project import qimage_to_png_bytes


EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b")
PHONE_RE = re.compile(
    r"(?<!\w)(?:\+?\d{1,3}[\s.\-]?)?(?:\(\d{3}\)|\d{3})[\s.\-]?\d{3}[\s.\-]?\d{4}(?!\w)"
)

_POWERSHELL_OCR_SCRIPT = r"""
param([string]$ImagePath)
$ErrorActionPreference = 'Stop'

Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Storage.StorageFile, Windows.Storage, ContentType=WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics.Imaging, ContentType=WindowsRuntime]
$null = [Windows.Graphics.Imaging.SoftwareBitmap, Windows.Graphics.Imaging, ContentType=WindowsRuntime]
$null = [Windows.Media.Ocr.OcrEngine, Windows.Media.Ocr, ContentType=WindowsRuntime]

$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
})[0]

function Await($WinRtTask, $ResultType) {
    $asTask = $asTaskGeneric.MakeGenericMethod($ResultType)
    $netTask = $asTask.Invoke($null, @($WinRtTask))
    $netTask.Wait(-1) | Out-Null
    return $netTask.Result
}

$file = Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync($ImagePath)) ([Windows.Storage.StorageFile])
$stream = Await ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
$decoder = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
$bitmap = Await ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])

$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
if ($null -eq $engine) {
    $langs = [Windows.Media.Ocr.OcrEngine]::AvailableRecognizerLanguages
    if ($langs.Count -gt 0) {
        $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($langs[0])
    }
}
if ($null -eq $engine) {
    throw "No Windows OCR language pack is installed."
}

$ocrResult = Await ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])

$linesOut = @()
foreach ($line in $ocrResult.Lines) {
    $wordsOut = @()
    $minX = [double]::PositiveInfinity
    $minY = [double]::PositiveInfinity
    $maxX = [double]::NegativeInfinity
    $maxY = [double]::NegativeInfinity
    foreach ($w in $line.Words) {
        $r = $w.BoundingRect
        if ($r.X -lt $minX) { $minX = $r.X }
        if ($r.Y -lt $minY) { $minY = $r.Y }
        if (($r.X + $r.Width) -gt $maxX) { $maxX = $r.X + $r.Width }
        if (($r.Y + $r.Height) -gt $maxY) { $maxY = $r.Y + $r.Height }
        $wordsOut += [PSCustomObject]@{
            text = $w.Text
            bbox = @([double]$r.X, [double]$r.Y, [double]$r.Width, [double]$r.Height)
        }
    }
    if ($wordsOut.Count -gt 0) {
        $linesOut += [PSCustomObject]@{
            text = $line.Text
            bbox = @($minX, $minY, ($maxX - $minX), ($maxY - $minY))
            words = $wordsOut
        }
    }
}

$payload = [PSCustomObject]@{
    full_text = ($linesOut | ForEach-Object { $_.text }) -join "`n"
    lines = $linesOut
}
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$payload | ConvertTo-Json -Depth 6 -Compress
"""


@dataclass
class OcrWord:
    text: str
    bbox: QRectF


@dataclass
class OcrLine:
    text: str
    bbox: QRectF
    words: List[OcrWord] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "text": self.text,
            "bbox": [self.bbox.x(), self.bbox.y(), self.bbox.width(), self.bbox.height()],
            "words": [
                {
                    "text": w.text,
                    "bbox": [w.bbox.x(), w.bbox.y(), w.bbox.width(), w.bbox.height()],
                }
                for w in self.words
            ],
        }


@dataclass
class OcrResult:
    full_text: str
    lines: List[OcrLine]


@dataclass
class SensitiveMatch:
    kind: str  # "email" or "phone"
    text: str
    rect: QRectF


def run_windows_ocr(image: QImage, timeout_seconds: int = 30) -> OcrResult:
    """Run local Windows 11 OCR on a QImage and return lines + word bounding boxes."""
    if image.isNull():
        return OcrResult(full_text="", lines=[])

    tmp_img = None
    tmp_ps1 = None
    try:
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as f:
            f.write(qimage_to_png_bytes(image))
            tmp_img = f.name

        with tempfile.NamedTemporaryFile(mode="w", suffix=".ps1", encoding="utf-8", delete=False) as pf:
            pf.write(_POWERSHELL_OCR_SCRIPT)
            tmp_ps1 = pf.name

        creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        proc = subprocess.run(
            [
                "powershell.exe",
                "-NoProfile",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                tmp_ps1,
                "-ImagePath",
                tmp_img,
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_seconds,
            creationflags=creation_flags,
        )
        if proc.returncode != 0:
            err = (proc.stderr or proc.stdout).strip()
            raise RuntimeError(f"Windows OCR failed: {err}")

        raw_out = proc.stdout.strip()
        if not raw_out:
            return OcrResult(full_text="", lines=[])

        data = json.loads(raw_out)
        raw_lines = data.get("lines") or []
        if isinstance(raw_lines, dict):
            raw_lines = [raw_lines]

        lines: List[OcrLine] = []
        for rl in raw_lines:
            lb = rl.get("bbox", [0, 0, 0, 0])
            raw_words = rl.get("words") or []
            if isinstance(raw_words, dict):
                raw_words = [raw_words]
            words = [
                OcrWord(
                    text=str(w.get("text", "")),
                    bbox=QRectF(
                        float(w["bbox"][0]),
                        float(w["bbox"][1]),
                        float(w["bbox"][2]),
                        float(w["bbox"][3]),
                    ),
                )
                for w in raw_words
            ]
            lines.append(
                OcrLine(
                    text=str(rl.get("text", "")),
                    bbox=QRectF(float(lb[0]), float(lb[1]), float(lb[2]), float(lb[3])),
                    words=words,
                )
            )

        full_text = "\n".join(line.text for line in lines)
        return OcrResult(full_text=full_text, lines=lines)
    finally:
        for p in (tmp_img, tmp_ps1):
            if p and os.path.exists(p):
                try:
                    os.remove(p)
                except OSError:
                    pass


def detect_sensitive_regions(ocr_result: OcrResult) -> List[SensitiveMatch]:
    """Detect emails and phone numbers in OCR output and compute tight bounding boxes."""
    matches: List[SensitiveMatch] = []

    for line in ocr_result.lines:
        # Build joined text from words with character offsets so we can map regex spans to word rects
        spans: List[tuple[int, int, OcrWord]] = []
        parts: List[str] = []
        cursor = 0
        for idx, word in enumerate(line.words):
            if idx > 0:
                parts.append(" ")
                cursor += 1
            start = cursor
            parts.append(word.text)
            cursor += len(word.text)
            spans.append((start, cursor, word))
        joined = "".join(parts) if spans else line.text

        for kind, regex in (("email", EMAIL_RE), ("phone", PHONE_RE)):
            for m in regex.finditer(joined):
                m_start, m_end = m.start(), m.end()
                hit_rects = [
                    w.bbox for (ws, we, w) in spans if we > m_start and ws < m_end
                ]
                if hit_rects:
                    union = QRectF(hit_rects[0])
                    for r in hit_rects[1:]:
                        union = union.united(r)
                else:
                    union = QRectF(line.bbox)
                matches.append(SensitiveMatch(kind=kind, text=m.group(0), rect=union))

    return matches
