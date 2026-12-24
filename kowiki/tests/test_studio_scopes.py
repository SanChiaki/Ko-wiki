"""The Studio project namespace must not overlap with builder team grants."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from kowiki.builder import repository
from kowiki.sources import fingerprint
from kowiki.studio import cli
from kowiki.workspace import projects, service
from kowiki.workspace.store import Actor, Forbidden, Store, encode


class ProjectScopes(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.store = Store(folder.name)

    def test_reserved_prefix_rejected_before_project_or_import_assets(self):
        args = SimpleNamespace(
            id="team-example",
            dir=self.store.root,
            name="合成项目",
            type="generic",
            from_project=Path(self.store.root) / "nonexistent-source",
            candidate="demo",
            lock=None,
            registry=None,
            case=None,
        )
        for op in ("create", "import"):
            args.studio = op
            with self.subTest(op=op), self.assertRaisesRegex(ValueError, "team-"):
                cli.command(args)
        with self.assertRaisesRegex(ValueError, "team-"):
            self.store.create({"id": "team-example"})
        with self.store.connection(write=True) as db, self.assertRaisesRegex(ValueError, "team-"):
            Store._insert(db, {"id": "team-example", "rev": 1}, "甲", "新建工作稿")
        self.assertEqual(self.store.projects(), [])
        self.assertFalse(self.store.folder("team-example").exists())
        p = self.store.create(projects.new(self.store, "teamwork", "合成项目"))
        self.assertTrue(Actor("甲", "user", ("teamwork",)).allows(p["id"]))

    def test_legacy_collision_never_inherits_team_membership(self):
        team = "team-example"
        prior = projects.new(self.store, "legacy", "迁移前的合成项目")
        prior.update(id=team, rev=1)
        repository.initialize(self.store)
        developer = Actor("开发者甲", "developer", (team,))
        user = Actor("使用人乙", "user", (team,))
        with self.store.connection(write=True) as db:
            # Reproduce the old on-disk format without changing a real workspace.
            db.execute(
                "INSERT INTO versions VALUES(?,?,?,?,?,?,?)",
                (team, 1, "local", "2026-01-01", "旧项目", fingerprint(prior), encode(prior)),
            )
            draft = repository.create(db, {"name": "合成草稿", "team": team}, developer, False)
            self.assertEqual(repository.load(db, draft["id"], developer, False)["team"], team)
            self.assertEqual(repository.directory(db, user, False)["teams"], [team])
            with self.assertRaises(Forbidden):
                repository.load(db, draft["id"], user, False)
        state = self.store.get(team)
        for member in (developer, user):
            self.assertFalse(member.allows(team))
            with self.assertRaises(Forbidden):
                service.authorize(state, member)
        all_projects = Actor("本机核验", "developer", ("*",))
        service.authorize(state, all_projects)
        self.assertEqual(repository.teams(all_projects), [])
        self.assertEqual(state["id"], team)
