"""Test the Host boundary, including a synthetic approval fixture in a disposable registry."""

import argparse
import sys
import tempfile
from copy import deepcopy
from pathlib import Path


def main():
    p = argparse.ArgumentParser(description="用临时目录验证工程工具与受控动作，不连接真实审批或工具。")
    p.add_argument("--runtime", type=Path, help="解压后的 ko-runtime 目录。默认从仓库运行")
    args = p.parse_args()
    lab = Path(__file__).resolve().parent
    base = args.runtime.expanduser().resolve() if args.runtime else lab.parents[1]
    source = base / "source" if args.runtime else base
    if not (source / "kowiki").is_dir():
        raise SystemExit("请指定 --runtime 或从仓库运行")
    sys.path[:0] = [str(source), str(lab)]
    from lab.adapter import (
        FixtureBridge,
        check_result,
        digest,
        ref,
        sandbox_catalog,
        save,
        verify_receipt,
    )

    from kowiki.decisions import append
    from kowiki.ontology import require
    from kowiki.runtime import Host

    failed = []

    def denied(name, op):
        try:
            op()
        except ValueError:
            failed.append(name)
            return
        raise ValueError("没有阻断　" + name)

    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        cat = sandbox_catalog(root)
        inputs = {
            "path": [
                {"from": "x", "to": "y", "length": 12.6, "unit": "m"},
                {"from": "y", "to": "z", "length": 20.2, "unit": "m"},
            ],
            "mounts": {"pole": "P1", "antenna": "A1", "radios": ["R1"]},
            "ports": [{"from": "R1/1", "to": "A1/1"}],
        }
        scope = {
            "project": "mock",
            "site": "t1",
            "sector": "S1",
            "revision": "v1",
            "snapshot": digest(inputs),
        }
        bridge = FixtureBridge(scope, inputs)
        # This target was issued by the trusted application. A request is only data.
        handle = "item-01"
        user = "fixture-analyst"
        events = []
        seen = []

        def load(who, binding, target):
            seen.append(binding)
            return scope["snapshot"], {"scope": scope, "path": inputs["path"]}

        def record(who, event):
            events.append({"who": who, **event})
            return digest(events[-1])

        def permitted(who, binding, target):
            return who == user and binding == ref("path-length") and target == handle

        host = Host(authorize=lambda *_: False, verify=lambda *_: False, functions=bridge.functions())
        api = host.tools(
            cat,
            allowed=permitted,
            load=load,
            current=lambda who, binding, target, version: version == scope["snapshot"],
            record=record,
        )
        cards = api.describe(user, handle)
        require(
            not api.describe("other", handle) and len(cards) == 1 and "params" not in cards[0],
            "能力清单越权",
        )
        req = {"capability": cards[0]["capability"], "target": handle}
        denied("私传参数", lambda: api.request(user, {**req, "path": []}))
        denied("越权对象", lambda: api.request(user, {**req, "target": "other"}))
        denied("借预览发动作", lambda: api.request(user, {**req, "capability": ref("adopt")}))
        denied("未授权能力", lambda: api.request(user, {**req, "capability": ref("mount-view")}))
        require(not seen, "授权前读取了资料")
        response = api.request(user, req)
        require(
            response["status"] == "preview"
            and response["value"] == 32.8
            and len(bridge.calls) == 1
            and len(events) == 1,
            "未按请求单独调用",
        )
        # Simulate a new revision while the remote tool is still running.
        check = iter([True, False])
        api.current = lambda *args: next(check)
        denied("执行中换版", lambda: api.request(user, req))
        require(events[-1]["state"] == "blocked", "未记录失效结果")
        result, receipt = bridge.preview(cat)
        require(
            result.get("path-length") == 32.8 and verify_receipt(receipt, scope, inputs), "计算或绘图失败"
        )
        bad = deepcopy(inputs)
        bad["path"][1]["length"] = None
        rv, nota = FixtureBridge(scope, bad).preview(cat)
        require(
            "path-length" not in rv and "port-view" in rv and "path-length" in nota["blocked"],
            "缺数却参与计算或影响无关图",
        )
        denied("缺段", lambda: verify_receipt(nota, scope, inputs))
        bad["path"][1].update(length=20.2, unit="km")
        require("path-length" in FixtureBridge(scope, bad).preview(cat)[1]["blocked"], "单位不一致")
        bad = deepcopy(inputs)
        bad["mounts"]["antenna"] = "A2"
        require(
            set(FixtureBridge(scope, bad).preview(cat)[1]["blocked"]) == {"mount-view", "port-view"},
            "未识别跨图错误",
        )
        wrong = deepcopy(receipt)
        wrong["calls"]["port-view"]["result"]["edges"] = []
        denied("图元被改", lambda: verify_receipt(wrong, scope, inputs))
        denied(
            "少画连线",
            lambda: check_result(
                "port-view", {"ports": inputs["ports"]}, wrong["calls"]["port-view"]["result"]
            ),
        )
        denied(
            "跨站",
            lambda: bridge.calculate(
                "port-view", {"ports": inputs["ports"], "scope": {**scope, "site": "bad"}}
            ),
        )
        denied(
            "未绑定版本",
            lambda: Host(
                authorize=None,
                verify=None,
                functions={ref("port-view").replace("@1.", "@2."): lambda p: p},
            ).calculate(cat, "engineering.port-view", {"ports": inputs["ports"], "scope": scope}),
        )
        denied(
            "超时",
            lambda: FixtureBridge(scope, inputs, timeout=0).calculate(
                "path-length", {"path": inputs["path"], "scope": scope}
            ),
        )
        denied(
            "输入非约定字段",
            lambda: Host(authorize=None, verify=None, functions=bridge.functions()).calculate(
                cat, "engineering.path-length", {"path": inputs["path"], "scope": scope, "script": "x"}
            ),
        )
        # This is a test double for the signed approval in a real system. Only a private temp dir is writable.
        path = root / "sandbox-registry"
        key = digest(receipt)
        save(root / "artifacts" / (key + ".json"), receipt)
        slot = root / "draft" / "entry.json"
        latest = deepcopy(scope)
        actor = "fixture-reviewer"
        base = {
            "id": "candidate",
            "decision": "engineering.Adoption",
            "chose": "adopt",
            "lock": "lab",
            "scope": {"kind": "sector", "id": "t1/S1/v1"},
            "status": "draft",
            "methods": ["engineering.inspect@1.0.0"],
            "result": {"artifact": key},
            "rationale": "仅测试已核对的合成预览，不构成业务或工程审批。",
            "evidence": [{"source": "preview", "version": key, "location": "t1/S1/v1"}],
        }
        approved = {
            **base,
            "id": "ok",
            "supersedes": "candidate",
            "status": "confirmed",
            "reviewed_by": actor,
        }

        def verify(pid, row):
            return pid == "mock" and row == approved

        def current(row):
            import json

            stored = json.loads((root / "artifacts" / (key + ".json")).read_bytes())
            return digest(stored) == row["result"]["artifact"] and verify_receipt(stored, latest, inputs)

        def adopt(pid, row):
            require(verify(pid, row) and current(row), "拒绝失效材料")
            save(
                slot,
                {
                    "project": pid,
                    "scope": row["scope"],
                    "artifact": row["result"]["artifact"],
                    "simulation_only": True,
                },
            )
            return key

        h = Host(
            authorize=lambda who, op, pid, row: (
                who == actor and op in ("confirmed", "engineering.adopt") and pid == "mock"
            ),
            verify=verify,
            functions={ref("same-snapshot"): current},
            actions={ref("adopt"): adopt},
        )
        append(root, path, "mock", base)
        denied("草稿派发", lambda: h.dispatch(root, path, "mock", "candidate", actor))
        denied(
            "越权审批",
            lambda: append(
                root, path, "mock", {**approved, "reviewed_by": "other"}, actor="other", host=h
            ),
        )
        denied(
            "擅改结果",
            lambda: append(
                root, path, "mock", {**approved, "result": {"artifact": "changed"}}, actor=actor, host=h
            ),
        )
        append(root, path, "mock", approved, actor=actor, host=h)
        denied("越权采用", lambda: h.dispatch(root, path, "mock", "ok", "other"))
        require(not slot.exists(), "未授权写入")
        h.dispatch(root, path, "mock", "ok", actor)
        mtime = slot.stat().st_mtime_ns
        h.dispatch(root, path, "mock", "ok", actor)
        require(slot.stat().st_mtime_ns == mtime, "重复写入")
        latest["revision"] = "v2"
        denied("过期图纸", lambda: h.dispatch(root, path, "mock", "ok", actor))
        print(
            "通过　32.8 m / 抱杆和端口图 / 仅模拟采用一次 / 重复派发幂等。已阻断 "
            + "、".join(failed)
            + "。"
        )


if __name__ == "__main__":
    main()
