"""Build a deterministic, inspectable runtime ZIP from an explicit source allowlist."""

from __future__ import annotations

from io import BytesIO
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from ..ontology import require
from ..registry import digest
from . import definition
from .runtime import PROTOCOL

_FILES = {
    "": "__init__ _files common ontology registry sources source_grids source_documents",
    "agent": "__init__ __main__ cli definition decision_review runtime prompt_view briefing separation tools evidence instances attributes citations canvas review dsh reading",
    "agent/authoring": "__init__ discovery session trial references dialogue refinement",
    "agent/artifacts": "__init__ companion design fidelity formats layout native output_review render_check scene unit_review units visual word",
}
_REQUIREMENTS = "PyYAML>=6.0\nopenpyxl>=3.1\npython-pptx>=1.0\nPillow>=10.0\nlxml>=4.9\nXlsxWriter>=3.0\n"


def portable(bundle):
    definition.verify(bundle, allow_trial=True)
    root = Path(__file__).resolve().parents[1]
    trial = bundle["status"] != "released"
    pin = bundle["digest"]
    args = [
        "python",
        "-m",
        "kowiki.agent",
        "run",
        "--agent",
        "agent.json",
        "--pin",
        pin,
    ]
    if trial:
        args.append("--trial")
    investigate = [*args[:3], "investigate", *args[4:]]
    manifest = {
        "format": "ko-portable/1",
        "agent": "agent.json",
        "agentDigest": pin,
        "status": bundle["status"],
        "protocol": PROTOCOL,
        "stdio": args + ["--stdio"],
        "dsh": args + ["--allow-dsh"],
        "investigate": {"stdio": [*investigate, "--stdio"], "dsh": [*investigate, "--allow-dsh"]},
        "files": {},
    }
    content = {
        "agent.json": definition.encode(bundle).encode(),
        "requirements.txt": _REQUIREMENTS.encode(),
    }
    for path, stems in _FILES.items():
        for name in stems.split():
            file = root / path / (name + ".py")
            require(
                file.resolve().is_relative_to(root) and not file.is_symlink(),
                "运行包只能包含仓库内的受控源码",
            )
            content[file.relative_to(root.parent).as_posix()] = file.read_bytes()
    for name in ("dsh-flash.yml", "dsh-images.mjs"):
        content["kowiki/agent/" + name] = (root / "agent" / name).read_bytes()
    command = " ".join(args)
    guide = f"""# 独立 Agent

{"此包仅限试做，不代表正式发布。" if trial else "此包对应 Studio 中选定的发布版本。"}
请在受信环境核对包来源和宿主批准的 agent.json 摘要。摘要用于核对内容变化，不提供身份认证。
使用 Python 3.11+，先在隔离环境执行 `python -m pip install -r requirements.txt`。读取 PDF 还需 pdftotext。
本机 dsh 已授权且输入允许提交给模型时，示例命令为

```sh
{command} --scope "本次范围" --input "项目输入.xlsx" --out "本次输出" --allow-dsh
```

每份输入单独添加 --input。参考样式用 --style，不能作为事实。输出目录须为新路径。
在原交付完成后，可用同一份输入和已生成的工作稿另行调查。先确认允许模型读取这些内容。

```sh
{" ".join(investigate)} --dir "本次输出" --input "项目输入.xlsx" --out "本次调查" --allow-dsh
```

investigation.json 记录问题、依据、建议、访谈首问和查证过程。原输入、请求和答复随调查目录留存，请在授权范围内保管。
若使用外部宿主，按 manifest.json 的 investigate.stdio 参数传入相同的目录和输入。模型不能审批或修改版本。
用宿主自己的模型时，读取 manifest.json 中的 stdio 参数并追加相同的范围、输入和输出选项。
每轮从标准输出读一行 JSON，用其中 prompt 调用模型，将回复的一条 JSON 工具请求写入标准输入。
重复直至出现 done。工具进程不主动联网。宿主负责模型、授权、审计、保管输出与人工确认。
请勿向模型提供文件系统、命令行或发布权限。本包不包含 Studio、账号、项目、历史交付件或独立答案。
如外部技能未注册，模型只能提示缺口。宿主通过 Python 接口 Run(..., capabilities=...) 绑定审核过的只读工具。
delivery.*、evaluation.json、run.json 和 scene.json 是受控的项目材料。用新的输出目录保存改稿。
如有 instance-values.json，它包含按标识登记的项目原始行和属性来源。请与输入同等保管，续问时保留原文件。
"""
    content["README.md"] = guide.encode()
    manifest["files"] = {name: digest(data) for name, data in content.items()}
    content["manifest.json"] = definition.encode(manifest).encode()
    out = BytesIO()
    with ZipFile(out, "w") as z:
        for name, data in sorted(content.items()):
            entry = ZipInfo(name, (2000, 1, 1, 0, 0, 0))
            entry.compress_type = ZIP_DEFLATED
            z.writestr(entry, data)
    return out.getvalue()
