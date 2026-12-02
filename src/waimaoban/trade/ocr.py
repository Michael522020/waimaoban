"""把单证图片识别成文字。识别结果只用于勾稽，不代替人工复核。"""

from __future__ import annotations

import logging
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from waimaoban.errors import ConfigError

logger = logging.getLogger("waimaoban.trade.ocr")

_DIGITS = str.maketrans("０１２３４５６７８９", "0123456789")
_SCRIPT = "".join(
    [
        "param([string]$Path)\n",
        "$ErrorActionPreference = 'Stop'\n",
        "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8\n",
        "$OutputEncoding = [System.Text.Encoding]::UTF8\n",
        "Add-Type -AssemblyName System.Runtime.WindowsRuntime\n",
        "$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | ",
        "Where-Object {\n",
        "  $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and\n",
        "  $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'\n",
        "})[0]\n",
        "function Await($WinRtTask, $ResultType) {\n",
        "  $asTask = $asTaskGeneric.MakeGenericMethod($ResultType)\n",
        "  $netTask = $asTask.Invoke($null, @($WinRtTask))\n",
        "  $netTask.Wait(-1) | Out-Null\n",
        "  $netTask.Result\n",
        "}\n",
        "$null = [Windows.Storage.StorageFile,Windows.Storage,ContentType=WindowsRuntime]\n",
        "$null = [Windows.Media.Ocr.OcrEngine,Windows.Foundation,ContentType=WindowsRuntime]\n",
        "$null = [Windows.Graphics.Imaging.BitmapDecoder,Windows.Foundation,",
        "ContentType=WindowsRuntime]\n",
        "$file = Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync($Path)) ",
        "([Windows.Storage.StorageFile])\n",
        "$stream = Await ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ",
        "([Windows.Storage.Streams.IRandomAccessStream])\n",
        "$decoder = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ",
        "([Windows.Graphics.Imaging.BitmapDecoder])\n",
        "$bitmap = Await ($decoder.GetSoftwareBitmapAsync()) ",
        "([Windows.Graphics.Imaging.SoftwareBitmap])\n",
        "$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()\n",
        "if ($null -eq $engine) { exit 2 }\n",
        "$result = Await ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])\n",
        "Write-Output $result.Text\n",
    ]
)


def normalize_ocr(text: str) -> str:
    """去掉识别结果里插在汉字和数字之间的空格。"""
    cleaned = text.replace("\u3000", " ").translate(_DIGITS)
    cleaned = cleaned.replace("．", ".").replace("。", ".")
    cleaned = re.sub(r"(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])", "", cleaned)
    cleaned = re.sub(r"\s*([:：])\s*", r"\1", cleaned)
    cleaned = re.sub(r"(?<=\d)\s*\.\s*(?=\d)", ".", cleaned)
    return cleaned.strip()


def recognize_image(path: Path) -> str:
    if sys.platform != "win32":
        raise ConfigError("当前系统没有图片识别组件，请改用 PDF、Word 或 TXT")
    raw = _windows_ocr(path)
    text = normalize_ocr(raw)
    if not text:
        raise ConfigError("图片里没有识别出文字，请换一张更清晰的单证")
    return text


def _decode(payload: bytes | None) -> str:
    data = payload or b""
    for encoding in ("utf-8-sig", "utf-8", "gbk"):
        try:
            return data.decode(encoding)
        except UnicodeError:
            continue
    return data.decode("utf-8", errors="replace")


def _windows_ocr(path: Path) -> str:
    with tempfile.NamedTemporaryFile(suffix=".ps1", delete=False) as handle:
        script = Path(handle.name)
    script.write_text(_SCRIPT, encoding="utf-8-sig")
    try:
        completed = subprocess.run(
            [
                "powershell.exe",
                "-NoProfile",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(script),
                "-Path",
                str(path),
            ],
            capture_output=True,
            timeout=45,
            check=False,
            env={**os.environ, "PYTHONIOENCODING": "utf-8"},
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        logger.warning("图片识别没有完成：%s", type(exc).__name__)
        raise ConfigError("图片识别失败，请改用 PDF、Word 或 TXT") from exc
    finally:
        script.unlink(missing_ok=True)
    if completed.returncode != 0:
        logger.warning("图片识别退出码 %s", completed.returncode)
        raise ConfigError("图片识别失败，请改用 PDF、Word 或 TXT")
    return _decode(completed.stdout)
