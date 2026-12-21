"""Local regression using two fictitious inventory cases and a loopback stub. No external API."""

import argparse
import json
import os
import secrets
import shutil
import subprocess
import sys
from copy import deepcopy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread


def dump(v):
    return json.dumps(v, ensure_ascii=False)


def read(f):
    return json.loads(f.read_text(encoding="utf-8"))


def need(cond, msg):
    if not cond:
        raise ValueError(msg)


def main():
    ap = argparse.ArgumentParser(description="使用回环替身验证批量学习协议。不会调用真实模型。")
    ap.add_argument("--runtime", type=Path, help="解压后的 ko-runtime 目录。默认从仓库运行")
    opt = ap.parse_args()
    source = opt.runtime.resolve() / "source" if opt.runtime else Path(__file__).resolve().parents[1]
    need((source / "kowiki").is_dir(), "请指定 --runtime 或从仓库运行")
    cfg = {
        "ontology": {
            "module": "business",
            "objects": {
                "范围判定": {
                    "description": "哪些记录属于本次盘点",
                    "role": "decision",
                    "properties": {"范围": {"type": "string"}},
                }
            },
            "links": [],
            "functions": [],
            "actions": [],
        },
        "questions": {
            "count": {
                "object": "范围判定",
                "question": "本次盘点计入多少件？",
                "acceptance": "明确口径和数量，排除项应有依据",
            }
        },
        "mappings": {},
        "guidance": "确认去重和纳入范围后再统计。",
    }
    cases = {"case-a": "31", "case-b": "79"}
    audit = []
    secret = secrets.token_hex(16)

    class Stub(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            need(
                self.path == "/v1/chat/completions"
                and self.headers.get("Authorization") == "Bearer " + secret,
                "错误的网关或令牌",
            )
            req = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            text = dump(req)
            need(
                all(
                    a not in text
                    for a in ["HOLDOUT-CANARY", "电源线", "利旧", "典型场景", "抱杆图", secret]
                ),
                "意外上下文或密钥",
            )
            msg = req["messages"]
            if "issues.key" in msg[0]["content"]:
                need("RAW-" not in text and "本次盘点共" not in text, "历史原答泄露到归纳输入")
                audit.append("merge")
                ret = {
                    **cfg,
                    "groups": {
                        "count": {
                            "members": ["case-a/count", "case-b/count"],
                            "boundary": "同口径盘点",
                            "differences": "未覆盖多批次重叠",
                            "ask": "已出库待移交的明细是否计入？",
                        }
                    },
                    "local": {},
                }
            else:
                match = [k for k in cases if k in text]
                need(len(match) == 1, "学习项目不独立")
                k = match[0]
                v = cases[k]
                audit.append(k)
                if len(msg) == 2:
                    ret = {
                        "mode": "read",
                        "requests": [
                            {"op": "read", "ref": "list@1", "sheet": "data", "start": 2},
                            {"op": "at", "ref": "report@1", "location": "line:1"},
                            {"op": "at", "ref": "invalid@1", "location": "line:1"},
                        ],
                    }
                else:
                    need(
                        "RAW-" + k in text and "仅可读取当前项目" in text,
                        "未取到单元格或越界读取未被拒绝",
                    )
                    if len(msg) > 4:
                        need("validation_error" in msg[-1]["content"], "假引文未触发错误")
                    ret = {
                        "mode": "draft",
                        "draft": {
                            **cfg,
                            "findings": [
                                {
                                    "question": "count",
                                    "answer": "本次盘点共" + v + "件",
                                    "basis": "observed",
                                    "limits": "暂不推断其他批次",
                                    "evidence": [
                                        {
                                            "ref": "report@1",
                                            "location": "line:1",
                                            "quote": "本次盘点共" + v + "件"
                                            if len(msg) > 4
                                            else "虚构的引文",
                                        },
                                        {
                                            "ref": "list@1",
                                            "location": "data!B2",
                                            "value": v,
                                            "header": "件数",
                                        },
                                    ],
                                }
                            ],
                        },
                    }
            body = dump(
                {"choices": [{"message": {"content": dump(ret)}, "finish_reason": "stop"}]}
            ).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    with TemporaryDirectory() as tmp, ThreadingHTTPServer(("127.0.0.1", 0), Stub) as server:
        root = Path(tmp)
        origin = f"http://127.0.0.1:{server.server_port}"
        env = {k: v for k, v in os.environ.items() if not k.startswith(("KOWIKI_", "PYTHON"))}
        env.update(
            KOWIKI_MODEL="stub",
            KOWIKI_MODEL_URL=origin + "/v1/chat/completions",
            KOWIKI_MODEL_KEY=secret,
            PYTHONUTF8="1",
        )

        def run(*args, fail=False, native=False):
            cmd = [sys.executable, "-B", "-m", "kowiki"]
            if not native:
                cmd.append("batch")
            cmd.extend(args)
            p = subprocess.run(
                cmd, env=env, capture_output=True, timeout=90, cwd=source, encoding="utf-8"
            )
            need(
                (p.returncode != 0) == fail,
                f"意外状态 {args[0]} {p.returncode} {p.stdout[-500:]} {p.stderr[-700:]}",
            )
            return p.stdout

        Thread(target=server.serve_forever, daemon=True).start()
        try:
            train = root / "train"
            batch = root / "batch"
            dest = root / "joint"
            idx = root / "index"
            plan = root / "proposal.json"
            for k, v in cases.items():
                for label, name, doc in [
                    ("input", "list@1.csv", "编号,件数\nRAW-" + k + "," + v + "\n"),
                    ("history", "report@1.txt", "本次盘点共" + v + "件\n"),
                ]:
                    f = train / k / label / name
                    f.parent.mkdir(parents=True)
                    f.write_text(doc, encoding="utf-8")
            (root / "private").mkdir()
            (root / "private" / "holdout.txt").write_text("HOLDOUT-CANARY", encoding="utf-8")
            area = root / "validation" / "case-c" / "input"
            area.mkdir(parents=True)
            validation = area / "list@1.csv"
            split = ["check-split", "--train", train, "--holdout", root / "validation"]
            validation.write_bytes((train / "case-a" / "input" / "list@1.csv").read_bytes())
            repeated = json.loads(run(*split, fail=True))
            need(repeated["duplicate_content_groups"] == 1, "跨区重名文件改项目编号后漏报")
            validation.write_text("编号,件数\nHOLDOUT-CANARY,45\n", encoding="utf-8")
            need(json.loads(run(*split))["ok"], "独立项目检查不通过")
            prep = ["prepare", "--train", train, "--goal", "编制库存核验说明", "--out", batch]
            (train / "holdout").mkdir()
            run(*prep, fail=True)
            (train / "holdout").rmdir()
            shutil.copytree(train / "case-a", train / "case-c")
            run(*prep, fail=True)
            shutil.rmtree(train / "case-c")
            need(json.loads(run(*prep))["knowledge_preloaded"] is False, "新项目非空")
            run("freeze", batch, fail=True)
            run("learn", batch, "--origin", "https://wrong.invalid", fail=True)
            need(not audit, "不匹配的源调用了服务")
            run("learn", batch, "--origin", origin, "--only", "case-a")
            run("freeze", batch, fail=True)
            run("learn", batch, "--origin", origin)
            replay = json.loads(run("learn", batch, "--origin", origin))
            need(all(c["resumed"] and not c["calls"] for c in replay["cases"]), "重复调用了模型")
            env["KOWIKI_MODEL"] = "another-model"
            run("learn", batch, "--origin", origin, fail=True)
            env["KOWIKI_MODEL"] = "stub"
            run("freeze", batch)
            run("freeze", batch)
            run("index", batch, "--out", idx)
            run("propose", batch, "--origin", origin, "--out", plan)
            need(audit == ["case-a"] * 3 + ["case-b"] * 3 + ["merge"], "断点续传异常")
            original = read(plan)
            for problem in ("missing", "repeat", "changed"):
                wrong = deepcopy(original)
                members = wrong["plan"]["groups"]["count"]["members"]
                if problem == "missing":
                    members.pop()
                if problem == "repeat":
                    members.append(members[0])
                if problem == "changed":
                    wrong["index_sha256"] = "0" * 64
                invalid = root / "reject.json"
                invalid.write_text(dump(wrong), encoding="utf-8")
                run("combine", batch, "--out", dest, "--plan", invalid, fail=True)
                need(not dest.exists(), "异常合并残留")
            run("combine", batch, "--out", dest, "--plan", plan)
            evidence = read(dest / "evidence-index.json")
            need(
                evidence["review"][0]["history_case_count"] == 2
                and len(evidence["refs"]) == 4
                and evidence["candidate"]["release_blockers"],
                "证据来源或审核状态丢失",
            )
            exposed = run("learn", "context", "--dir", dest, "--candidate", "joint-v1", native=True)
            need(
                "本次盘点共" not in exposed and "RAW-" not in exposed and "范围判定" in exposed,
                "应用上下文越界",
            )
            run(
                "studio",
                "import",
                "--dir",
                root / "studio",
                "--id",
                "trial",
                "--name",
                "试跑",
                "--from-project",
                dest,
                "--candidate",
                "joint-v1",
                native=True,
            )
            # Three isolated domains. Only a human-controlled evaluation process opens expected.json.
            # All data, approvals and registry below are test doubles in a disposable private directory.
            sys.path.insert(0, str(source))
            from zipfile import ZipFile

            from kowiki import decisions, registry
            from kowiki.runtime import Host

            finalstudy = registry.read_yaml((dest / "joint-review.yaml").read_text(encoding="utf-8"))
            need(
                finalstudy["review_required"]
                and not any(x["basis"] != "observed" for x in finalstudy["findings"]),
                "无法确认测试前提",
            )
            # Rebuild the candidate after an explicit fixture review. Never copy this review into a real system.
            finalstudy["guidance"] = "仅在单批、无重复的合成盘点中复算已核实数量。"
            finalstudy.pop("review_required")
            trial = dest / "reviewed.yaml"
            trial.write_text(registry.dump(finalstudy), encoding="utf-8")

            def native(*a, fail=False):
                return run(*a, native=True, fail=fail)

            native("learn", "freeze", "--dir", dest, "--source", trial, "--name", "reviewed")
            native("source", "add", validation, "--dir", dest, "--role", "input", "--ref", "trial@1")
            current = {
                "project": "pooled",
                "inputs": {"scan": "trial@1"},
                "items": {
                    "result": {
                        "question": "count",
                        "scope": "batch:one",
                        "proposal": {"范围": "45"},
                        "rationale": "测试范围为单批，唯一记录。",
                        "evidence": [
                            {"ref": "scan", "location": "data!B2", "value": "45", "header": "件数"}
                        ],
                    }
                },
                "sections": {"盘点确认": ["result"]},
            }
            case = root / "case.json"
            case.write_text(dump(current), encoding="utf-8")
            expected = root / "private" / "expected.json"
            expected.write_text(
                dump(
                    {
                        "items": {
                            "result": {
                                "question": "count",
                                "scope": "batch:one",
                                "value": {"范围": "45"},
                                "kind": "proposal",
                            }
                        }
                    }
                ),
                encoding="utf-8",
            )
            release = root / "private-registry"
            choose = ["--dir", dest, "--candidate", "reviewed"]
            pub = [
                "--registry",
                release,
                "--evaluation",
                "replay",
                "--version",
                "1.0.0",
                "--approved-by",
                "fixture-only",
            ]
            native("learn", "publish", *choose, *pub, fail=True)
            native("learn", "publish", "--dir", dest, "--candidate", "joint-v1", *pub, fail=True)
            native("apply", *choose, "--case", case, "--out", root / "review.md")
            native(
                "evaluate",
                *choose,
                "--case",
                case,
                "--expected",
                expected,
                "--model",
                "offline-test",
                "--save",
                "replay",
            )
            native("learn", "publish", *choose, *pub)
            saved = (release / "modules" / "business" / "1.0.0.yaml").read_text(encoding="utf-8")
            need(
                "RAW-" not in saved and "HOLDOUT-CANARY" not in saved and "本次盘点共" not in saved,
                "历史或评测数据进入发布模块",
            )
            actual = root / "fresh"
            native("init", actual, "--project", "fresh", "--goal", "盘点核对")
            fresh = root / "new.csv"
            fresh.write_text("编号,件数\nFRESH,87\n", encoding="utf-8")
            native("source", "add", fresh, "--dir", actual, "--ref", "current@1", "--role", "input")
            pin = ["--registry", release, "--lock", "chosen"]
            native("ontology", "lock", "business@1.0.0", "--dir", actual, *pin)
            current["project"] = "fresh"
            current["inputs"] = {"scan": "current@1"}
            row = current["items"]["result"]
            row["proposal"] = {"范围": "87"}
            row["evidence"][0]["value"] = "87"
            case = root / "actual.json"
            case.write_text(dump(current), encoding="utf-8")
            check = ["apply", "--dir", actual, *pin, "--case", case, "--strict"]
            native(*check, fail=True)
            approval = {
                "id": "fixture-1",
                "status": "confirmed",
                "decision": "business.范围判定",
                "lock": "chosen",
                "scope": {"kind": "batch", "id": "one"},
                "reviewed_by": "fixture-only",
                "rationale": "单批次只含一条经核对的数据。",
                "evidence": [
                    {
                        "source": "current",
                        "version": "1",
                        "location": "data!B2",
                        "header": "件数",
                        "value": "87",
                    }
                ],
                "result": {"范围": "87"},
            }
            authority = Host(
                authorize=lambda who, op, pid, r: (
                    who == "fixture-only" and op == "confirmed" and pid == "fresh"
                ),
                verify=lambda pid, r: pid == "fresh" and r == approval,
            )
            decisions.append(actual, release, "fresh", approval, host=authority, actor="fixture-only")
            current["items"]["result"] = {
                "question": "count",
                "scope": "batch:one",
                "record": "fixture-1",
            }
            case.write_text(dump(current), encoding="utf-8")
            native(*check)
            native(
                "studio",
                "import",
                "--dir",
                root / "studio",
                "--id",
                "locked",
                "--name",
                "冻结演练",
                "--from-project",
                actual,
                *pin,
                "--case",
                case,
            )
            native(
                "studio", "export", "--dir", root / "studio", "--id", "locked", "--out", root / "out.zip"
            )
            with ZipFile(root / "out.zip") as archive:
                need(
                    len(archive.read("delivery.pptx")) > 1000
                    and "87" in archive.read("lineage.json").decode()
                    and "HOLDOUT-CANARY" not in archive.read("lineage.json").decode(),
                    "发布后范围未隔离",
                )
            print(
                "通过　本地隔离区查重 / 受阻候选 / 测试回放 / 临时注册表 / 新项目锁 / 未批建议阻断 / 模拟审批 / 严格交付 / PPT 与血缘。没有正式发布。"
            )
            blob = next((batch / "studies" / "case-b" / "sources" / "blobs").iterdir())
            blob.write_bytes(b"changed")
            run("index", batch, "--out", root / "bad", fail=True)
            print(
                "通过　2 个独立空项目 / 4 个源文件 / 越界读取与错引纠正 / 断点续传 / 漏项、重复、错版拦截 / 跨项目带证据候选 / 发布阻断 / 上下文隔离 / Studio 导入 / 篡改拒绝。使用本地协议替身，不评估模型效果。"
            )
        finally:
            server.shutdown()


if __name__ == "__main__":
    main()
