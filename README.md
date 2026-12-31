# Ko-wiki

开发前请阅读 [Agent、工作区与 Studio 的边界](docs/architecture.md)。本地用 `python3 -IB ci/quick.py` 跑相关回归，完整验证由 GitHub CI 在 PR 和主干上执行。

从一份历史交付件开始，找出下个项目仍然需要回答的业务问题。模型负责探索材料、形成解释、查找反例，Ko-wiki 负责核对依据、试用候选、回放结果和锁定已审核版本。每个业务可以从空目录、一个目标和授权资料起步。

例如，盘点报告中的“本批已核清多少件”会改变补查安排。模型要区分扫描次数与物品件数，找到重复扫描和缺号的证据，再把问题、验收条件、对象定义、计算口径和可复用经验交给下一次任务。上次盘点的数字留在原项目。

[单独发布本体，供多个 Agent 引用](docs/shared-ontology.md)说明怎样维护团队共用的对象、属性和关系，锁定版本，提修改建议，以及换版时只核对变化。

[从团队知识到项目定稿](docs/knowledge-projects.md)说明怎样独立维护 LLM Wiki、选用规范构建 Agent、从我的项目出稿与补证，并从 PPT 数字回查本次依据。

## 从零构建 Agent

在 Codex、Pi、OpenCode、Claude Code 或其他 Harness 中打开本仓库，使用 `kowiki-learn` 技能，告诉它「学习『资料』目录」。**谁在运行 Agent，就由谁学习。** 例如当前使用 Codex，Codex 就逐轮阅读和归纳，Ko-wiki 提供材料、核对引文、保存知识和进度。无需安装或启动 dsh。找到同一项目的输入和交付件并核实对应关系后，再继续试做与能力学习。只有书籍、手册或规范也可以学。见[自动判断与续学](docs/full-study.md)和[用候选出稿及独立评测](docs/skill-handoff.md)。

在 Harness [一键构建 Agent](docs/full-study.md#在-studio-接着构建-agent) 时即可登记固定 ID。在获准的工作区执行 `studio link-study` 后，启动 Studio 即可查看学习进度、试用首个能力检查点。更新和后续访谈沿用同一个 Agent。`studio import --from-project` 仍用于创建交付项目。

已有 Agent 时，用 `/kowiki-apply 用 ./试做包 和已确认摘要，按 ./本期输入 目录出稿，另存 ./本期结果`。Agent 可以查目录、搜索并按需打开文件。普通运行保留本次作业记录，不增加已学习资料。要测新项目表现，请把参考稿和评分依据单独保管，冻结结果后再用 `/kowiki-evaluate` 对照。见[三个入口的资料范围](docs/skill-handoff.md)。

[在统一工作台核对 Agent 的调查与修改建议](docs/discovery.md)。从 Agent 中心进入草稿、已发布版本或项目。打开「调查发现」可查看模型自己选取的证据，补充复核意见或进入 DORA 访谈。确认修改后，可沿用原输入和原要求复验。

[在 Studio 与独立宿主运行同一版 Agent](docs/portable-agent.md)。新建的「从零学习」任务默认使用独立运行时。开发者在网页上核对本体、访谈与验收，也可导出版本固定的运行包。使用者通过工作台对话、预览、编辑、回查依据并反馈，也可由其他宿主通过 Python 或 JSONL 调用。

[创建空白 Agent、从试做中归纳并回放](docs/empty-agent.md)。有本机 dsh Flash 授权的团队可通过 Studio 从历史输入和交付件开始。学习候选与发布版本分别管理。[同一 Agent 更换输入与交付格式](docs/adaptive-delivery.md)介绍混合文档、按需取证、可编辑文件和套用正式模板。

[共享实例目录与产品规格](docs/shared-catalog.md)介绍如何在学习 PDF 产品手册时提取规格、对照原页审核候选，也可以从已学习的产品表或新规格表导入，经复核后授权给指定的 Agent 发布版，在项目中锁版、匹配并回查数值来源。

## 先跑一个离线示例

在仓库根目录使用 Python 3.9 或更高版本。

```sh
python3 -m pip install -r kowiki/requirements.txt
python3 -m examples.delivery
python3 -m examples.power_cable
python3 -m unittest discover -s kowiki/tests
```

[盘点示例](examples/delivery.py) 在临时目录使用手写的[合成候选](examples/count/draft.yaml)，演示两次扫描清单的列顺序改变后，怎样按列名重新统计。应看到两个批次分别为 1 件、3 件，第一项在两处引用。它还演示了第二个项目只拿发布版本和新输入出稿。[电源线示例](examples/power_cable.py) 展示了取舍、改判和受控动作。两者都不连接线上服务。

## 批量学习与内网交付

为每个训练项目单独建立 `input/`，可补充 `reference/` 和 `history/`。留出项目由评测方另存。`batch prepare` 从空定义起步，`learn` 在项目内查证，`freeze` 固定候选，`index`、`propose` 和 `combine` 汇总共性与分歧。只有 `learn`、`propose` 会请求明确指定的模型。汇总后先访谈、评审、回放，再选择要发布的版本。

```sh
python3 -m kowiki batch --help
python3 -I -B examples/check_batch.py
```

内网可直接将 `main` 源码同步到 GitLab。PR 和主线推送只运行检查。需要离线移交时，在 GitHub Actions 中手动运行「内网移交包」，选择 `main`。详见[发行说明](deploy/README.md)和[内网指南](docs/intranet.md)。

## 在网页中生成和验收交付件

```sh
W="$(mktemp -d)"
S=examples/studio-stock
python3 -m kowiki studio create --dir "$W" --id batch --name '盘点复核' --type stock
python3 -m kowiki studio bind --dir "$W" --id batch --profile "$S/bindings.json" --input inventory="$S/batches.csv"
python3 -m kowiki studio account --dir "$W" --project batch --role developer --user editor
python3 -m kowiki studio serve --dir "$W"
```

按提示设置密码，用 `editor` 登录 [Ko-wiki Studio](http://127.0.0.1:8765/)。在 [Agent 定义](http://127.0.0.1:8765/#agent) 选择业务问题，到[本体图谱](http://127.0.0.1:8765/#graph)检查决策与项目实例。试着把实盘件数从 18 改为 19，查看复盘建议和血缘。要运行评测，请在评测页导入[合成要素表和能力用例](examples/studio-stock/)。正式项目请使用[独立工作区和个人账号](docs/studio.md#用自己的项目)。

## 业务专家协作构建

用独立空目录运行 `python3 -m kowiki studio serve --dir "$HOME/ko-builder-lab" --builder-lab --port 0`，打开终端显示的本机演练地址。一位开发者可完成全流程，也可邀请其他开发者共同整理通用资料和历史项目，在决策关系中核对本体、续答 DORA 访谈、从试做稿标记问题、复验并按版本发布。演练只使用合成数据。正式团队使用个人账号和单独的工作区。详见[开发工作台与放行条件](docs/builder.md)。支持多版本 PPT 的应用还可以[确认交付定义、学习模板和在工作台通过对话调整版式](docs/delivery.md)。

## 在独立仓库开发 Agent

使用 [Studio SDK v1](docs/extensions.md) 注册应用、工具、界面和交付评测。企业仓持有入口、版本锁与业务回归。Ko-wiki 独立提供通用工作台和盘点示例。站点方案 LLD 由企业应用入口装入，旧项目需使用登记了原模板版本的宿主。`Host.tools` 提供计算和绘图预览，经审批的业务写入使用 `Host.dispatch`。

[使用和部署](docs/studio.md) · [评测设计](docs/studio-assessment.md) · [盘点复核实例](examples/studio-stock/)

## 看懂一次决策

```sh
python3 -m examples.ontology_view --out ./ontology-view.html
```

用浏览器打开生成的文件。先看为什么需求 6 根、利旧 4 根、预计新增 2 根。点「对比修订」看现场核验怎样改变结果，再用「条件推演」试试保留 1 根备用。点选卡片可以查证据和计算，切到「本体图谱」和「概念目录」可核对对象、关系、规则和动作。

[![电源线利旧示例的决策输入、判断逻辑和输出](docs/ontology-view.png)](docs/ontology-view.md)

用自己的候选或项目锁生成页面，见[本体浏览器指南](docs/ontology-view.md)。默认只导出定义和可复用知识。含项目记录的文件须按项目资料保管。

## 手工编写候选

```sh
P="$(mktemp -d)"
python3 -m kowiki init "$P" --project sample --goal '出具批次盘点报告' --module stock
python3 -m kowiki source add examples/count/before.csv --dir "$P" --ref scan@1 --role input
python3 -m kowiki source add examples/count/history.txt --dir "$P" --ref report@1 --role history
python3 -m kowiki learn brief --dir "$P"
```

将最后一条命令的输出和获准读取的材料交给模型。模型按[通用任务说明](kowiki/protocols/learn.md)写项目里的 `draft.yaml`。CLI 不预设模型提供商，不会主动把资料发往外部。用 [学习、出稿和验收指南](docs/workflow.md) 继续试用和回放。指南也提供一套可逐行运行的命令。

| 入口 | 负责的事情 |
| --- | --- |
| `init`、`source` | 记录目标，按项目保存有版本的资料，核对原文、表头、候选主键和统计 |
| `learn` | 提供任务说明，检查支持与反驳材料，冻结候选，导出可复用上下文，回放后登记审核发布 |
| `apply`、`evaluate` | 组装可追溯的评审稿，用独立对照复算，检查跨版本变化 |
| `ontology`、`decision` | 管理共享模块与业务扩展、可选的规则定义、项目锁及已授权的取舍记录 |
| `dora` | 仅在需要专家补充时使用[访谈协议](kowiki/protocols/interview.md) |
| `wiki` | 显式启动[独立 Markdown 知识库](kowiki/wiki/AGENTS.md)，保留既有模板、检索、推理和仪表盘 |

## 数据与权限

- 项目目录包含原件快照、历史原答、未决问题和评测对照。放在受控位置，按会话分配读取范围。只将人工审核过的定义、问题、映射与经验发布到相应的共享范围。
- Studio 展示对象及其属性、关系、规则和动作。决策事项由 Agent 组织，需要独立流转的审批单可作为对象。自然语言规则定义可以独立锁版。每个项目显式选择模块版本，新版不会自动替换旧锁。
- 工具能验证引用与结构，原文是否足以支撑结论仍需业务复核。生产宿主负责身份、审批、文件权限、数据隔离、业务写入及回执。详见[决策与宿主接口](docs/ontology-decisions.md)。

本版有破坏性变更。旧 Wiki 命令统一加 `wiki` 前缀。旧版双文件作业、迁移入口和旧状态记录已移除。历史说明见[变更记录](kowiki/CHANGELOG.md)和[项目讨论归档](archive/README.md)。
