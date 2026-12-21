"""Rehearsal on isolated synthetic data. Does not read training projects, secrets, model or network."""

import argparse
import json
import os
import sys
from pathlib import Path


def main():
    os.umask(0o077)
    cli = argparse.ArgumentParser(description="三表、多站、工具、访谈和评测的离线合成演练")
    cli.add_argument("--runtime", type=Path, help="解压后的 ko-runtime 目录。默认从仓库运行")
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument("--example", action="store_true", required=True)
    args = cli.parse_args()
    lab = Path(__file__).resolve().parent
    base = args.runtime.expanduser().resolve() if args.runtime else lab.parents[1]
    source = base / "source" if args.runtime else base
    if not (source / "kowiki").is_dir():
        raise SystemExit("请指定 --runtime 或从仓库运行")
    root = args.out.expanduser().resolve()
    if root.exists() or root.is_relative_to(base) or root.is_relative_to(lab):
        raise SystemExit("请选择两个分发目录以外的全新路径")
    sys.path[:0] = [str(source), str(lab)]
    from lab.adapter import sandbox_catalog, save
    from lab.portfolio import compose, deliver
    from lab.studies import (
        create_files,
        interview,
        preflight,
        register,
        scoped,
        standard,
    )

    from kowiki.studio import model, station
    from kowiki.studio.store import Store

    root.mkdir(parents=True, mode=0o700)
    store = Store(root / "studio")
    blobs = create_files(root)
    cat = sandbox_catalog(root / "simulation-only")
    s = model.empty("portfolio", "项目级站点方案 · 合成预览")
    s["modules"], s["methods"] = station.build_catalog()
    s["modules"].update(cat.modules)
    s["methods"].update(cat.methods)
    s["selection"] = {
        "template": "example-portfolio@1.0.0",
        "modules": {k: v.get("version") for k, v in s["modules"].items()},
        "methods": {k: v["version"] for k, v in s["methods"].items()},
    }
    s["announcement"] = (
        "仅合成演练。图为 S1 扇区示意，非施工依据。工程输入在外部按版本重算。通用工作台重置会替换自定义页面。"
    )
    s["guidance"] = "合成快照仅用于验证工具回执、项目汇总、可编辑图元及同页核对。"
    register(store, s, blobs)
    vers, proof = preflight(store, s)
    rows = []
    for i, site in enumerate(sorted(vers), 1):
        std = standard(store, blobs, site)
        if i == 1:
            s["questions"] = std["questions"]
            first = interview(store, std, root)
        rows.append(scoped(store, s, std, i, site, vers[site], proof[site], cat, root))
    groups = compose(s, rows)
    results = deliver(store, s, root)
    (root / "keys").mkdir(mode=0o700)
    for role in ("author", "viewer", "expert", "reviewer"):
        key = store.grant("example-" + role, role, ["portfolio", first["id"]])
        dest = root / "keys" / (role + ".key")
        dest.write_text(key + "\n", encoding="utf-8")
        dest.chmod(0o600)
    receipt = {
        "fixture_only": True,
        "external_access": False,
        "customer_approved": False,
        "standard": first,
        "scenes": groups,
        "project": results,
        "sites": [
            {k: v for k, v in x.items() if k in ("site", "receipt", "pending", "rev")} for x in rows
        ],
    }
    save(root / "lab-receipt.json", receipt)
    print(json.dumps(receipt, ensure_ascii=False, indent=2))
    print("仅合成演练。查看 " + str(root / "project" / "delivery.pptx") + " 和同目录 lineage.html 。")


if __name__ == "__main__":
    main()
