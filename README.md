# Ko-wiki

从一份历史交付件开始，找出下个项目仍然需要回答的业务问题。模型负责探索材料、形成解释、查找反例，Ko-wiki 负责核对依据、试用候选、回放结果和锁定已审核版本。每个业务可以从空目录、一个目标和授权资料起步。

例如，盘点报告中的“本批已核清多少件”会改变补查安排。模型要区分扫描次数与物品件数，找到重复扫描和缺号的证据，再把问题、验收条件、对象定义、计算口径和可复用经验交给下一次任务。上次盘点的数字留在原项目。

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
python3.12 -I -B deploy/build_offline.py --ref HEAD --out dist
```

[内网指南](docs/intranet.md) 从训练与验收隔离讲到站点交付和评测。[发行说明](deploy/README.md) 介绍如何从指定提交生成离线包。运行时用 `Host.tools` 提供按权限筛选的计算和绘图服务，审批后的写入仍走 `Host.dispatch`。[站点 LLD 示例](examples/station_lld/README.md) 独立演示三张表、工程工具、典型场景 PPT、血缘和删线反例。示例与企业训练资料分开存放。

## 在网页中生成和验收方案

```sh
python3 -m kowiki studio serve --dir "$HOME/ko-studio-demo" --demo
```

打开 [Ko-wiki Studio](http://127.0.0.1:8765/)。在 [本体全景](http://127.0.0.1:8765/#graph) 点「现网电源线」看属性与关系，再点「电源线利旧评估」卡片上的「展开决策」，查看关联的业务方法、函数和动作。也可以从 [Agent 定义](http://127.0.0.1:8765/#agent) 点击电源线问题直接定位。点「计算新增量」，在「定义 / 本次运行」间切换。沿「决策流」核对 6 根需求、4 根利旧和 2 根新增，再到「项目实例」从合成表格追到工程量清单。在「试改条件」把预留量从 0 改为 1 根，检查新增量和工作稿。再到「评测」查看接地证据缺失时的扣分与阻断。「讲解」提供七段现场演示和可离线打开的讲稿。

[![站点方案的原件、输入值、决策、结果和引用页](docs/studio-flow.png)](docs/studio.md)

[使用和部署](docs/studio.md) · [评测设计](docs/studio-assessment.md) · [盘点复核实例](examples/studio-stock/)

演示项目允许在本机切换身份，只使用合成资料。内部项目应使用独立的受控目录及各自凭证。

## 看懂一次决策

```sh
python3 -m examples.ontology_view --out ./ontology-view.html
```

用浏览器打开生成的文件。先看为什么需求 6 根、利旧 4 根、预计新增 2 根。点「对比修订」看现场核验怎样改变结果，再用「条件推演」试试保留 1 根备用。点选卡片可以查证据和计算，切到「本体图谱」和「概念目录」可查看对象、关系、函数、动作。

[![电源线利旧示例的决策输入、判断逻辑和输出](docs/ontology-view.png)](docs/ontology-view.md)

用自己的候选或项目锁生成页面，见[本体浏览器指南](docs/ontology-view.md)。默认只导出定义和可复用知识。含项目记录的文件须按项目资料保管。

## 用自己的材料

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
| `ontology`、`decision` | 管理共享模块与业务扩展、可选业务方法、项目锁及已授权的取舍记录 |
| `dora` | 仅在需要专家补充时使用[访谈协议](kowiki/protocols/interview.md) |
| `wiki` | 显式启动[独立 Markdown 知识库](kowiki/wiki/AGENTS.md)，保留既有模板、检索、推理和仪表盘 |

## 数据与权限

- 项目目录包含原件快照、历史原答、未决问题和评测对照。放在受控位置，按会话分配读取范围。只将人工审核过的定义、问题、映射与经验发布到相应的共享范围。
- 本体定义分对象、关系、函数、动作。需要追溯的取舍用普通对象表示。跨项目复用的业务方法可独立锁版。每个项目显式选择模块版本，新版不会自动替换旧锁。
- 工具能验证引用与结构，原文是否足以支撑结论仍需业务复核。生产宿主负责身份、审批、文件权限、数据隔离、业务写入及回执。详见[决策与宿主接口](docs/ontology-decisions.md)。

本版有破坏性变更。旧 Wiki 命令统一加 `wiki` 前缀。旧版双文件作业、迁移入口和旧状态记录已移除。历史说明见[变更记录](kowiki/CHANGELOG.md)和[项目讨论归档](archive/README.md)。
