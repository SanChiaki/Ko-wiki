# 从指定提交生成内网移交包

日常更新可直接将 `main` 源码同步到内网 GitLab。PR 和主线推送保留自动检查与架构报告，均不构建或上传内网移交包。单个 Agent 的运行包仍可在 Studio 导出。

## 在 GitHub Actions 手动打包

1. 打开 [Actions → 内网移交包](https://github.com/SanChiaki/Ko-wiki/actions/workflows/offline.yml)，点击 **Run workflow**，选择 `main` 并确认。选择其他分支只会运行检查。
2. 工作流先对本次选定的提交执行完整 CI。检查通过后，构建并解压移交包，核对摘要、版本与源码，再仅用包内缓存重建。两份 ZIP 逐字节一致后才上传。
3. 在本次运行的 **Artifacts** 中下载 `Ko-wiki-offline-<完整提交号>`。解开 GitHub 的外层压缩包，保留移交 ZIP 及同名 `.sha256` 文件。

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
| `内网落地指南.md`、`应用扩展接口.md` | [部署指南](../docs/intranet.md) 和 [SDK 手册](../docs/extensions.md) | 安装、接入、升级和回滚 |
| `REVISION`、`SHA256SUMS.txt` | 完整 Git 提交号和文件摘要 | 先核对独立来源的外层摘要，解压后再运行 `sha256sum -c SHA256SUMS.txt`，macOS 使用 `shasum -a 256 -c SHA256SUMS.txt` |

底座发行时独立回放两个合成批次，创建并导出通用和盘点工作稿。企业应用由单独代码仓进行二次验收。站点方案、工程工具示例、专用报告、原始项目和企业凭据不会被打入通用发行包。协议教学用例和底座回归材料会保留在 `source/` 中。服务、应用与业务知识分别选版。

## 维护与升级

- 新增依赖时审查 `kowiki/requirements.txt` 和 [wheel 锁](offline/ops/wheel-digests.json)。一个包只允许一个版本，保留所有支持平台的准确文件名和摘要。`requirements.lock` 从该锁派生。wheel、ZIP、虚拟环境不提交。
- 通用修复在仓库合入，选择新提交重新构建。软件版本与业务本体版本独立。升级不自动重学项目、不提升候选、不切换业务版本锁。
- 使用新目录解压、安装、回放后再切换服务。保留旧运行目录与切换前的工作区备份。旧试点批次可核对原快照，旧模型回执缺少本版的运行摘要时，请用新的 `--draft` 和 `--tag`，避免覆盖历史。
- 验收覆盖软件流程、数据隔离、证据定位、签审阻断和合成反例。真实模型、真实专家、企业 CAD 服务及未见项目的交付质量需要在内网单独验收。
