"""Offline decision explorer. All quantities and conditional trials are synthetic."""
from __future__ import annotations

import argparse
import json
import tempfile
from copy import deepcopy
from pathlib import Path

from kowiki import viewer
from kowiki.ontology import require

from . import power_cable

INPUTS = {"design": ("目标配置", "target"), "inventory": ("现网台账", "layers"),
          "survey": ("现场核验", "clipboard"), "client": ("客户要求", "shield")}


def explain(row):
    """Supply presentation labels and checked, precomputed arithmetic, never code."""
    values = {item["source"]: item["value"] for item in row["evidence"]}
    for item in row["evidence"]:
        item["sourceLabel"], item["icon"] = INPUTS[item["source"]]
    permission = values["client"]
    count = values["survey"]
    if permission is None:
        row["check"] = "客户尚未确认是否允许利旧。现场核验不能替代客户许可。"
        return
    result = row["result"]
    reuse, required = result["reuse_quantity"], values["design"]
    new = power_cable.new_quantity({"required_quantity": required, "reuse_quantity": reuse})
    require(new == result["new_quantity"] and power_cable.check_quantity(row), "演示记录未通过示例宿主核验")
    row["check"] = (f"客户允许利旧。现有 {values['inventory']} 根，其中 {count} 根通过现场核验。"
                    if permission == "允许" else "客户禁止利旧，技术核验通过的电源线也不能计入。")
    row["working"] = {"function": "solution.cable-reuse-gap", "label": "需求数量 − 计入利旧",
                      "expression": f"{required} − {reuse} = {new} 根"}
    row["parts"] = ["reuse_quantity", "new_quantity"]


def scenario(base, title, permission, choice, reason):
    trial = deepcopy(base)
    for key in ("supersedes", "reviewed_by", "status", "working", "parts"):
        trial.pop(key, None)
    trial.update(state="trial", title=title, rationale=reason)
    for item in trial["evidence"]:
        if item["source"] == "client" and item["value"] != permission:
            item.update(value=permission, hypothetical=True)
    if choice is None:
        trial.update(result={}, action="solution.request-review", trialOnlyOutput=True,
                     uncertainties=["缺少客户许可，新增量暂不确定。"])
    else:
        demand = next(e["value"] for e in trial["evidence"] if e["source"] == "design")
        new = power_cable.new_quantity({"required_quantity": demand, "reuse_quantity": choice})
        trial["result"] = {"conclusion": "全部新装" if choice == 0 else "部分利旧",
                           "reuse_quantity": choice, "new_quantity": new}
    explain(trial)
    return trial


def demo():
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        power_cable.run(folder)
        data = viewer.project_view(folder, folder / "registry", project="DEMO", lock="baseline")
    data.update(title="站点改造方案", example=True)
    for row in data["records"]:
        explain(row)
        reuse = row["result"]["reuse_quantity"]
        row["choice"] = (f"第 {reuse} 根已确认可用，本次将 {reuse} 根全部计入方案。"
                         if row["state"] == "current" else f"第 4 根尚未核实，本次只计入已核实的 {reuse} 根。")
    current = next(r for r in data["records"] if r["state"] == "current")
    data["trials"] = [
        scenario(current, "保留 1 根备用", "允许", 3, "核实可用 4 根。为施工预留 1 根，方案只计入 3 根。"),
        scenario(current, "客户禁止利旧", "禁止", 0, "客户未授权使用现网电源线，本次利旧量为 0 根。"),
        scenario(current, "许可尚未明确", None, None, "先向客户确认许可范围，保留利旧和新增两项数量待核。"),
    ]
    for trial in data["trials"]:
        trial["choice"] = trial["rationale"]
    return data


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="生成电源线利旧的离线本体可视化示例")
    parser.add_argument("--out", type=Path, required=True)
    print(json.dumps(viewer.write(parser.parse_args().out, demo()), ensure_ascii=False))
