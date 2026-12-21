"""Isolated example executable. Reads exactly one small JSON request and emits one response."""

import json
import sys
from decimal import Decimal


def shape(key, style, label, x, y, w, h):
    return dict(id=key, kind=style, label=label, x=x, y=y, w=w, h=h)


def run(tool, params):
    if tool == "path-length":
        meters = sum(Decimal(str(seg["length"])) for seg in params["path"])
        return {"value": float(meters), "unit": "m", "definition": "given-route"}
    if tool == "mount-view":
        m = params["mounts"]
        nodes = [
            shape("pole", "pole", m["pole"], 140, 16, 46, 192),
            shape("panel", "panel", m["antenna"], 16, 23, 68, 158),
        ]
        edges = [["pole", "panel"]]
        for n, rru in enumerate(m["radios"]):
            key = "rru" + str(n + 1)
            nodes.append(shape(key, "radio", rru, 240, 28 + n * 90, 94, 70))
            edges.append(["pole", key])
        return {"nodes": nodes, "edges": edges}
    if tool == "port-view":
        nodes = []
        edges = []
        for n, link in enumerate(params["ports"]):
            a = "source" + str(n + 1)
            b = "target" + str(n + 1)
            nodes.extend(
                [
                    shape(a, "from", link["from"], 4, 28 + n * 90, 135, 64),
                    shape(b, "to", link["to"], 211, 28 + n * 90, 135, 64),
                ]
            )
            edges.append([a, b])
        return {"nodes": nodes, "edges": edges}
    raise ValueError("unsupported")


if __name__ == "__main__":
    request = json.loads(sys.stdin.buffer.read(32769))
    reply = {
        "operation": request["operation"],
        "version": "example-1.0",
        "request": request["request"],
        "result": run(request["operation"], request["params"]),
    }
    sys.stdout.buffer.write(
        json.dumps(reply, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")
    )
