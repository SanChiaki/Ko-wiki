"""Host-owned bindings for a *fixed* tool executable. The immutable receipt identifies each preview."""

import hashlib
import json
import math
import os
import re
import subprocess
import sys
from copy import deepcopy
from decimal import Decimal
from pathlib import Path

from kowiki.ontology import require
from kowiki.runtime import Host

BUILD = "example-1.0"
MODULE = "1.0.0"
TOOLS = {"path-length": "path", "mount-view": "mounts", "port-view": "ports"}
ROOT = Path(__file__).resolve().parent
WORKER = ROOT / "worker.py"


def encode(obj):
    return json.dumps(
        obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode("utf-8")


def digest(obj):
    return hashlib.sha256(encode(obj)).hexdigest()


def save(path, obj):
    data = encode(obj) + b"\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with path.open("xb") as f:
            f.write(data)
    except FileExistsError:
        require(path.read_bytes() == data, "已有不同内容，拒绝改写")


def fingerprint():
    return hashlib.sha256(WORKER.read_bytes()).hexdigest()


def ref(key):
    return "engineering." + key + "@" + MODULE


def identifier(s):
    return type(s) is str and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._/-]{0,23}", s)


def check_params(key, p):
    require(key in TOOLS and type(p) is dict and set(p) == {"scope", TOOLS[key]}, "未知工具或多余字段")
    scope = p["scope"]
    require(
        type(scope) is dict
        and set(scope) == {"project", "site", "sector", "revision", "snapshot"}
        and all(identifier(scope[k]) for k in ("project", "site", "sector", "revision"))
        and re.fullmatch("[0-9a-f]{64}", str(scope["snapshot"])),
        "站点、扇区、版本或输入摘要不完整",
    )
    q = p[TOOLS[key]]
    if key == "path-length":
        require(type(q) is list and 0 < len(q) <= 64, "缺少路径或超出示例容量")
        for i, seg in enumerate(q):
            require(
                isinstance(seg, dict)
                and set(seg) == {"from", "to", "length", "unit"}
                and seg["unit"] == "m",
                "长度单位须明确为 m",
            )
            require(
                all(identifier(seg[k]) for k in ("from", "to"))
                and seg["from"] != seg["to"]
                and (i == 0 or q[i - 1]["to"] == seg["from"]),
                "路径不连续",
            )
            val = seg["length"]
            require(
                type(val) in (int, float)
                and math.isfinite(val)
                and 0 <= val < 10**7
                and Decimal(str(val)).as_tuple().exponent >= -3,
                "长度缺失或不是示例支持的非负米数",
            )
    if key == "mount-view":
        require(
            type(q) is dict
            and set(q) == {"pole", "antenna", "radios"}
            and type(q["radios"]) is list
            and 1 <= len(q["radios"]) <= 2,
            "缺抱杆或挂载信息，示例只绘制单扇区的一到两台设备",
        )
        labels = [q["pole"], q["antenna"], *q["radios"]]
        require(
            all(identifier(v) and len(v) <= 6 for v in labels) and len(set(labels)) == len(labels),
            "设备标识缺失、过长或重复",
        )
    if key == "port-view":
        require(type(q) is list and 0 < len(q) <= 2, "端口映射缺失或超过示例容量")
        for item in q:
            require(
                type(item) is dict
                and set(item) == {"from", "to"}
                and all(identifier(v) and "/" in v and len(v) <= 11 for v in item.values()),
                "端口格式不符合示例",
            )
        require(len({v for item in q for v in item.values()}) == 2 * len(q), "存在重复占用的端口")


def check_cross(mounts, ports):
    require(
        {link["from"].split("/")[0] for link in ports} == set(mounts["radios"])
        and all(link["to"].split("/")[0] == mounts["antenna"] for link in ports),
        "抱杆图与接线图的设备不一致",
    )


def check_result(key, p, output):
    require(isinstance(output, dict), "结果须为 JSON 对象")
    if key == "path-length":
        require(
            set(output) == {"value", "unit", "definition"}
            and output["unit"] == "m"
            and output["definition"] == "given-route",
            "工具返回口径或单位不匹配",
        )
        value = output["value"]
        require(
            type(value) in (int, float)
            and math.isfinite(value)
            and Decimal(str(value)) == sum(Decimal(str(s["length"])) for s in p["path"]),
            "距离复算不一致",
        )
        return value
    require(
        set(output) == {"nodes", "edges"}
        and type(output["nodes"]) is list
        and type(output["edges"]) is list,
        "只允许结构化图元",
    )
    labels = {}
    edges = []
    if key == "mount-view":
        a = p["mounts"]
        labels = {"pole": ("pole", a["pole"]), "panel": ("panel", a["antenna"])}
        edges = [["pole", "panel"]]
        for i, v in enumerate(a["radios"], 1):
            name = "rru" + str(i)
            labels[name] = ("radio", v)
            edges.append(["pole", name])
    else:
        for i, link in enumerate(p["ports"], 1):
            a = "source" + str(i)
            b = "target" + str(i)
            labels[a] = ("from", link["from"])
            labels[b] = ("to", link["to"])
            edges.append([a, b])
    require(len(output["nodes"]) == len(labels) and output["edges"] == edges, "图中连接缺失、遗漏或多余")
    boxes = []
    for n in output["nodes"]:
        require(
            type(n) is dict
            and set(n) == {"id", "label", "kind", "x", "y", "w", "h"}
            and n["id"] in labels
            and labels.pop(n["id"]) == (n["kind"], n["label"]),
            "图元或端点与清单不符",
        )
        x, y, w, h = [n[c] for c in ("x", "y", "w", "h")]
        require(
            all(type(a) is int for a in [x, y, w, h])
            and x >= 0
            and y >= 0
            and w > 0
            and h > 0
            and x + w <= 350
            and y + h <= 230,
            "图元几何越界",
        )
        require(
            not any(x < b[2] and x + w > b[0] and y < b[3] and y + h > b[1] for b in boxes),
            "图元相互遮挡",
        )
        boxes.append((x, y, x + w, y + h))
    return output


class FixtureBridge:
    """One instance per authorized scope. Use an authenticated gateway in place of invoke in production."""

    def __init__(self, scope, expected, *, timeout=5):
        self.scope = deepcopy(scope)
        self.expected = deepcopy(expected)
        self.timeout = timeout
        self.executable = fingerprint()
        self.calls = {}

    def invoke(self, key, p, request):
        # This is a trusted, local, finite test executable. It is not a sandbox for third-party code.
        env = {
            k: os.environ[k]
            for k in ("SYSTEMROOT", "SystemRoot", "WINDIR", "TEMP", "TMP", "TMPDIR")
            if k in os.environ
        }
        data = encode({"operation": key, "params": p, "request": request})
        require(len(data) <= 32768 and fingerprint() == self.executable, "请求过大或工具版本已变")
        try:
            proc = subprocess.run(
                [sys.executable, "-I", "-B", str(WORKER)],
                input=data,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                env=env,
                timeout=self.timeout,
                check=True,
                cwd=ROOT,
            )
        except subprocess.TimeoutExpired as e:
            raise ValueError("工具超时，结果待核") from e
        except (OSError, subprocess.CalledProcessError) as e:
            raise ValueError("工具不可用，结果待核") from e
        require(len(proc.stdout) <= 65536, "响应超过示例限制")
        return json.loads(proc.stdout)

    def calculate(self, key, p):
        check_params(key, p)
        require(
            p["scope"] == self.scope and p[TOOLS[key]] == self.expected[TOOLS[key]],
            "工具请求越过当前授权快照",
        )
        token = digest([ref(key), self.executable, BUILD, p])
        reply = self.invoke(key, p, token)
        require(
            type(reply) is dict
            and set(reply) == {"request", "operation", "version", "result"}
            and (reply["request"], reply["operation"], reply["version"]) == (token, key, BUILD),
            "工具版本、操作或请求摘要不符",
        )
        val = check_result(key, p, reply["result"])
        self.calls[key] = {
            "binding": ref(key),
            "tool": BUILD,
            "executable_sha256": self.executable,
            "params": deepcopy(p),
            "request": token,
            "result": deepcopy(reply["result"]),
            "result_sha256": digest(reply["result"]),
        }
        return val

    def functions(self):
        return {ref(k): lambda params, k=k: self.calculate(k, params) for k in TOOLS}

    def preview(self, catalog):
        # Host.calculate validates shape and types. Access / site / input-version checks belong here.
        self.calls = {}
        host = Host(authorize=lambda *_: False, verify=lambda *_: False, functions=self.functions())
        result = {}
        missing = {}
        for k, field in TOOLS.items():
            try:
                result[k] = host.calculate(
                    catalog, "engineering." + k, {"scope": self.scope, field: self.expected[field]}
                )
            except (ValueError, TypeError, KeyError) as exc:
                missing[k] = str(exc)[:140]
        if all(k in result for k in ("mount-view", "port-view")):
            try:
                check_cross(self.expected["mounts"], self.expected["ports"])
            except ValueError as exc:
                for k in ("mount-view", "port-view"):
                    result.pop(k, None)
                    missing[k] = str(exc)
        receipt = {
            "format": "site-preview/1",
            "scope": self.scope,
            "calls": deepcopy(self.calls),
            "blocked": missing,
        }
        return result, receipt


def verify_receipt(receipt, scope, expected):
    require(
        receipt["scope"] == scope and not receipt["blocked"] and set(receipt["calls"]) == set(TOOLS),
        "过期或不完整的预览不能采用",
    )
    check_cross(expected["mounts"], expected["ports"])
    for key, field in TOOLS.items():
        entry = receipt["calls"][key]
        p = {"scope": scope, field: expected[field]}
        check_params(key, p)
        require(
            entry["params"] == p
            and entry["binding"] == ref(key)
            and entry["tool"] == BUILD
            and entry["executable_sha256"] == fingerprint()
            and entry["request"] == digest([ref(key), fingerprint(), BUILD, p])
            and entry["result_sha256"] == digest(entry["result"]),
            "预览记录与当前输入或工具不符",
        )
        check_result(key, p, entry["result"])
    return True


def sandbox_catalog(folder):
    from kowiki import registry

    path = folder / "sandbox-registry"
    require(not path.exists(), "演示注册表不能覆盖")
    for name in ("engineering.yaml", "usage.md"):
        registry.publish(path, ROOT.parent / "contracts" / name, MODULE, "example-only-offline")
    registry.lock_project(
        folder, path, "lab", ["engineering@" + MODULE], ["engineering.inspect@" + MODULE]
    )
    return registry.load_lock(folder, path, "lab")
