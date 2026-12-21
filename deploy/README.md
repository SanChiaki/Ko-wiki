# 从指定提交生成内网移交包

Ko-wiki 源码和内网配套都在同一仓库维护。每次推送到 `main` 后，现有 CI 使用该次提交构建并复测，全部通过后在该次 GitHub Actions 运行的 **Artifacts** 下提供 `Ko-wiki-offline-<完整提交号>`。下载后先解开 GitHub 的外包装，保留内层移交 ZIP 及同名 `.sha256`。PR 校验也会执行构建和复测，不上传发行物。

## 在本机构建

在经批准的构建机上使用带 Git 元数据的仓库和 CPython 3.12，需包含 `venv`、`ensurepip` 和 SQLite JSON 支持。构建会运行所选提交中的程序，请只选择受信任的提交。没有 Git 历史的源码压缩包不能解析版本。

```sh
REV="$(git rev-parse HEAD)"
python3.12 -I -B deploy/build_offline.py --ref "$REV" --out dist
(cd dist && shasum -a 256 -c *.sha256)
```

可改用已取回的标签或完整提交号。程序从 Git 导出选定版本的装配脚本、依赖清单、应用、文档和示例，忽略暂存区、未提交修改、未跟踪文件与 `archive/`。产物不覆盖已存在的同名文件。默认向 PyPI 请求清单指定的 wheel，按文件名和 SHA-256 核对。下载失败、摘要不符、回归失败都不会生成可移交的 ZIP。

**断网重建**时提供经过核验的 wheel 缓存，例如上一版解压后的 `ko-runtime/wheels/`。该参数关闭下载，不足时列出缺失文件。缓存中未登记的文件不会打包。

```sh
python3.12 -I -B deploy/build_offline.py --ref "$REV" \
  --wheelhouse /srv/ko-cache/wheels --out dist-rebuilt
cmp dist/*.zip dist-rebuilt/*.zip
```

构建与自检使用临时环境。本地回环替身需要打开临时端口，不调用企业模型。固定平台、Python、压缩库和依赖后，按文件内容可重复构建。不同系统的压缩结果可能有差异，正式转移以实际发行物的可信摘要为准。

## 交付内容

| 文件 | 来自哪里 | 使用边界 |
| --- | --- | --- |
| `Ko-wiki-运行包.zip` | `kowiki/`、协议、教学资料、技能、测试、`deploy/offline/` 中的运行脚本与校验后的 wheel | 解压成 `ko-runtime/`。原生入口 `python -m kowiki batch` 与离线快捷入口 `batch.py` 使用相同实现 |
| `空白业务项目.zip` | 本版 `kowiki init` 实际生成的两份 YAML | 只有项目目标和空草稿。批量训练自动为每个项目分别初始化 |
| `站点LLD-工具与出稿示例.zip` | `examples/station_lld/` 和 `examples/check_batch.py` | 单独解压成 `ko-example/`。工程接口、样例契约和临时审批只用于演练 |
| `内网落地指南.html`、`内网落地指南.md` | [同一份指南](../docs/intranet.md)、前端代码和本次演练的可视化数据 | 支持离线阅读、切换工具、查回执和查看示例页 |
| `合成演练/` | 构建时按白名单复制本次生成的三份表格、PPT、血缘、评测和回执 | 无 Studio 数据库、访问令牌、模拟注册表、外部数据或用户文件 |
| `REVISION`、`SHA256SUMS.txt` | 完整 Git 提交号和文件摘要 | 先核对独立来源的外层摘要，解压后再运行 `sha256sum -c SHA256SUMS.txt`，macOS 使用 `shasum -a 256 -c SHA256SUMS.txt` |

正式部署请依照[内网落地指南](../docs/intranet.md)的第 03、04 节安装并从训练项目起步。运行目录保留只读副本。接入企业绘图和计算服务时，在受控的业务宿主中实现 `Host.tools` 的授权、取值、核对和回执接口，参考第 02 节和[站点示例](../examples/station_lld/README.md)。原始项目、专家经验、企业工具实现、凭据和项目锁由内网自行管理。

## 维护与升级

- 新增依赖时审查 `kowiki/requirements.txt` 和 [wheel 锁](offline/ops/wheel-digests.json)。一个包只允许一个版本，保留所有支持平台的准确文件名和摘要。`requirements.lock` 从该锁派生。wheel、ZIP、虚拟环境不提交。
- 通用修复在仓库合入，选择新提交重新构建。软件版本与业务本体版本独立。升级不自动重学项目、不提升候选、不切换业务版本锁。
- 使用新目录解压、安装、回放后再切换服务。保留旧运行目录与切换前的工作区备份。旧试点批次可核对原快照，旧模型回执缺少本版的运行摘要时，请用新的 `--draft` 和 `--tag`，避免覆盖历史。
- 验收覆盖软件流程、数据隔离、证据定位、签审阻断和合成反例。真实模型、真实专家、企业 CAD 服务及未见项目的交付质量需要在内网单独验收。
