"""Synthetic PNG rendering, including the PowerShell export loop without a desktop license."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import unittest
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from PIL import Image
from pptx import Presentation

from kowiki.quality import visual, windows_render
from kowiki.registry import digest
from kowiki.workspace.store import Store


def slides(count):
    deck = Presentation()
    for n in range(count):
        slide = deck.slides.add_slide(deck.slide_layouts[6])
        slide.shapes.add_textbox(1, 1, 10000, 10000).text = str(n + 1)
    raw = BytesIO()
    deck.save(raw)
    return raw.getvalue()


class PageRendering(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.store = Store(self.root)
        self.raw = slides(13)
        self.report = {"artifacts": {"pptx": {"sha256": digest(self.raw)}}}
        self.enterContext(patch.object(visual, "which", return_value=None))

    def render(self):
        return visual.render_trial(self.store, "test", self.raw, self.report)

    def test_registration_without_automation_and_wps_alias(self):
        seen = []
        def lookup(root, key):
            seen.append(key)
            return "one" if key.startswith("PowerPoint") else "two"

        registry = SimpleNamespace(HKEY_CLASSES_ROOT=0, QueryValue=lookup)
        with (patch.dict(sys.modules, winreg=registry),
              patch.object(windows_render.sys, "platform", "win32"),
              patch.object(windows_render, "_powershell", return_value=Path(__file__)),
              patch.object(subprocess, "run") as run):
            self.assertEqual([p for _, p in windows_render.engines()], ["PowerPoint.Application", "KWPP.Application"])
            self.assertTrue(visual.available())
            self.assertIn("WPP.Application\\CLSID", seen)
            run.assert_not_called()
            registry.QueryValue = lambda root, key: "" if not key.startswith("WPP.") else "two"
            self.assertEqual(list(windows_render.engines()), [("WPS 演示", "WPP.Application")])

    def test_failed_office_output_isolated_and_wps_all_thirteen_pages_in_order(self):
        paths = []
        def export(command, *, cwd, env, **options):
            paths.append(cwd)
            self.assertNotIn("DEEPSEEK_API_KEY", env)
            self.assertEqual((cwd / "draft.pptx").read_bytes(), self.raw)
            self.assertEqual(command[1:5], ["-NoProfile", "-NonInteractive", "-STA", "-Command"])
            self.assertTrue(options["check"])
            self.assertGreater(options["timeout"], 0)
            if env["KOWIKI_SLIDES_APP"] == "PowerPoint.Application":
                Image.new("RGB", (10, 10), "red").save(cwd / "page-1.png")
                return
            self.assertEqual(env["KOWIKI_SLIDES_APP"], "KWPP.Application")
            self.assertFalse((cwd / "page-1.png").exists())
            for n in range(13, 0, -1):
                Image.new("RGB", (96, 54), (n, 99, 88)).save(cwd / f"page-{n}.png")

        with (patch.dict(os.environ, DEEPSEEK_API_KEY="synthetic"),
              patch.object(windows_render, "_powershell", return_value=Path("powershell.exe")),
              patch.object(windows_render, "engines", return_value=windows_render._PROGRAMS[:2]),
              patch.object(subprocess, "run", side_effect=export)):
            self.assertTrue(visual.available())
            self.assertFalse(paths)
            result = self.render()
        self.assertEqual(len(paths), 2)
        self.assertTrue(all(not p.exists() for p in paths))
        self.assertEqual(result["engine"], "WPS 演示")
        self.assertEqual(len(result["pages"]), 13)
        for n, sha in enumerate(result["pages"], 1):
            with Image.open(BytesIO(self.store.blob("test", sha))) as image:
                self.assertEqual(image.getpixel((1, 1)), (n, 99, 88))
        with patch.object(windows_render, "engines", return_value=[]):
            self.assertFalse(visual.available())
            self.assertEqual(self.render(), result)

    def test_timeout_corrupt_output_and_untrusted_deck_never_publish(self):
        with (patch.object(windows_render, "engines", return_value=windows_render._PROGRAMS[:2]),
              patch.object(windows_render, "export") as export):
            self.report["artifacts"]["pptx"]["sha256"] = "0" * 64
            with self.assertRaisesRegex(ValueError, "生成回执"):
                self.render()
            export.assert_not_called()
            self.report["artifacts"]["pptx"]["sha256"] = digest(self.raw)
            def broken(root, program):
                if program.startswith("PowerPoint"):
                    raise subprocess.TimeoutExpired("powershell.exe", 120)
                for i in range(13):
                    (root / f"page-{i+1}.png").write_bytes(b"bad")
            export.side_effect = broken
            with self.assertRaisesRegex(ValueError, "PowerPoint 超时.*WPS 演示 失败"):
                self.render()
            self.assertIsNone(visual.read(self.store, "test", digest(self.raw)))
        with (patch.object(windows_render, "engines", return_value=[]),
              self.assertRaisesRegex(ValueError, "PowerPoint.*WPS.*LibreOffice")):
            self.render()

    def test_powershell_export_and_cleanup_with_standin_objects(self):
        shell = str(windows_render._powershell()) if sys.platform == "win32" else shutil.which("pwsh")
        if not shell:
            self.skipTest("需要 PowerShell，Windows CI 运行此项")
        # Replace only COM construction. Execute the actual script on both success and failure.
        script = windows_render._EXPORT.replace("New-Object -ComObject $env:KOWIKI_SLIDES_APP", "$testApp")
        harness = r"""
$ErrorActionPreference = 'Stop'
$testApp = [pscustomobject]@{ AutomationSecurity=1; Presentations=[pscustomobject]@{} }
$testSlides = [pscustomobject]@{ Count=13 }
$testDeck = [pscustomobject]@{
    Slides=$testSlides; PageSetup=[pscustomobject]@{ SlideWidth=960; SlideHeight=540 }; Closed=$false
}
$testApp.Presentations | Add-Member ScriptMethod Open {
    param($path,$readOnly,$untitled,$window)
    if ($testApp.AutomationSecurity -ne 3 -or $readOnly -ne -1 -or $untitled -ne 0 -or $window -ne 0 -or
        $path -ne (Join-Path (Get-Location) 'draft.pptx')) { throw 'unsafe open' }
    return $testDeck
}
$testDeck | Add-Member ScriptMethod Close { $this.Closed=$true }
$testSlides | Add-Member ScriptMethod Item {
    param($number)
    $item = [pscustomobject]@{ Number=$number }
    $item | Add-Member ScriptMethod Export {
        param($path,$format,$w,$h)
        if ($testApp.AutomationSecurity -ne 1 -or $format -ne 'PNG' -or $w -ne 1280 -or $h -ne 720) {
            throw 'bad export'
        }
        if ($fail -and $this.Number -eq 3) { throw 'interrupted' }
        [IO.File]::WriteAllText($path, [string]$this.Number)
    }
    return $item
}
foreach ($fail in @($false,$true)) {
    $testDeck.Closed=$false
    try {
        & { SCRIPT }
        if ($fail) { throw 'expected an export failure' }
    } catch {
        if (-not $fail -or $_.Exception.Message -notlike '*interrupted*') { throw }
    }
    if (-not $testDeck.Closed -or $testApp.AutomationSecurity -ne 1) { throw 'not released' }
}
Write-Output "OK export and cleanup"
"""
        subprocess.run([shell, "-NoProfile", "-NonInteractive", "-Command", harness.replace("SCRIPT", script)],
                       cwd=self.root, check=True, timeout=30)
        for n in range(1, 14):
            self.assertEqual((self.root / f"page-{n}.png").read_text(), str(n))
