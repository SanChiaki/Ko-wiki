"""Exercise the architecture checks on small, intentionally invalid source trees."""

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from boundaries import check, inspect_source


class Boundaries(TestCase):
    def test_reject_policy_in_routes(self):
        for code, source in (
            ("HTTP_IMPORT", "from ..agent import dsh as remote"),
            ("HTTP_IMPORT", "from ..builder import runs"),
            ("HTTP_IMPORT", "from ..workspace.store import Actor"),
            ("HTTP_IMPORT", "import subprocess as sp"),
            ("DYNAMIC", "__import__('anything')"),
            ("HTTP_IMPORT", "from ..quality.assessment import score"),
            ("HOST_POLICY", "def score_case(a): return a*0.7"),
            ("HOST_POLICY", "system_prompt = request['question']"),
            ("HOST_WRITE", "p['records']['decision']['value'] = 12"),
            ("HOST_WRITE", "report.update(threshold=80)"),
            ("HOST_WRITE", "message.setdefault('judgment', 'yes')"),
            ("HOST_WRITE", "report['pages'].append(fragment)"),
            ("HOST_WRITE", "body['text'] += '附加条件'"),
            ("HOST_WRITE", "b.update(request='附加要求')"),
            ("HOST_WRITE", "b['gates']['canPublish'] = True"),
            ("HOST_WRITE", "b['trialSources']['history'] = True"),
            ("HOST_WRITE", "b['signable'].append('page1')"),
            ("HOST_WRITE", "body['files'].append(other)"),
            ("PROMPT", "send('你是技术专家，只能输出 JSON')"),
        ):
            with self.subTest(source=source):
                self.reject(code, "studio/server.py", source)

    def reject(self, code, path, source):
        errors = inspect_source(Path("kowiki", path), source, set(), {})
        self.assertIn(f"[{code}]", " ".join(errors), (path, source))

    def test_new_host_module_and_reexport_body(self):
        self.reject(
            "HTTP_SURFACE", "studio/pricing.py", "from ..ontology import require"
        )
        self.reject("REEXPORT", "studio/__init__.py", "def calculate(): return 1")
        self.reject("REEXPORT", "studio/__init__.py", "__all__ = another = ['value']")

    def test_no_back_edges(self):
        self.reject("NO_STUDIO", "workspace/commands.py", "from .. import studio")
        self.reject(
            "NO_STUDIO", "quality/cli.py", "from ..studio.server import Server as S"
        )
        self.reject("PORTABLE", "agent/tools.py", "from kowiki.builder import study")
        self.reject("PORTABLE", "agent/projection.py", "from .. import viewer")
        self.reject("INDEPENDENT", "quality/rubric.py", "from ..builder import bridge")
        self.reject("EXAMPLE", "workspace/service.py", "from ..samples import stock")
        self.reject(
            "MODEL_CHANNEL",
            "workspace/agent_host.py",
            "from ..agent.dsh import run as call",
        )
        self.reject(
            "MODEL_CHANNEL", "workspace/commands.py", "return_value = dsh.run(s)"
        )

    def test_indirect_host_dependency(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name, code in {
                "agent/tmp.py": "def build():\n from .. import common",
                "common.py": "from .workspace import projects",
                "workspace/projects.py": "def build(): pass",
            }.items():
                p = root / "kowiki" / name
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(code, encoding="utf-8")
            errors, count = check(root)
            self.assertEqual(count, 3)
            self.assertTrue(
                any("[TRANSITIVE]" in e and "common" in e for e in errors), errors
            )

    def test_compatibility_is_import_only(self):
        self.reject(
            "DYNAMIC",
            "workspace/helper.py",
            "from importlib import import_module as load",
        )
        self.reject("REEXPORT", "studio/store.py", "from ..agent import dsh")
        self.reject(
            "REEXPORT",
            "studio/__init__.py",
            "from ..workspace import service as assistant",
        )
        self.reject(
            "REEXPORT", "studio/tasks/__init__.py", "from subprocess import Popen"
        )
        self.reject("HTTP_IMPORT", "studio/server.py", "import workspace.commands")

    def test_http_and_display_are_legal(self):
        code = "from ..workspace import commands\n\ndef read(s): return s['pages']"
        errors = inspect_source(Path("kowiki/studio/server.py"), code, set(), {})
        self.assertEqual(errors, [])
