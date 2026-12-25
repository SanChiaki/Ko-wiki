"""Render a trusted copy with desktop PowerPoint or WPS, without pywin32."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

_PROGRAMS = (
    ("Microsoft PowerPoint", "PowerPoint.Application"),
    ("WPS 演示", "KWPP.Application"),
    ("WPS 演示", "WPP.Application"),
)


def _powershell():
    return Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"


def engines():
    """Read registrations only. Never launch Office to decide whether to show a button."""
    if sys.platform != "win32" or not _powershell().is_file():
        return
    import winreg

    seen = set()
    for label, program in _PROGRAMS:
        try:
            clsid = winreg.QueryValue(winreg.HKEY_CLASSES_ROOT, program + r"\CLSID")
        except OSError:
            continue
        if clsid and clsid not in seen:
            seen.add(clsid)
            yield label, program


# Fixed filenames in a fresh directory. Do not interpolate a filename or any
# browser input into PowerShell. COM may return an existing desktop application.
_EXPORT = r"""
$ErrorActionPreference = 'Stop'
function Release-ComReference($instance) {
    if ($null -ne $instance -and [Runtime.InteropServices.Marshal]::IsComObject($instance)) {
        [void][Runtime.InteropServices.Marshal]::FinalReleaseComObject($instance)
    }
}
$root = (Get-Location).ProviderPath
$source = Join-Path $root 'draft.pptx'
$app = New-Object -ComObject $env:KOWIKI_SLIDES_APP
try {
    $decks = $app.Presentations
    $security = $app.AutomationSecurity
    try {
        if ($null -ne $security) { $app.AutomationSecurity = 3 }
        $deck = $decks.Open($source, -1, 0, 0)
    } finally {
        if ($null -ne $security) { $app.AutomationSecurity = $security }
    }
    $slides = $deck.Slides
    $size = $deck.PageSetup
    $scale = 1280.0 / [Math]::Max([double]$size.SlideWidth, [double]$size.SlideHeight)
    $width = [int]($scale * $size.SlideWidth)
    $height = [int]($scale * $size.SlideHeight)
    for ($n = 1; $n -le $slides.Count; $n++) {
        $slide = $slides.Item($n)
        try {
            $slide.Export((Join-Path $root ('page-' + $n + '.png')), 'PNG', $width, $height)
        } finally {
            Release-ComReference $slide
        }
    }
} finally {
    Release-ComReference $size
    Release-ComReference $slides
    try {
        if ($null -ne $deck) { $deck.Close() }
    } finally {
        Release-ComReference $deck
        Release-ComReference $decks
        Release-ComReference $app
    }
}
"""


def export(root, program):
    if program not in {p for _, p in _PROGRAMS}:
        raise ValueError("未知的 Office 渲染器")
    env = {k: os.environ[k] for k in (
        "SystemRoot", "WINDIR", "USERPROFILE", "APPDATA", "LOCALAPPDATA",
        "PATH", "TEMP", "TMP", "ProgramData", "ProgramFiles", "ProgramFiles(x86)",
    ) if k in os.environ}
    subprocess.run(
        [str(_powershell()), "-NoProfile", "-NonInteractive", "-STA", "-Command", _EXPORT],
        env={**env, "KOWIKI_SLIDES_APP": program},
        cwd=root, check=True, timeout=120, stdin=subprocess.DEVNULL, capture_output=True,
    )
