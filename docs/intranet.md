# Ko-wiki 内网部署

## 先选入口

| 要做什么 | 从哪里进入 | 预期结果 |
| --- | --- | --- |
| 单独验证底座 | `ko-runtime/run.py` 和 `source/examples/check_batch.py` | 空白项目、盘点示例、回环模型替身和回放检查 |
| 开发受控业务应用 | 单独的企业仓，参考 `source/docs/extensions.md` | 企业入口显式注册应用、工具、界面和交付评测 |
| 使用已有业务应用 | 对应企业仓的 `run.py` 及锁定的底座 | 打开该应用的模板、工作区与工具 |
| 让多位业务专家一起开发 | 使用登记了交付组件的宿主，打开 `/builder.html` | 个人账号和团队授权见运行包内 `source/docs/builder.md`。提供知识学习、定义修改、独立验收和团队内版本发布 |
| 从真实材料学习 | `ko-runtime/batch.py` 或 `python -m kowiki batch` | 按项目隔离的业务证据和待审候选 |
| 复核自主学习的 Agent 如何变更本体 | Studio 的「知识 → 本体演进」或 `python -m kowiki quality evolution` | 对照对象、属性和关系的五种操作，按历史项目验证依赖迁移 |
| 学完后追加历史项目，或换用新版规范 | Studio 的「知识」页，或 `python -m kowiki quality added-case`、`quality revision` | 保留已有定义，列出差异和受影响的判断。步骤见运行包内 `source/docs/draft-updates.md` |

站点方案 LLD 应用、站点模板和该应用的案例验收随企业仓维护。通用发行包保留协议、教学资料和回归测试。`blank/` 中没有预设站点结论，正式运行只向学习过程提供本批次批准的材料。

本体演进适用于「从零学习」的 Agent 和 `kowiki.agent.authoring` 形成的能力学习目录。升级后可在旧草稿中复查已有知识。命令行从 `ko-runtime/source` 运行，学习目录、原件和回放记录放在运行包之外。先用 `quality evolution list --dir "<学习目录>"` 核对版本，具体见运行包中的 `source/docs/ontology-evolution.md`。企业仓独立维护的学习脚本和组件字段需要单独接入。

## 1　安装独立的只读运行目录

需要 CPython 3.12、venv、ensurepip 和带 JSON 支持的 SQLite。运行包提供锁定的 Python 依赖。操作系统、Python、字体、Office 渲染器和企业服务由内网准备。先在可信记录中核对外层 ZIP 摘要和提交号，再在解压后的移交包目录执行。使用独立的新目录，避免覆盖已有项目。

```sh
set -eu
umask 077
unset PYTHONPATH PYTHONHOME KOWIKI_MODEL_PROVIDER KOWIKI_DSH_PROJECTS
unset KOWIKI_MODEL_URL KOWIKI_MODEL KOWIKI_MODEL_KEY
# macOS 可改用 shasum -a 256 -c SHA256SUMS.txt
sha256sum -c SHA256SUMS.txt
BASE="$HOME/ko-trial"
mkdir "$BASE"
python3.12 -I -B -m zipfile -e Ko-wiki-运行包.zip "$BASE"
R="$BASE/ko-runtime"
PY="$BASE/venv/bin/python"
python3.12 -I -B "$R/run.py" verify
python3.12 -I -B "$R/run.py" install "$BASE/venv"
"$PY" -I -B "$R/source/examples/check_batch.py" --runtime "$R"
"$PY" -I -B "$R/batch.py" --help
```

在 Windows 使用 `py -3.12`，安装后使用 `venv\Scripts\python.exe`。用系统权限限制部署目录的修改。环境、数据库和工作资料放在运行目录外。内网镜像仓可从指定提交重新生成底座发行包，命令见源码仓 `deploy/README.md`。

### Windows 文件写入自检

在安装好依赖的 Python 环境中，从源码仓根目录或运行包的 `source` 目录执行以下命令。测试在临时目录创建合成资料，覆盖并发写入、已有空目录、真实文件占用与输入隔离，不调用模型。

```powershell
python -X utf8 -B -m unittest -v kowiki.tests.test_file_publication
```

如果仍遇到错误，记录出错步骤、完整的 WinError 编号和调用栈。

- 32 或 33 可能与文件占用有关，5 也可能是目录没有写入或重命名权限。文件提交遇到这三类错误时会短暂重试，单个操作累计等待约 1.6 秒。持续失败时先确认目录权限和占用情况。
- 183 表示目标已存在，请检查是否有其他任务先完成了写入。旧版本有可能已写入目标文件后才报错，先核对原有记录，避免删除工作区或强制覆盖。
- 如旧版追加决策后留下 `records\.writing`，先停止使用该目录的写入任务，确认没有写入进程并备份记录后，再将残留标记移出目录。升级不会自动清理已有标记，以免干扰其他任务。

## 2　先在隔离目录验收

```sh
(cd "$R/source" && "$PY" -B -m kowiki studio serve --dir "$BASE/builder-lab" --builder-lab --port 8765)
```

打开 `http://127.0.0.1:8765/builder.html`，选择林悦，按[本机构建演练](builder.md#本机体验)核对界面和流程。演练只用合成资料。按 Ctrl+C 退出。

使用另一个目录创建正式项目。新项目默认使用通用工作台。企业应用使用自己的启动入口，例如 `"$PY" -I -B "$E/run.py" --runtime "$R" studio ...`。位于 `$E` 的应用需要与当前底座兼容，不能把应用文件复制进运行目录。

```sh
W="$BASE/private"
cd "$R/source"
"$PY" -B -m kowiki studio create --dir "$W" --id first --name '业务试点' --type generic
"$PY" -B -m kowiki studio account --dir "$W" --project first --project team-example --role developer --user editor
"$PY" -B -m kowiki studio account --dir "$W" --project first --project team-example --role user --user designer
"$PY" -B -m kowiki studio serve --dir "$W" --port 8766
```

开发者可构建、验收、审核、发布及使用。用户可用团队已发布的版本新建项目，并操作已授权的工作稿。每人使用独立账号。管理员按命令行提示设置密码。升级时核对[旧版账号迁移](studio.md#旧版账号迁移)。账号管理、备份、访问日志、加密和离职回收由内部部署方管理。Linux 单机试点可参考 `ops/` 中的服务与反向代理示例，使用独立账户和 HTTPS 源。服务默认只监听本机。企业入口可通过 `ops.serve.main(registry)` 复用同一组服务限制。

## 3　从空白到项目选版

1. 按原项目而非页码划分学习、校准和独立留出。每个训练目录分别准备 `input/`、可选 `reference/` 和 `history/`。评测原件、标准答案单独保管。用 `batch check-split` 协助查重，另查派生副本和同源项目。
2. 先执行 `batch prepare`。只在允许的内网环境配置模型，按项目运行 `learn`，再 `freeze` 固定候选。`index`、`propose`、`combine` 用于跨项目归纳。批量命令中只有 `learn` 和 `propose` 请求推理端点。各子命令参数见 `"$PY" -I -B "$R/batch.py" 子命令 --help`。
3. 开发者用 `studio import --candidate` 加载候选，按业务问题核对原文、对象、关系、规则、动作和决策影响，在 Agent 定义记录本体核对意见。发现冲突时回到候选修订。DORA 围绕具体证据补充专家说明和反例。
4. 开发者复核并用独立案例回放。访谈提炼的规则定义经复核发布后，由项目单独选用。确认记录只对本次定义有效。完整业务候选通过独立发布流程进入注册表，按项目锁定版本后用 `studio import --lock` 试用。步骤见 `source/docs/workflow.md`、`source/docs/ontology-decisions.md`。
5. 用户绑定新项目输入，试算、编辑和导出。开发者单独保管要素表、参照交付件和反例，分别验收工作稿和本体。缺少独立原件时记录未完成。模型建议、合成演练和专家核对记录不能替代业务审批。

## 4　升级与恢复

- 镜像仓同步通用底座。企业仓固定源码提交与移交包摘要。升级通过独立变更更新锁，验证源码一致后在新的只读目录重跑全部应用。
- 拷贝数据库前暂停写入并纳入事务日志，或采用一致性备份。数据库、资产、回执、版本库和选版锁一起保留。在副本上完成历史项目读写、DORA、出稿和评测回放后再切换。保留旧环境和未迁移的工作区。
- 单独验收目标机的反向代理、身份权限、渲染字体、企业模型、审批系统和工程工具。真实使用前用独立留出项目核实效果。工具计算预览和审批写入流程参见 `source/docs/extensions.md`，评测口径见 `source/docs/studio-assessment.md`。
