"""Two unrelated synthetic Agents over the same lending records. The model is a fixed transcript."""

from __future__ import annotations

import base64
import json
from contextlib import contextmanager
from unittest.mock import patch

from kowiki import registry, sdk
from kowiki.agent import dsh
from kowiki.builder import repository, service
from kowiki.tests import agent_fixture as base

history = base.history
TEAM = history.TEAM
SECOND = "催还通知"
# The second Agent answers the same transcript with its own decision and its own result object.
WORDS = {"chase": "remind", "memo": "notice", "核对单": "催还单", "是否追查": "是否催还", "追查状态": "催还状态"}
EXTRA = {"objects": [
    {"id": "loan", "fields": {"phone": ["联系方式", "string", ""]}},
    {"id": "notice", "label": "催还单", "description": "发给借用人的通知", "identity": "通知号",
     "fields": {"state": ["催还状态", "string"]}}],
    "relations": [["notice", "针对", "loan"]]}


class Host(base.Host):
    second = False
    extra = EXTRA

    def __call__(self, prompt, *, timeout):
        if not self.second:
            return super().__call__(prompt, timeout=timeout)
        asked = prompt
        for word, own in WORDS.items():
            asked = asked.replace(own, word)
        if "sharedOntology 是团队已发布" in prompt:
            self.prompts.append(prompt)
            raw = json.dumps(self.extra, ensure_ascii=False)
        else:
            raw, _ = super().__call__(asked, timeout=timeout)
            self.prompts[-1] = prompt
            for word, own in WORDS.items():
                raw = raw.replace(word, own)
            if "仅将本次 DORA" in prompt.split("\n材料\n")[0]:
                # The due date already belongs to the shared record.
                raw = json.dumps({**json.loads(raw), "addFields": []}, ensure_ascii=False)
        return raw, {"driver": "fixture", "model": "synthetic", "input_sha256": registry.digest(prompt.encode()),
                     "output_sha256": registry.digest(raw.encode())}


class Pair(base.Sandbox):
    """`self.first` has learned from scratch. `second()` starts another Agent beside it."""

    def setUp(self):
        super().setUp()
        self.runner = Host()
        self.enterContext(patch.object(dsh, "run", self.runner))
        self.first = dict(self.meta)
        self.keeper = self.expert
        self.other = sdk.Actor("另一位开发者", "developer", (TEAM,))

    def get(self, op, actor=None, **body):
        return service.get(self.store, {"op": op, **body}, actor or self.expert, False)

    def publish_ontology(self, *, actor=None, **body):
        """Preview, then publish exactly what was previewed."""
        actor = actor or self.keeper
        preview = self.post({"op": "ontologyPreview", "team": TEAM, **body}, actor)
        done = self.post({"op": "ontologyPublish", "token": preview["token"], "checked": True}, actor)
        return preview, done

    def extract(self, objects=("loan", "memo"), name="租借记录", **body):
        s = self.draft(self.first)
        return self.publish_ontology(name=name, agent={"id": s["id"], "rev": s["rev"], "objects": list(objects)}, **body)[1]

    def newer(self, book, **body):
        current = self.get("ontologyOpen", team=TEAM, book=book)
        return self.publish_ontology(book=book, base=current["digest"], **body)[1]

    def asking(self, meta, why, *items):
        """A suggestion names the version, and each chosen definition, that its author has in front of them."""
        ask = {"op": "suggestOntology", "id": meta["id"], "why": why, "base": self.draft(meta)["ontologyRef"]["digest"]}
        rows = {r["id"]: r["digest"] for r in self.get("ontologyExtensions", id=meta["id"])["extensions"]} if items else {}
        return {**ask, **({"items": [{"id": k, "digest": rows[k]} for k in items]} if items else {})}

    def rewrite(self, meta, key, **words):
        """A colleague edits one of the Agent's own objects, and the change is reviewed into the draft."""
        with self.acting(meta):
            card = self.load()["items"]["object-" + key]
            self.edit("change", key=card["id"], why="口径调整", **{
                **{n: card[n] for n in ("title", "body", "identity", "properties")}, **words})
            s = self.load()
            change = next(k for k, c in s["changes"].items() if c["status"] == "pending")
            self.audit("review", key=change, outcome="merge", why="已核对")

    def draft(self, meta):
        with self.store.connection() as db:
            return repository.load(db, meta["id"], self.expert, False)

    @contextmanager
    def acting(self, meta):
        """Point the shared helpers of the sandbox at one of the two Agents."""
        before, self.meta = self.meta, meta
        self.meta["rev"] = self.draft(meta)["rev"]
        self.runner.second = meta is not self.first
        try:
            with patch.object(history, "ITEM", "business.remind" if self.runner.second else "business.chase"):
                yield
        finally:
            self.meta, self.runner.second = before, False

    def second(self, ref=None, *, name=SECOND):
        meta = self.post({"op": "create", "mode": "grow", "name": name, "team": TEAM})
        with self.acting(meta):
            self.edit("contract", deliver=name)
            if ref:
                self.edit("bindOntology", book=ref["book"], version=ref["version"])
            self.learn()
        return meta

    def learn(self):
        for name, use, raw in [("借出.csv", "pastIn", history.fixture.TABLE), ("清单.txt", "pastOut", history.fixture.HISTORY)]:
            self.edit("upload", name=name, use=use, case="S1", scope="通用", edition="1", authorized=True,
                      data=base64.b64encode(raw.encode()).decode())
        for _ in range(7):
            self.edit("grow", authorized=True)
        self.edit("replyGrowth", key=history.ITEM.partition(".")[2], fields={x: "合成演练" for x in "DORA"})
        self.edit("grow", authorized=True)

    def move(self, ref, version, **body):
        """Take the reviewed step to another ontology version on the current draft."""
        plan = self.get("ontologyPlan", id=self.meta["id"], book=ref["book"], version=version)
        self.edit("bindOntology", book=ref["book"], version=version, plan=plan["plan"].get("digest"), checked=True,
                  why="核对变化后换版", **body)
        return plan

    def release(self, meta):
        with self.acting(meta):
            base.trial_and_validate(self)
            base.publish(self)
            return self.get("edition", id=meta["id"], version=self.draft(meta)["version"])
