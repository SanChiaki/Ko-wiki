"""Portable data contract. No executable paths, workspace, author identity or trial material."""

from __future__ import annotations

import json
import re
from collections import OrderedDict
from copy import deepcopy
from graphlib import CycleError, TopologicalSorter
from pathlib import Path

from .. import source_catalog, sources
from ..ontology import require
from ..registry import digest, identifier, version
from . import briefing, row_plan
from .artifacts import design
from .artifacts.scene import short
from .decision_review import verify_review

FORMAT = "ko-agent/1"
RUN = "ko-agent-run/1"
_MAX_DEFINITION = 4_000_000
_GRAPH = (
    "objects",
    "relations",
    "decisions",
    "functions",
    "actions",
    "guidance",
    "requirements",
    "capabilities",
    "rowPlan",
)
_KEYS = {
    "format",
    "id",
    "version",
    "name",
    "status",
    "goal",
    "graph",
    "delivery",
    "guards",
    "ontology",
}
_SHA = re.compile("[a-f0-9]{64}")


def encode(data):
    return json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def check_prerequisites(decisions):
    """Only required upstream judgments constrain execution. Feedback can be bidirectional."""
    order = TopologicalSorter()
    for key, item in decisions.items():
        require(isinstance(item, dict), "请检查决策定义")
        parents = item.get("depends", [])
        require(isinstance(parents, list), f"{key} 的前置判断应为列表")
        for parent in parents:
            require(isinstance(parent, str) and parent in decisions, f"{key} 的前置判断不存在 · {parent}")
        order.add(key, *parents)
    try:
        order.prepare()
    except CycleError as exc:
        labels = [str(decisions[k].get("label") or k) for k in reversed(exc.args[1])]
        raise ValueError(
            "前置判断形成循环，无法依次给出结论。"
            + " → ".join(labels)
            + "。请核对先后顺序。仅供参考的条件可改为背景条件，联动复核写入规则说明。"
        ) from None


def seal(
    *,
    agent_id,
    edition,
    name,
    goal,
    graph,
    delivery,
    ontology,
    guards=(),
    released=False,
    wiki_lock=None,
):
    """Compile the approved projection only. Blocking digests never enter the model context."""
    payload = {
        "format": FORMAT,
        "id": identifier(agent_id),
        "version": version(edition),
        "name": short(name, 180),
        "goal": short(goal, 4000),
        "status": "released" if released else "trial",
        "graph": {key: deepcopy(graph[key]) for key in _GRAPH if key in graph},
        "ontology": sources.fingerprint(ontology),
        "delivery": deepcopy(delivery),
        **({"wiki": deepcopy(wiki_lock)} if wiki_lock is not None else {}),
        "guards": [
            {k: deepcopy(g[k]) for k in ("sha", "content", "equivalents", "purpose") if g.get(k)}
            for g in guards
        ],
    }
    result = {**payload, "digest": sources.fingerprint(payload)}
    verify(result, allow_trial=True)
    return result


def verify(bundle, *, pin=None, allow_trial=False):
    require(
        type(bundle) is dict
        and set(bundle) in (_KEYS | {"digest"}, _KEYS | {"digest", "wiki"})
        and bundle["format"] == FORMAT,
        "不是可加载的 Agent 定义",
    )
    body = {k: v for k, v in bundle.items() if k != "digest"}
    require(sources.fingerprint(body) == bundle["digest"], "Agent 版本摘要与内容不一致")
    require(pin is None or pin == bundle["digest"], "Agent 与宿主指定的版本摘要不一致")
    require(len(encode(bundle).encode()) <= _MAX_DEFINITION, "定义过大，请缩小授权范围")
    require(
        body["status"] == "released" or (allow_trial and body["status"] == "trial"),
        "草稿只能用于明确授权的试做",
    )
    identifier(body["id"])
    version(body["version"])
    short(body["name"], 180)
    short(body["goal"], 4000)
    require(
        isinstance(body["ontology"], str) and _SHA.fullmatch(body["ontology"]),
        "缺少本体版本锁",
    )
    graph = body["graph"]
    require(
        isinstance(graph, dict)
        and graph.keys() <= set(_GRAPH)
        and isinstance(graph.get("objects"), dict)
        and isinstance(graph.get("decisions"), dict)
        and isinstance(graph.get("relations"), list)
        and isinstance(graph.get("guidance", []), (list, str)),
        "本体投影无效",
    )
    if "rowPlan" in graph:
        require(body["status"] == "trial", "逐行试算仅限候选试做，不能随版本发布")
        row_plan.check(graph["rowPlan"])
    check_prerequisites(graph["decisions"])
    verify_review(graph)
    settings = body["delivery"]
    require(
        isinstance(settings, dict)
        and settings.keys() <= {"requirements", "units", "formats", "reference", "binding"},
        "交付定义只接受版本内的要求和样式",
    )
    briefing.formats(settings.get("formats", []))
    if "wiki" in body:
        from .wiki import check

        check(body["wiki"])
        require("binding" not in settings and "rowPlan" not in graph,
                "在线知识查询仅适用于普通自主出稿")
    if "binding" in settings:
        from . import bindings, choices

        require(not ({"units", "reference"} & settings.keys()) and "rowPlan" not in graph,
                "多件引用不能混用其他版式或逐行规则")
        bindings.schema(settings["binding"], settings.get("formats", []))
        choices.check_bundle(body)
    if "reference" in settings:
        ref = settings["reference"]
        require(
            set(ref) == {"source", "style"}
            and _SHA.fullmatch(ref["source"])
            and ref["style"] == briefing.style_only(ref["style"]),
            "模板只能保留安全样式",
        )
    require(isinstance(body["guards"], list), "请提供输入限制清单")
    for guard in body["guards"]:
        require(
            type(guard) is dict
            and guard.keys() <= {"sha", "content", "equivalents", "purpose"}
            and ("purpose" not in guard or guard["purpose"] in ("study", "sealed"))
            and type(guard.get("equivalents", [])) is list
            and all(
                isinstance(v, str) and _SHA.fullmatch(v)
                for v in [
                    *(v for k, v in guard.items() if k in ("sha", "content")),
                    *guard.get("equivalents", []),
                ]
            ),
            "输入限制只能包含摘要与学习或封存标记",
        )
    return bundle["digest"]


def preferences(bundle, *, instruction="", formats=(), style=None):
    opts = deepcopy(bundle["delivery"])
    if instruction:
        opts["request"] = short(instruction, 1600)
    if formats:
        opts["formats"] = briefing.formats([*opts.get("formats", []), *formats])
    blocked = list(bundle["guards"])
    if style is not None:
        from .separation import input_signature

        sources.inspect_package(style, ".pptx")
        sample = design.sample(style)
        blocked.append(
            {"sha": digest(style), **input_signature(sources._decode(style, ".pptx"))}
        )
        opts["reference"] = {
            "source": sample["sha"],
            "style": briefing.style_only(sample),
        }
    return opts, blocked


class Files:
    """An ordered input manifest, independent of the bounded decoded-document cache."""

    def __init__(self, attachments, blocked, *, literal_tables=False):
        self.docs, self.items = {}, {}
        self.literal_tables = literal_tables
        self._cache = OrderedDict()
        self.checked, self.errors = set(), {}
        self._guards = tuple(blocked)
        excluded = {g["sha"] for g in self._guards if g.get("sha")}
        for n, item in enumerate(source_catalog.attachments(attachments), 1):
            require(item.sha not in excluded, briefing.CONFLICT)
            ref = f"in{n}@1"
            self.items[ref] = item
            self.docs[ref] = {
                "name": item.name,
                "ref": ref,
                "role": "input",
                "sha": item.sha,
                "ext": Path(item.name).suffix.lower(),
            }
        require(self.items, "请选择至少一份本次输入资料")
        # Only a presentation preference for older hosts. Directories always start
        # with their catalogue. Additional documents are opened by reference.
        self.lazy = (len(self.items) > 4 or sum(d.size for d in self.items.values()) > 1024**2
                     or any("/" in d.name for d in self.items.values()))

    def refs(self):
        return list(self.docs)

    def metadata(self, ref):
        require(isinstance(ref, str) and ref in self.docs, "只允许读取本次项目输入")
        d = self.docs[ref]
        return {"ref": ref, "role": "input", "format": d["ext"], "sha256": d["sha"]}

    def raw(self, ref):
        self.metadata(ref)
        return self.items[ref].read()

    def get(self, ref, *, runtime):
        require(runtime, "只允许读取本次项目输入")
        meta = self.metadata(ref)
        self.items[ref].verify()
        if ref not in self._cache:
            data = sources.read_document(self.items[ref], meta["format"], literal_tables=self.literal_tables)
            if self.literal_tables and data.get("unreadable"):
                raise ValueError(data["unreadable"])
            if self._guards and ref not in self.checked:
                briefing.check_input(meta, data, self._guards)
                if self.literal_tables and data.get("readAs", meta["format"]) == ".xlsx":
                    # Existing learning guards include native dates with midnight timestamps
                    # and may include the workbook's original padding. Check that form too.
                    original = sources.read_document(self.items[ref], meta["format"])
                    briefing.check_input(meta, original, self._guards)
            self.checked.add(ref)
            if reason := data.get("unreadable"):
                self.errors[ref] = reason
            self._cache[ref] = data
            while len(self._cache) > 4:
                self._cache.popitem(last=False)
        self._cache.move_to_end(ref)
        return meta, self._cache[ref]
