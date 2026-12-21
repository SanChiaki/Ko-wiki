"""Only synthetic inputs, purposely independent of training. Standard product APIs create every source."""

import json
import re
from copy import deepcopy
from io import BytesIO
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from openpyxl import load_workbook

from kowiki.ontology import require
from kowiki.studio import (
    assessment,
    bindings,
    deck,
    files,
    model,
    projects,
    rubric,
    service,
    station,
)
from kowiki.studio.store import Actor

from .adapter import FixtureBridge, digest, save, verify_receipt

ROWS = [
    {"site": "T01", "name": "合成甲站", "ground": "通过"},
    {"site": "T02", "name": "合成乙站", "ground": "通过"},
    {
        "site": "T03",
        "name": "合成丙站",
        "ground": "通过",
        "verified": 5,
        "spare": 6,
        "length": 42,
        "tower": "角钢塔",
    },
    {"site": "T04", "name": "合成丁站", "permission": "待核", "ground": "待核"},
]
EXTRA = [
    ("sector", "扇区"),
    ("pole", "抱杆编号"),
    ("ant", "天线编号"),
    ("ra", "射频单元甲"),
    ("rb", "射频单元乙"),
    ("pa", "甲输出"),
    ("ta", "天线入口甲"),
    ("pb", "乙输出"),
    ("tb", "天线入口乙"),
    ("l1", "X 到 Y（m）"),
    ("l2", "Y 到 Z（m）"),
    ("l3", "Z 到 W（m）"),
]
EXTRA_SHEET = "扇区明细"


def fixture_workbook(raw):
    """Remove volatile Office metadata only from synthetic fixtures, before collecting evidence."""
    stable = BytesIO()
    with ZipFile(BytesIO(raw)) as src, ZipFile(stable, "w") as out:
        for name in sorted(src.namelist()):
            data = src.read(name)
            if name == "docProps/core.xml":
                data = re.sub(rb">\d{4}-\d\d-\d\dT[0-9:.]+Z<", b">2000-01-01T00:00:00Z<", data)
            entry = ZipInfo(name, (2000, 1, 1, 0, 0, 0))
            entry.create_system = 3
            out.writestr(entry, data, compress_type=ZIP_DEFLATED)
    return stable.getvalue()


def create_files(root):
    folder = root / "inputs"
    folder.mkdir()
    blobs = {}
    for source, title, specs in station.SHEETS:
        cols = specs if source == "plan" else [station.SHEETS[0][2][0], *specs]
        wb = load_workbook(
            BytesIO(
                station.sheet_bytes(
                    title, cols + [("revision", "设计版次", "", station.SITE, "V1")], blank=True
                )
            )
        )
        for cfg in ROWS:
            wb.active.append([cfg.get(k, default) for k, _, _, _, default in cols] + ["V1"])
        if source == "design":
            ws = wb.create_sheet(EXTRA_SHEET)
            ws.append(["站点代号", "设计版次"] + [n for _, n in EXTRA])
            for row in ROWS:
                site = row["site"]
                ws.append(
                    [
                        site,
                        "V1",
                        "S1",
                        "P2" if site == "T03" else "P1",
                        "A1",
                        "R1",
                        "R2",
                        "R1/1",
                        "A1/1",
                        "R2/1",
                        "A1/2",
                        12.5,
                        20 if site == "T03" else 16,
                        None if site == "T04" else 3.5,
                    ]
                )
            ws.freeze_panes = "C2"
            for c in ws[1]:
                ws.column_dimensions[c.column_letter].width = 20
        buf = BytesIO()
        wb.save(buf)
        wb.close()
        fname = source + "@1.xlsx"
        content = fixture_workbook(buf.getvalue())
        (folder / fname).write_bytes(content)
        blobs[source] = (fname, content)
    return blobs


def register(store, s, blobs):
    for alias, (name, body) in blobs.items():
        files.register(store, s, name, body, "input", alias + "@1")


def preflight(store, s):
    """Do not trust row order. Reject duplicate site keys or conflicting revisions across the four sheets."""
    keys = None
    versions = {}
    loc = {}
    for name, title in [(r[0], r[1]) for r in station.SHEETS] + [("design", EXTRA_SHEET)]:
        table = files.read(store, s, name + "@1")["tables"][title]
        heads = table[0]
        require(len(heads) == len(set(heads)), "表头不唯一")
        a, b = heads.index("站点代号"), heads.index("设计版次")
        seen = set()
        for i, row in enumerate(table[1:], 2):
            site, rev = row[a], row[b]
            require(
                site and rev and site not in seen and versions.setdefault(site, rev) == rev,
                "主键或版次异常",
            )
            seen.add(site)
            loc.setdefault(site, []).extend(
                [
                    files.evidence(store, s, name + "@1", title + "!" + files.column(j + 1) + str(i))
                    for j in (a, b)
                ]
            )
        require(keys is None or keys == seen, "跨表站点范围不一致")
        keys = seen
    return versions, loc


def standard(store, blobs, site):
    s = projects.new(store, "scope-" + site.lower(), "标准模板演练 · " + site, kind="station", demo=False)
    register(store, s, blobs)
    profile = bindings.template(s)
    profile["scope"] = site
    bindings.apply(store, s, profile, "fixture")
    require(
        s["fields"]["site"]["value"] == site
        and all(v.get("source", {}).get("type") == "source" for v in s["fields"].values()),
        "绑定未完成",
    )
    return s


def interview(store, s, root):
    # This simulation is intentionally prevented from promotion by the product itself.
    for name, role, raw in [
        ("合成要素表.xlsx", "rubric", rubric.workbook(rubric.example_rows())),
        ("合成回放.json", "probes", json.dumps(rubric.example_probes(), ensure_ascii=False).encode()),
    ]:
        assessment.install(store, s, files.register(store, s, name, raw, role))
    store.create(s)
    pid = s["id"]
    actor = Actor("fixture-expert", "expert", (pid,))

    def change(**kw):
        service.modify(store, pid, {"kind": "interview", "rev": store.get(pid)["rev"], **kw}, actor)
        return store.get(pid)["conversations"][0]

    row = change(
        op="start", object=station.CABLE, ref="plan@1", location="客户规划!E2", simulation_only=True
    )
    answers = {
        "D": "本次估算能计入多少现有线缆？",
        "O": "先核对同一站点、设计版次下的许可、需求和核实量。",
        "R": "不清楚项目是否许可时，保留待核，避免把暂未确认解释成零。",
        "A": "把估算和待核原因写在对应站点，复核后再合计。",
    }
    for step, a in answers.items():
        change(op="answer", step=step, id=row["id"], answer=a)
    row = change(op="submit", id=row["id"], confirmed=answers, accept="合成流程测试，没有专家签字。")
    require(row["status"] == "rehearsed" and row["simulation_only"], "演练未隔离")
    s = store.get(pid)
    check = assessment.score(store, s)
    check["target"] = "合成演练 · 标准站点"
    store.save_report(s["id"], s["rev"], Actor("合成测试", "reviewer", (s["id"],)), check)
    require(
        check["delivery"]["state"] != "pass" and not check["sources"].get("gold"),
        "没有独立对照，禁止视为已交付",
    )
    (root / "standard.zip").write_bytes(deck.package(s))
    save(root / "simulation.json", row)
    save(root / "standard-score.json", check)
    return {
        "id": pid,
        "rev": s["rev"],
        "fields": len(s["fields"]),
        "pages": len(s["pages"]),
        "dora": row["status"],
        "delivery": check["delivery"]["state"],
        "ontology": check["ontology"].get("state"),
    }


def fact(
    label,
    value,
    site,
    *,
    obj="engineering.Sector",
    parents=(),
    evidence=(),
    logic,
    kind="input",
    unit="",
    **opts,
):
    return dict(
        label=label,
        value=value,
        scope=site,
        object=obj,
        parents=list(parents),
        evidence=list(evidence),
        logic=logic,
        kind=kind,
        unit=unit,
        verified=value is not None,
        pending=value is None,
        **opts,
    )


def scoped(store, s, station_state, idx, site, revision, proof, cat, root):
    prefix = "t" + str(idx) + "-"
    rec = s["records"]
    f = model.facts(station_state)
    for key, item in f.items():
        row = deepcopy(item)
        row.pop("methods", None)
        row["parents"] = [prefix + x for x in row["parents"]]
        rec[prefix + key] = row
    rec[prefix + "revision"] = fact(
        "主键与设计版次",
        revision,
        site,
        evidence=proof,
        logic="按站点代号跨四张工作表比对版本，每张表恰有一条。",
    )
    sh = files.read(store, s, "design@1")["tables"][EXTRA_SHEET]
    (i,) = [n for n, r in enumerate(sh[1:], 2) if r[0] == site and r[1] == revision]
    extra = {}
    for c, (name, desc) in enumerate(EXTRA, 3):
        ev = files.evidence(store, s, "design@1", EXTRA_SHEET + "!" + files.column(c) + str(i))
        require(ev["header"] == desc, "工程文件字段不符")
        extra[name] = ev["value"]
        rec[prefix + name] = fact(
            desc,
            ev["value"],
            site,
            evidence=[ev],
            logic="核对授权站点、扇区与版次后，读取设计明细。",
            unit="m" if name in ("l1", "l2", "l3") else "",
        )
    scope = {
        "project": s["id"],
        "site": site,
        "revision": revision,
        "sector": extra["sector"],
        "snapshot": digest({k: v["sha"] for k, v in s["docs"].items() if v["role"] == "input"}),
    }
    raw = {
        "path": [
            {"from": a, "to": b, "length": extra[key], "unit": "m"}
            for (a, b), key in zip(["XY", "YZ", "ZW"], ["l1", "l2", "l3"], strict=True)
        ],
        "mounts": {"pole": extra["pole"], "antenna": extra["ant"], "radios": [extra["ra"], extra["rb"]]},
        "ports": [{"from": extra["pa"], "to": extra["ta"]}, {"from": extra["pb"], "to": extra["tb"]}],
    }
    result, receipt = FixtureBridge(scope, raw).preview(cat)
    sha = digest(receipt)
    if not receipt["blocked"]:
        verify_receipt(receipt, scope, raw)
    save(root / "receipts" / (sha + ".json"), receipt)
    for op, name, label, source in [
        ("path-length", "distance", "已给定路径全长", "l1 l2 l3"),
        ("mount-view", "mount", "抱杆布置预览", "pole ant ra rb"),
        ("port-view", "ports", "天线端口预览", "pa pb ta tb ra rb ant"),
    ]:
        val = result.get(op)
        entry = receipt["calls"].get(op, {})
        logic = receipt["blocked"].get(op) or (
            "沿 X 到 W 的给定路径依次相加。"
            if op == "path-length"
            else "按核实清单布局，并逐项比对图中端点与挂载关系。"
        )
        logic += " 工具 " + entry.get("tool", "未产生有效结果") + "。回执 " + sha[:12] + "。"
        rec[prefix + name] = fact(
            label,
            val if name == "distance" or val is None else "已核对图元",
            site,
            parents=[prefix + k for k in ("site revision sector " + source).split()],
            obj="engineering.Preview",
            logic=logic,
            kind="calc",
            unit="m" if name == "distance" else "",
            function="engineering." + op,
            receipt_sha256=sha,
            input_digest=entry.get("request"),
            result_digest=entry.get("result_sha256"),
            implementation=entry.get("tool"),
        )
    basis = {k: v["value"] for k, v in f.items() if v["kind"] == "input" and k not in ("name", "site")}
    pending = [
        x
        for x in ["reuse", "new", "cabinet", "alarm", "groundCheck", "distance", "mount", "ports"]
        if rec[prefix + x]["pending"]
    ]
    signature = digest([basis, extra, revision, site if pending else ""])
    return dict(
        prefix=prefix,
        site=site,
        rev=revision,
        receipt=sha,
        signature=signature,
        preview=result,
        pending=pending,
        group_keys=[prefix + k for k in [*basis, *extra, "revision", "site"]],
    )
