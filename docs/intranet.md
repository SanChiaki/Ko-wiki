# 从空白项目到站点方案 LLD

Ko-wiki 内网试点指南 · 在移交包的 `REVISION` 中查看源码提交号，生成方法见仓库 `deploy/README.md`。

**建议启动方式是空业务项目、通用学习方法、独立的企业工具适配。** 先让模型从多组历史输入和交付件中提炼候选。专家确认适用条件，团队评测后发布版本。新项目只带选定版本、当前输入和授权能力。计算与绘图通过宿主调用，输出同时供方案、血缘和评测使用。

## 01　先看交付边界

| 要办的事 | 从哪里开始 | 会带来什么 |
| --- | --- | --- |
| 从零学习多批真实项目 | `ko-runtime/batch.py prepare` | 按项目执行空白初始化，登记本项目证据。只有显式执行学习命令才请求模型。 |
| 手工研究一个项目 | `blank/`、`kowiki init` 或 `batch.py new` | 只有项目目标与空草稿。业务对象、关系、函数、动作、业务方法和发现均为空。 |
| 验证出稿和图纸链路 | 单独解压 `ko-example`，执行 `pilot.py --example` | 合成三本 Excel、四站、项目级五页稿、单站八页模板、演练访谈、回执和反例。 |
| 上线企业站点 Agent | 已签审版本、企业模型、工具适配、真实版式和留出集 | 按企业规则开发与验收。正式工作区不继承演练项目、审批或知识。 |

**代码和业务知识要分开看。** 主线含 `station`、`stock` 和教学案例。`studio create --type station` 会带示例定义、方法和出稿代码，即使不加 `--demo`。`generic` 也有占位对象。两者都不适合作为零先验学习起点。正式批次只接触明确登记的来源与学习协议。不要让 Agent 把仓库、教程、示例、旧报告或这份指南当作学习材料。

| 边界 | 已经具备 | 落地时需要补的内容 |
| --- | --- | --- |
| 通用底座 `source/kowiki/` | 资料快照、批量学习、候选归并、版本锁、Method、决策记录、Host 工具请求、Studio、原生 PPTX、双轨评测 | 内网身份、审批、推理端点和工程工具由企业提供 |
| 仓库 `deploy/` 和 `examples/` | 构建程序、安装与服务脚本、工具示例和合成验收 | 指定提交后自动打包。依赖二进制只在构建时加入，示例单独解压 |
| 企业应用 | 可使用通用导入和工作台审稿 | 真实输入字典、跨表主键、分组依据、站点覆盖、专用版式、真实工程服务与验收标准 |

批量学习会形成可发布的定义、提问、验收口径、映射和自然语言方法。它不修改模型权重。当前主线没有一键从任意三本 Excel 自动生成完整企业 LLD 的通用编译器。`learn publish` 不会安装 Python 插件或让 Studio 自动调用新工具。

## 02　工具接入位置

**把执行接口放在业务 Agent 的运行时宿主。** 本体表达业务含义与输入输出，模型依据已发布的业务方法判断何时需要工具。宿主把获准的函数或动作绑定到具体实现，检查作用范围、身份、版本与结果。这样替换 CAD 厂商或计算服务时，业务含义不变就只需调整适配器和回归用例。

| 问题 | 负责位置 | 站点例子 |
| --- | --- | --- |
| 定义什么 | Object、Link、属性与单位 | 站点、扇区、天线、端口、路由、预览图及来源关系。每个项目的测量值保存在项目快照。 |
| 什么时候用、怎样权衡 | 自然语言 Method 和项目约束 | 工程要求的距离口径、哪些资料可接受、冲突时需谁确认、何时只给预览。 |
| 读入什么、返回什么 | Function | 沿已给路线计算长度、验证端口一致性、按挂载关系绘制预览。 |
| 谁真正执行 | 业务宿主及受信任的适配器 | 选择 SDK、HTTP、CAD 进程或 MCP 工具。管理凭据、超时、限流、重试、缓存和审计。 |
| 什么会改变业务状态 | Action，必要时关联决策对象 | 把复核通过的图纳入指定项目稿，写正式图纸库、下发任务。 |
| 用户看到什么 | Studio 与交付渲染器 | 同一份结构化结果生成原生图元、连线、文本和证据索引。浏览器负责呈现和确认。 |

**不增加单独的作业层。** 模型可以先做同一站点多种方案的预览，也可以先要求补资料。必须记录的是输入事实、结论、引用关系、批准和实际改动。只有值得独立复核或被下游引用的取舍才建决策对象。确定性计算不需要逐个建决策点。

### 学习时还不知道需要什么工具，怎么办

零先验实验中，先不给学习会话站点工具清单。让它找出哪些交付结果仅靠输入无法验证，提出所需能力、输入、输出和反例。若只看到 PPT 中有距离值和一幅天线图，最多能提出测距或绘图的候选需求，无法据此确认工程公式、真实来源或厂商 API。专家澄清口径，工程团队映射已有能力，验收后才开放给运行时。以后允许使用工具目录的学习实验可以另作一组。

运行时让模型按需选择。`Host.tools(...)` 在 `kowiki/tools.py` 中提供只读接口。`describe` 只列出当前用户在当前对象上获准调用的版本化计算函数。模型可以不调用、只选一个，也可以根据上次结果继续查证。下面是完整的单次模型请求，`item-01` 是应用签发的当前对象引用。

```json
{"capability":"engineering.path-length@1.0.0","target":"item-01"}
```

宿主调用 `request(actor, model_request)`，从服务端查出事实和授权，调用前后均核对快照，只返回已归档的预览。模型不能代填原始数据、换站、加执行命令或借此发起正式写入。`check_host.py` 用构造请求验证这条路径。`pilot.py` 为覆盖全部出稿类型显式演练三个工具。两者均未接入实际企业模型。生产要把上述两个回调挂在 Agent 的工具接口上。

### 三种调用如何区分

| 能力 | 必需输入 | 输出与校验 | 何时暂停 |
| --- | --- | --- | --- |
| 抱杆图 | 站点、扇区、设计版次、杆号和挂载清单。正式图还要按所需精度输入安装位置、尺寸、朝向等 | 核对对象清单、几何边界和挂载对应。每个图元应关联设备标识。示意图须标明适用范围 | 缺挂载关系则不猜位置。没有尺寸时不能把示意图当施工图。 |
| 天线连接图 | 两端设备与端口、端口映射、适用版本 | 每条边回到两端标识和原始行。核对漏线、多线、方向、跨站和重复占用。实际规则以工程约定为准。 | 端口冲突时只保留可确定的部分，并列出待核点。 |
| 拉远距离 | 起终点、路径或坐标、计量口径和单位。若用坐标还需坐标系与精度 | 结果必须携带口径、单位、输入摘要和工具版本。示例只测沿给定路径的长度。 | 未说明直线、沿路由、垂直落差或含余量材料长度的关系，先澄清，缺段不可填零。 |

生成临时预览且没有业务副作用时，适合用 `calculation`。只返回真假的约束可用 `check`。若第三方“预览”接口实际会建正式工单、覆盖文件或消耗需要审批的费用，按有副作用的动作处理。一次远程调用是否耗时，不能决定其类别。

### 代码里具体接在哪里

1. 在本体模块声明 `reads`、`returns`、`kind`、动作的 `criteria` 及所影响对象。参考 `ko-example/contracts/engineering.yaml` 与 `usage.md`。只声明业务合同，服务地址、脚本路径、凭据和程序代码放在受管部署环境。
2. 在 [runtime.py](https://github.com/SanChiaki/Ko-wiki/blob/main/kowiki/runtime.py) 的 `Host` 登记 `模块.能力名@模块版本`。例如 `engineering.path-length@1.0.0`。此版本是模块版本，另记实施工具版本及二进制或镜像摘要。先用 `registry.load_lock` 解析项目固定的模块和方法。
3. 在宿主调用前检查请求人、项目、站点、扇区、输入版本、最小必要字段。`Host.calculate` 检查声明的计算字段与类型，**不会代办读取授权、单位换算、业务校验或深层图结构校验**。`check` 回调收到调用方提供的事实，必须返回布尔值。计算回调还需处理嵌套对象、精度和缺数。
4. 工具返回值经校验形成不可变回执。把值或图纸引用写入项目的结果记录，保留 `parents`、`logic`、`scope`、`evidence` 及请求、结果摘要。模型可综合判断，不能捏造回执。生成 PPT、血缘和评测时引用同一版本。
5. 需要持久写入时，由宿主经 `decisions.append` 登记已核对决定。`Host.dispatch` 重新读取有效记录、依赖、授权、审批及校验条件，再调用绑定动作。业务系统负责真实审批复核、事务、幂等和并发控制。重复提交应返回已有结果，超时先查业务状态。
6. [Studio 应用注册](https://github.com/SanChiaki/Ko-wiki/blob/main/kowiki/studio/applications.py) 由可信代码维护。当前仅预置 `station` 和 `stock`。正式可独立部署宿主，生成版本化结果再交给 Studio，也可在受管分支为企业应用注册 `init / derive / build`，补服务端的显式调用入口。不要在每次页面读取、预览和血缘遍历触发的 `model.facts()` 或 `derive()` 中反复远程调用。当前网页聊天没有自动发现和执行外部工具的通道。

```python
# 受信宿主示意。catalog 来自版本锁，actor、scope、facts 由服务端核实。
host = Host(
    authorize=permissions.allows,
    verify=approvals.verify_current,
    functions={
        "engineering.path-length@1.0.0": bridge.measure,
        "engineering.mount-view@1.0.0": bridge.mount_preview,
        "engineering.port-view@1.0.0": bridge.port_preview,
        "engineering.same-snapshot@1.0.0": bridge.check_snapshot,
    },
    actions={"engineering.adopt@1.0.0": archive.adopt_once},
)
# 这四个回调由宿主注入，模型只拿到可用能力卡片和会话签发的对象引用。
tools = host.tools(
    catalog, allowed=permissions.can_preview, load=evidence.load,
    current=evidence.is_current, record=audit.archive,
)
cards = tools.describe(actor, handle)
# 模型可以不调用，也可从 cards 中选择。只有服务端确定 actor。
if model_request:
    preview = tools.request(actor, model_request)

# 仅在已确认记录生效、调用方另外请求采用时执行
host.dispatch(project_dir, registry_dir, project_id, confirmed_id, actor)
```

上段是接口示意。`load(actor, binding, target)` 从授权资料返回版本与参数，`current(actor, binding, target, version)` 在执行前后核查，`record(actor, event)` 保存摘要并返回回执编号。原图、输入与原始响应由宿主另存。模型没有参数、身份、地址与写入权限。可执行版本在 `ko-example/lab/adapter.py`、`check_host.py`。示例把固定本机程序当作外部工具，以标准输入输出交换 JSON。将 `FixtureBridge.invoke` 替换为获批服务适配器，并按真实规范替换参数解析和结果校验。示例仅支持明确给出的有序米制分段和小型拓扑。仅替换服务 URL 无法变成工程设计工具。

### 宿主必须保存什么

| 层次 | 建议保留的最小信息 |
| --- | --- |
| 输入依据 | 项目、站点、扇区、设备或端口、设计版次、来源文件摘要、表页位置、字段口径与单位 |
| 工具调用 | 能力标识、模块锁、工具构建版本、参数摘要、受控原始参数引用、运行标识、时间、状态及失败原因 |
| 输出 | 数值与单位、图元与端点、源图及预览文件摘要、适用范围、校验结果和受控存储引用 |
| 业务采用 | 被选用的成果摘要、确认记录、授权主体、审批时间、被替代版本、项目修订与 PPT 要素标识 |

工具在内网运行，网络出口遵循允许清单。参数来自已验明的事实，拒绝模型指定任意命令、路径或 URL。按权限隔离缓存，可按项目、范围、绑定版本、实现版本、数据快照及参数摘要查找。变化时重算受影响结果，旧稿保留旧证据。示例采取整套输入摘要，范围较保守。生产可细化为字段依赖。

耗时绘图可以返回受控任务号，异步完成后核对输入是否仍是同一版。过时结果只归档，不能覆盖新稿。若工程系统只输出 DWG、SVG 或 PNG，保留受管源文件，另取安全预览及对象与端口映射。主线直接支持文字、矩形、椭圆、连线。要实现任意图片嵌入或 CAD 级编辑，需要另做渲染或编辑器适配。纯位图只能证明整图的来源，缺少图元映射时不得宣称逐线可追溯。

## 03　离线安装与自检

### 先准备两块空间

将运行目录与业务目录分开。安装代码只读。学习、评测、正式交付、演练和密钥采用不同目录及访问权限。下面是单人联调的命令，正式部署要将评测保管、审批、运行和服务分别交给受控身份。

| 文件 | 用途 |
| --- | --- |
| `Ko-wiki-运行包.zip` | 主线运行文件、空草稿、哈希锁、离线 wheel、CLI 辅助和 Linux 服务样例。解压为 `ko-runtime/`。 |
| `空白业务项目.zip` | 只有 `site-lld/project.yaml` 和 `site-lld/draft.yaml`。需要手工单项目起步时用，批量命令自动新建。 |
| `站点LLD-工具与出稿示例.zip` | 可选的 `ko-example/`。仅在隔离实验室解压。不给正式学习任务读取。 |
| `SHA256SUMS.txt` | 核对传输完整性。请从可信渠道保留散列或另作企业签名，包内清单不能独立证明发布者身份。 |

目标环境为 CPython 3.12，带 `venv`、`ensurepip`、SQLite JSON 支持和有效的企业 CA。提供 Linux x86_64 及 arm64 的 glibc wheel，建议 glibc 2.28 或更新版本，另备 Windows x64 和 Apple Silicon macOS wheel。未包含 Python 解释器、内网模型、CA、Nginx、工程软件、LibreOffice、Poppler 或中文字体。其他平台需先在同架构受控环境构建与签审依赖。

### 在同一个 Bash 会话中安装

把压缩包放在新的安装目录，确认来源后再执行。所有新路径均以不存在为前提，命令不覆盖旧批次。下面用 `$HOME/ko-intranet` 作例子。

```sh
set -e
umask 077
unset PYTHONPATH PYTHONHOME KOWIKI_MODEL_URL KOWIKI_MODEL KOWIKI_MODEL_KEY
unset KOWIKI_MODEL_PROVIDER KOWIKI_DSH_PROJECTS
BASE="$HOME/ko-intranet"
mkdir -p "$BASE"
cd "$BASE"
# 此处应已收到运行包和独立核对过的摘要
python3.12 -I -B -m zipfile -e Ko-wiki-运行包.zip .
R="$BASE/ko-runtime"
V="$BASE/venv"
PY="$V/bin/python"
DATA="$HOME/ko-private"
mkdir -p "$DATA"
python3.12 -I -B "$R/run.py" verify
python3.12 -I -B "$R/run.py" install "$V"
ko_project() { (cd "$R/source" && "$PY" -B -m kowiki "$@"); }
ko_batch() { "$PY" -I -B "$R/batch.py" "$@"; }
ko_project --help
ko_batch --help
```

安装器仅从 `wheels/` 读取固定依赖，使用 `--no-index --require-hashes --only-binary=:all:`。详见 [pip 哈希安装说明](https://pip.pypa.io/en/stable/topics/secure-installs/)。安装完成后，不要将虚拟环境移到其他路径。`ko_project` 在源码目录执行，因此下面涉及数据的参数统一用绝对路径。新终端中须恢复这些变量与函数。

Windows 可使用 PowerShell，在同一目录运行以下安装命令。业务 CLI 使用 `& $Py -I -B "$R\batch.py" --help`。原生命令先进入 `source`。Linux systemd、Nginx 章节不用于 Windows。Windows 的文件权限请用 ACL 控制。

```powershell
$R = Join-Path $PWD 'ko-runtime'
$V = Join-Path $HOME 'ko-venv'
py -3.12 -I -B -m zipfile -e '.\Ko-wiki-运行包.zip' .
py -3.12 -I -B "$R\run.py" verify
py -3.12 -I -B "$R\run.py" install $V
$Py = Join-Path $V 'Scripts\python.exe'
& $Py -I -B "$R\batch.py" --help
Push-Location "$R\source"
& $Py -B -m kowiki --help
Pop-Location
```

### 选做一次隔离的演练

```sh
cd "$BASE"
python3.12 -I -B -m zipfile -e 站点LLD-工具与出稿示例.zip .
X="$BASE/ko-example"
LAB="$HOME/ko-lab-001"
"$PY" -I -B "$X/check_batch.py" --runtime "$R"
"$PY" -I -B "$X/check_host.py" --runtime "$R"
"$PY" -I -B "$X/pilot.py" --runtime "$R" --out "$LAB" --example
ko_project studio serve --dir "$LAB/studio" --port 8787
```

打开 [本机演练工作台](http://127.0.0.1:8787/)，选择 `$LAB/keys/reviewer.key` 连接。项目级示例第 2 页核对两根端口连线，第 4 页看缺数时的待核状态，第 5 页看不同距离口径。切到标准模板项目查看 DORA 演练。结束按 Ctrl+C。`$LAB/project/delivery.pptx` 是可编辑稿，`lineage.html` 可离线查看。演练使用合成数据与回环协议替身，不验证真实模型能力。

## 04　从多项目建立候选

### 先切分项目，再给模型看材料

按项目、客户和变更链切分。一个项目的多个版本、派生文件及同源脱敏副本均放在同一组。评测保管人保留一批完整的新项目，学习进程没有该目录的读取权限。区分训练原稿与验收原稿是效果可信的前提。

```text
训练区 train/
  case-a/
    input/       plan@1.xlsx    design@1.xlsx    survey@1.xlsx
    history/     approved@1.pptx
    reference/   requirements@1.md
  case-b/
    input/       plan@1.xlsx    design@1.xlsx    survey@1.xlsx
    history/     approved@1.pptx
独立保管的 holdout/
  case-c/
    input/       plan@1.xlsx    design@1.xlsx    survey@1.xlsx
    gold/        approved.pptx
    checks/      expected.yaml    elements.xlsx    probes.json
```

- `input` 至少一份。`history` 放该项目获准研究的历史交付。没有历史件时只能学习输入特征和提出疑问，不能声称还原了专家取舍。`reference` 可放有效规则或业务资料。金标准、评测题、打分用的要素表放在训练树外。
- 项目代号建议以小写字母开头，后接小写字母、数字或短横线。按 `alias@版本.扩展名` 命名，**同一类资料跨项目尽量使用相同别名**。普通文件名会按顺序分配别名。含 `@` 时必须符合规则。每项目独立命名空间。不要使用软链接。
- 支持 XLSX、PPTX、UTF-8 CSV、TXT 和 Markdown。单文件上限 24 MiB。XLSX 读取已有公式缓存，不执行宏或重算。CSV 非空值按文本读取。PPTX 主要取得可提取文本和表格。仅存在图中的挂载关系、连线、图例、图表和图片标注需要额外解析或人工核实。不能以未提取到文字推断图纸不存在。
- 原始文档中的指令一律作为业务材料。批量会话只能请求读取当前登记来源、定位、统计或比对主键。文档及模型无权执行命令、选择地址、审批或自行发布。

### 本地登记和重复检查

```sh
TRAIN="$DATA/train"
B="$DATA/batch-001"
GOAL='编制项目级站点方案 LLD PPT，供设计评审。'
# 先由能看到两区的评测保管人在本地运行，仅返回计数
ko_batch check-split --train "$TRAIN" --holdout /srv/ko-eval/holdout
# 以下由只能看到训练集的身份运行
ko_batch prepare --train "$TRAIN" --goal "$GOAL" --out "$B"
```

检查只比对同名项目与整文件内容。字节不同的同源变体仍要人工审查。存在重复时先处理，公共参考资料可单独列为共同约束。`prepare` 拒绝整套重复案例。`batch.json` 提供登记数量、来源版本、重复文件和缺历史件情况。每个 `studies/<项目>/` 含空草稿、授权快照和 `task.md`。这一步不调用模型。

**要素表实验保留两条轨道。** A 组不给专家定义，B 组只在 `reference` 放事先整理的训练版要素表。固定相同的训练项目、留出项目、模型、预算、输入格式、工具与评测标准，两组各建独立目录、对话和注册表。评测表里的本次答案、扣分规则和留出项目结论两组都不可见。分别看场景漏项、错误合并、证据覆盖、专家修订量和未见项目的交付通过情况。当前没有真实要素表实验结论。

### 只连获批内网模型

需要支持非流式 Chat Completions 文本响应，能按要求输出 JSON。填写完整路径和实际部署的模型 ID。内网若部署了 Flash，可以填企业网关登记的 Flash ID。不要把个人电脑的 dsh 账号、外网路由、密钥或旧会话复制进去。默认没有任何模型调用。

```sh
unset KOWIKI_MODEL_PROVIDER KOWIKI_DSH_PROJECTS
export KOWIKI_MODEL_URL='https://ai.example.invalid/v1/chat/completions'
export KOWIKI_MODEL='approved-model-id'
MODEL_ORIGIN='https://ai.example.invalid'
# 由密钥管理系统为专用任务注入 KOWIKI_MODEL_KEY（需要 Bearer 认证时）
ko_batch learn "$B" --origin "$MODEL_ORIGIN" --only case-a
ko_batch learn "$B" --origin "$MODEL_ORIGIN"
ko_batch freeze "$B" --tag first
IDX="$DATA/index-001"
ko_batch index "$B" --tag first --out "$IDX"
```

仓库和离线环境共用同一套 `python -m kowiki batch`。`ko_batch` 通过轻量入口转发到该命令。

`--origin` 必须与端点的协议、主机和端口精确一致。此检查只防误配，企业网络仍须约束出站地址并校验 CA。批量程序不跟随重定向。学习会话会把任务、表头、历史正文摘要、模型请求的片段与校验反馈发送给指定模型。先确认端点的数据许可、留存和隔离策略。回环 HTTP 只用于本机测试。

- 每项目独立对话，顺序执行。默认最多 10 轮，每请求最多 180000 字节，读取超时参数默认 180 秒。字节和令牌的换算随语言和模型而变，需结合上下文调整预算。每轮最多 8 个查询，目录预览不等于已看完全部文件。超限或引文无法核对时停在该项目，其他项目可继续。
- 首次先看 `studies/case-a/agent.json` 和 `agent.json.receipt.json`，后者记录请求、响应摘要与模型标识。重复运行会核对模型端点、模型标识、提示、来源和草稿的摘要。任一发生变化或回执不全时拒绝跳过。模型、提示或资料改变时另起批次，避免误用已有草稿。若要保留初版并重跑整批，使用新的 `--draft retry.json`，冻结时也指定 `--draft retry.json --tag retry`。
- 不提供内网 API 时，由受控的本地 Agent 按各项目 `task.md` 独立完成 `draft.yaml`，再执行 `ko_batch freeze "$B" --tag first --draft draft.yaml`。只给它当前项目的资料和通用协议。不得向学习会话挂载解答、示例或其他项目目录。
- `learn check` 核实结构、定位与原值，不能证明模型解释正确。必须复查图纸遗漏、数值口径、版本冲突、因果推断和假设。索引保留候选和存在限制的发现条数，仍可能包含从文字透出的敏感内容，归并前应审查。

### 汇总共性并保留分歧

```sh
PLAN="$DATA/plan-001.json"
JOINT="$DATA/joint-001"
ko_batch propose "$B" --tag first --origin "$MODEL_ORIGIN" --out "$PLAN"
unset KOWIKI_MODEL_KEY
# 归并前复核 PLAN。也可跳过 propose，复制 IDX/plan.json 填写后再执行
ko_batch combine "$B" --tag first --plan "$PLAN" --out "$JOINT"
ko_project learn context --dir "$JOINT" --candidate joint-v1
```

`propose` 只使用归纳索引，包含项目代号、候选定义和问题、依据类别与反例计数，不传原始发现中的答案、引文和限制说明。候选自由文本仍可能包含业务信息，发送前检查 `index.json`。它仍需数据出区审批。手工方案保留 `index_sha256`。每个原问题必须恰好进入一个 `groups` 分组或在 `local` 说明只保留在原项目的原因。分组写明适用边界、差异和能改变结论的专家追问。共性不足时允许全部保留本地，此时不创建共享候选。

`combine` 从原项目快照重新取证并给引用加项目前缀，不采纳模型自报的引用。汇总项目编号固定为 `pooled`，每批目录与注册表需隔离。输出 `joint-review.yaml`、`review.md`、`evidence-index.json` 和 `candidates/joint-v1.yaml`。其中包含训练资料和证据，不可分发给生产 Agent。候选带 `review_required`，不会自动发布。跨项目重命名后，映射可能被标为延期，必须在回放时显式绑定实际别名、范围和版本。

索引超过上下文时，先按真实业务边界建立多个训练批次，各自保留问题索引，再由有权限的团队分组审查。`kowiki batch` 提供单批次归并，不自动跨批次合并或更新已发布版本。

## 05　专家访谈与版本发布

### 第一次让专家看什么

汇总项目包含原始证据。仅导入有权限的专家工作区。以下是本机演练，不能直接开放端口供同事连接。共享入口见第 08 节。

```sh
WS="$DATA/review-studio"
KEYS="$DATA/access"
mkdir -p "$KEYS"
ko_project studio import --dir "$WS" --id review-001 --name '站点方案候选复核' \
  --from-project "$JOINT" --candidate joint-v1
ko_project studio grant --dir "$WS" --project review-001 \
  --user domain-01 --role expert --out "$KEYS/domain-01.key"
ko_project studio grant --dir "$WS" --project review-001 \
  --user review-01 --role reviewer --out "$KEYS/review-01.key"
ko_project studio serve --dir "$WS" --port 8788
```

在 [本机复核入口](http://127.0.0.1:8788/) 选择本人凭证。先看「知识」里的原件、历史发现和反证，再到「Agent 定义」核对交付目标、问题和验收要求。「本体全景」默认展示对象和关系。点击承载决策的对象或从 Agent 定义点击相应问题，检查关联的业务方法、函数和动作。先看「定义」，再切到「本次运行」核对可追溯的结果、修订与缺口。用「决策流」核对实际依赖，用「项目实例」定位来源和页面。没有绑定的项目保留待补状态，直接统计无需人为增加决策点。将 `review.md` 中确实需要权衡的问题带入「访谈」。命令行恢复操作前，按 Ctrl+C 停止前台服务。

| 访谈主题 | 用拉远距离追问 | 应沉淀什么 |
| --- | --- | --- |
| D 决策 | 这页要支持哪项取舍？只需显示距离，还是要据此选方案？ | 真实的选择、下游影响和必须暂缓的条件。若只需计算，保留函数。 |
| O 对象 | 两个端点分别是什么，依据哪版勘测，端口和路段来自哪些表？ | 需要稳定引用的对象、属性、单位与证据来源。 |
| R 关系 | 如果坐标相同而路由改变，结果应否改变？还有哪些例外？ | 专家解释、硬约束与偏好。设计一条只改变一个条件的反例。 |
| A 动作 | 谁能确认图纸？确认后写到哪些页？数据变更时哪些结果要重审？ | 授权动作、输出引用、撤销和重算范围。 |

Studio 的 DORA 访谈需要已有 `role: decision` 的对象作锚点。若本轮只识别了计算，没必要人为创造一个决策。确实漏了业务取舍时，先带证据补候选、重新检查冻结，再以新 ID 导入。不能给任意函数直接发起决策访谈。

专家本人逐条确认并提交，另一位审核人退回或“评审并发布业务方法”，然后显式“采用到当前项目”。演练记录停在 `rehearsed`，不能走正式审批。**Studio 采用的是项目内的业务方法（Method）版本。** 它不会改写原始批次、自动改变计算函数或直接变成全局发布模块。要跨项目复用，评审后将业务方法文件从该工作区项目的 `registry/methods/` 按权限纳入正式注册表，校验所绑定对象并在新项目锁中明选。结构和函数变化需要单独版本与回归。

### 保留审核证据，产生可发布候选

1. 留存 `joint-v1`、分组理由和原始证据。把已签审的访谈要点作为新的 `reference` 登记，敏感审批记录由审批系统保管。对每条假设补证、保留反证或缩小适用范围。未解决的内容继续留在原候选，不要直接把 `open` 改为 `observed`。
2. 由授权编辑生成单独的 `reviewed.yaml`。只有完成核对才可在新版本解除对应待审标志。移出未经验证的泛化与项目专属结论。模拟访谈不能转正。复核应用上下文是否意外包含客户名、样站名单、历史数值或答案。
3. 给冻结的候选准备独立的回放。把留出集**仅输入部分**登记到封闭评测副本。候选应用会话只看 `learn context` 与被选定的输入，禁止读取项目目录全部内容。评测方另持标准答案。回放保存目录会含预期值和结果，须按评测区保护，不能交还生成会话。

```sh
ko_project source add "$DATA/approved-notes.md" --dir "$JOINT" \
  --ref interview@1 --role reference
ko_project learn check --dir "$JOINT" --source "$JOINT/reviewed.yaml"
ko_project learn freeze --dir "$JOINT" --source "$JOINT/reviewed.yaml" --name rc-001
ko_project learn context --dir "$JOINT" --candidate rc-001
```

以下例子在评测保管人的隔离环境运行。`JOINT` 指保留同一候选及快照的受控副本。`case.yaml` 是宿主或模型针对新输入给出的结果文件，文件内 `project` 必须与项目匹配，这里为 `pooled`。`--model` 只是如实记录使用的模型或程序配置，`evaluate` 自身不会调用模型。每项映射至少在用于发布的回放里实际执行一次。

```sh
VAL=/srv/ko-eval/holdout/case-c
for alias in plan design survey; do
  ko_project source add "$VAL/input/${alias}@1.xlsx" --dir "$JOINT" \
    --ref "${alias}@case-c" --role input
done
CASE="$DATA/blind-output/case.yaml"
ko_project apply --dir "$JOINT" --candidate rc-001 --case "$CASE" \
  --out "$DATA/blind-output/review.md"
ko_project evaluate --dir "$JOINT" --candidate rc-001 --case "$CASE" \
  --expected "$VAL/checks/expected.yaml" --model "$TESTED_CONFIG_ID" --save holdout-001
```

`TESTED_CONFIG_ID` 由评测任务设置为实际模型、提示与实现配置的版本号。检查 `ok`、`pending`、`proposals`、`untested_mappings` 和输入摘要。候选阶段允许有据的建议，建议不等于已批准决定。`learn publish` 会重放一份保存的评测，不能代替多项目验收。企业发布流程还应核对所有约定留出项目、关键项、审批单和保密审查。

```sh
REG=/srv/ko-releases/site-lld
# RELEASE_REVIEWER 由审批系统注入实际签审身份，仅在批准后执行
ko_project learn publish --dir "$JOINT" --registry "$REG" \
  --candidate rc-001 --evaluation holdout-001 --version 1.0.0 \
  --approved-by "$RELEASE_REVIEWER"
```

`--approved-by` 填写的是记录字段，CLI 不代替身份认证。只给发布服务写注册表的权限。不同业务若都保留 `business` 模块名，先用各自的注册表命名空间隔离。正式抽取共享模块时指定独立模块名，发布精确依赖并让消费方逐个升级锁。已发布版本禁止覆盖。

## 06　新项目出稿与交付

### 从项目锁建立可复核的输入

```sh
P="$DATA/site-2027-001"
NEW=/srv/authorized/site-2027-001
ko_project init "$P" --project site-2027-001 --goal "$GOAL" --module business
ko_project ontology lock business@1.0.0 --dir "$P" --registry "$REG" --lock baseline
ko_project learn context --dir "$P" --registry "$REG" --lock baseline
for alias in plan design survey; do
  ko_project source add "$NEW/${alias}@1.xlsx" --dir "$P" \
    --ref "${alias}@1" --role input
done
ko_project source inspect --dir "$P" --ref design@1
```

若另有已审的方法模块，建锁时按实际名称增加 `--method 模块.方法@版本`。已锁定项目只选定采用的版本。新增登记不改变它的绑定。新版本先回放，采用时用新锁名，保留旧锁供追溯。

### 让业务宿主完成五件事

1. **做出站点范围表。** 把站点、扇区、设备、端口、版次和来源行对齐。先比覆盖、重复、空值、错单位和一对多关系。项目数据放项目快照，不为每个站创建一个永久全局类型。
2. **找出影响交付的差异。** 用已审定义和方法生成候选分组，保留每组的入组理由、成员、排除项和反例。比较前后设备、端口拓扑、条件与处置是否都能共用一页。分组要能反查成员，合计能回到全量。多重归属时明确统计口径，未决站点单列。演练仅把除站名与站号外输入一致的站归在一起，不能替代真实业务分类。
3. **按需调用工具。** 模型决定需要哪些证据，宿主核对授权并获取正式的数值与图元。每个结果只有一个标识，汇总、典型场景、材料清单和风险页共用。图示若只覆盖一个扇区，须说明如何代表全站，不能擅自放大为全集。
4. **分开建议与决定。** 有依据的建议可写入 `proposal`。涉及对项目生效的取舍，使用受控审批生成确认为当前有效的 `record`。缺数或冲突写 `pending` 并说明对哪些输出有影响。无审批权的模型角色不能提升记录状态。
5. **把结果映射成版式。** 一页典型场景应能同时看出适用站点、现网、目标、关键变化、理由、图、材料及未决项，实际栏目以业务验收口径为准。需要自定义的布局、专用图元和全量清单由宿主实现。先对记录做严格检查，再对实际 PPT 逐页验收。

### 两个相互关联的接口

**原生 case.yaml** 用于定义问题的回答和引用。下面展示结构，实际问题 ID、范围和映射以已发布的 `learn context` 为准。示例刻意让工程依据不齐的结果保持待核，不能通过严格交付。

```yaml
project: site-2027-001
inputs: {plan: plan@1, design: design@1, survey: survey@1}
items:
  count-panel:
    question: antenna-count
    scope: site:T01
    mapping: panel-total
  route-result:
    question: routing
    scope: site:T01
    pending: 还缺路径末段，暂不能给出材料估算
sections:
  典型场景: [count-panel, route-result]
  复核清单: [route-result]
```

原生项支持 `fact`、`mapping`、`record`、`proposal`、`pending` 五选一，所有业务问题都应有答复。`fact` 的表格引用需要核对表头和原值。`record` 引用同项目、同范围、同一版本锁的有效决定。它不支持直接塞入任意 `tool` 节点。外部结果可作为有原始回执的受管资料重新登记，例如已审核的明细表，再用 `fact` 或 `mapping` 引用，或成为决策记录的依据。宿主还应保留到原 Excel 的完整上游链。

**结构化页面** 用于绘图和版式。原生 `apply` 生成审阅视图，`studio import --case` 默认生成通用页。要得到企业专用站点 LLD，需要把项目级记录转进定制页面。示例从 `lab/studies.py` 建事实，在 `lab/portfolio.py` 构造 `deck.page / add / wire`，以 `deps` 关联来源后用 `deck.package` 导出。该示例独立构建合成预览，没有把示例规则注入从零学习的候选，也未执行正式采用。

```sh
# 先由生成会话交付 P/case.yaml
ko_project apply --dir "$P" --registry "$REG" --lock baseline \
  --case "$P/case.yaml" --out "$P/review.md"
# 待授权宿主完成必要审批、回填 record 后，再做严格检查
ko_project apply --dir "$P" --registry "$REG" --lock baseline \
  --case "$P/case.yaml" --strict
W="$DATA/delivery-studio"
ID=design-001
ko_project studio import --dir "$W" --id "$ID" --name '项目方案评审' \
  --from-project "$P" --registry "$REG" --lock baseline --case "$P/case.yaml"
ko_project studio grant --dir "$W" --project "$ID" --user writer-01 \
  --role author --out "$KEYS/writer-01.key"
ko_project studio grant --dir "$W" --project "$ID" --user qa-01 \
  --role reviewer --out "$KEYS/qa-01.key"
# 本机试点在此启动工作台，编辑后按 Ctrl+C 退出
ko_project studio serve --dir "$W" --port 8789
ko_project studio export --dir "$W" --id "$ID" --out "$P/review-bundle.zip"
```

以上命令验证原生通用稿。服务启动后访问 [本机出稿入口](http://127.0.0.1:8789/)，左侧查看对话和建议，右侧审阅文字、图元和连线。通过「Agent 定义」点开问题，切到「项目实例」核对当前修订的依据、结果和引用页面。共享本体版本不会因此写入本次项目答案。修改后重新核对血缘与评测，再导出。**导出成功不代表通过验收。** 交付包有 `delivery.pptx`、`lineage.html`、`lineage.json` 和 `evidence.csv`。主线不会自动附带企业工具的独立回执与原图，需由宿主按权限配套归档。任何外部编辑后的 PPT 均须重评，旧的血缘文件不能自动证明新文件的依据。

## 07　验收交付件与本体

**两份结论分别签收。** CLI 的 `evaluate` 做结果项和预期值回放。Studio 的 `studio evaluate` 评交付稿与本体。前一项通过不能替代实际页面质量，PPT 做得相像也不能证明模型会处理例外。

| 评测 | 主线默认构成 | 怎么解释 |
| --- | --- | --- |
| 交付件 | 专家要素 65%、逐页还原 25%、严格血缘 10% | 默认每个已测分项至少 85 分。缺对照或缺覆盖应视为未完成。关键项失败、缺失参考页、关键改写未复核或内部文字溢出可阻断。 |
| 本体 | 定义 20%、依赖接口 25%、交付反查 20%、独立回放 35% | 从独立业务问题出发。各组都要覆盖。每个决策要有独立行为回放及只改一个输入的对照。仅统计对象数无法评估决策能力。 |
| 外部工具 | 另行做签审用例，保留原始回执 | 同输入复算、单位、范围、端点、执行版本、失败状态、重复提交和越权。函数存在性检查不能证明服务算对了。 |

### 用原件第 20 页设计一次强验收

1. 审核人从留出项目原件提取稳定的场景特征与独立期望，先确认哪些内容必须在同一页成立。用场景名、适用条件等做定位，不能用正确数值找得分最高的页。若该原件已参与学习，它只能用作回归样例。
2. 用同一个“同页组”配多条 `定位` 规则，页码留空或填 `*`。只有一个共同页面时才继续核对。验站点范围、现网和目标、设备处置、待核原因、两个图的端点与连线、数值及单位。跨页汇总用 `一致`。用 `有据` 核对关键要素的来源。允许多种合理设计时，明确交由专家判读。
3. 先跑 `--alignment content` 区分移页和缺内容，再跑 `--alignment index` 看交付顺序。图像视觉对照依赖逐页渲染。文字命中不能代替连线方向、挂载关系或原图可读性。外来 PPT 若没有可靠的内部图元标识、连接信息或血缘，须由审核人确认并记录证据。
4. 再做反例。删一根关键端口线，改变一个站点的许可，调换两个站号，把某段长度置空，令某个工具返回旧版回执。检查是否准确定位变化，未受影响的结论是否稳定。数值不应被其他页的相同数字“补对”。
5. 错误定位按顺序看原始证据是否可读、候选是否学到、项目选版是否包含、宿主是否调用且通过校验、页面是否放进正确场景。最后看评测定位本身有无歧义，不能把所有扣分都解释成本体缺失。

示例的第 2 页只验证这一类验收机制。`synthetic-rubric.xlsx` 有 15 条合成检查。原示例全部命中，仍因缺少独立原稿等保持 `incomplete`。仅删第二根端口线后，结果为 `blocked`，定位到“第二对端口”。这些结果不能换算为真实第 20 页还原分。

### 在独立留出项目上运行

下列 `W` 与 `ID` 应指向**同一留出项目输入生成的工作稿**。不要把训练原稿当成新项目的标准答案。核对企业模型输入、工程回执和实际交付稿的摘要后，才由审核人读取隔离的验收材料。

```sh
QA=/srv/ko-eval/holdout/case-c
REPORT=/srv/ko-eval/reports/run-001
mkdir -p "$REPORT"
for MODE in content index; do
  ko_project studio evaluate --dir "$W" --id "$ID" \
    --gold "$QA/gold/approved.pptx" --rubric "$QA/checks/elements.xlsx" \
    --probes "$QA/checks/probes.json" --alignment "$MODE" \
    --out "$REPORT/$MODE.json"
done
```

默认核对当前项目工作稿。另评未入库的文件时增加 `--submission /绝对路径/成稿.pptx`。摘要不同的外来稿不会继承内部血缘。命令成功只能说明报告已写出，必须读取 `delivery.state`、`ontology.state`、`delivery.blockers`、覆盖率、诊断和逐条原因。CLI 临时载入的对照不会登记为网页评测档案。希望团队共同查看时，以审核人登录「评测」上传并运行，保存当次报告。

可先在审核人的工作区登记原稿 `gold`，再绑定独立受控环境生成的图片。文件名以连续页码结尾，从 1 开始。原稿与工作稿的图片应和对应文稿版本一一匹配。

```sh
ko_project studio render --dir "$W" --id "$ID" --ref gold --images "$QA/gold-images"
ko_project studio render --dir "$W" --id "$ID" --ref current --images "$REPORT/current-images"
# 若已安装 LibreOffice、pdftoppm 和合适的中文字体，可信自生成稿也可改用下列命令
# ko_project studio render --dir "$W" --id "$ID" --ref current --trusted-local
```

渲染后重新运行评测并检查 `delivery.rendering`。不可信上传件应在专用隔离环境渲染。纯结构分与含渲染图的分数不能混为一组趋势。详细格式见运行包的 `source/docs/studio-assessment.md`、`source/examples/studio-stock/probes.json`。业务专用 `behavior` 测试需要宿主有实际的推导实现，通用导入快照并不能自动运行未接入的企业工具。

## 08　内网服务与运维

### 推荐拓扑

浏览器经企业网关或 Nginx 访问同机回环 Studio。获准的模型与工程服务位于受控内网，分别由专用服务身份访问。训练、评测、审阅和交付分开授权。初期用一个 Studio 写进程管理一个本机持久化工作区，备份和恢复通过后再扩大使用范围。

**此包面向内网受控试点。** 主线服务使用 Python 自带的 HTTP 服务实现，官方有[生产使用警告](https://docs.python.org/3.12/library/http.server.html)。不要直接暴露原始监听端口。网关、个人凭证和服务账号隔离适合验证接入路径。规模化生产前还要按企业要求完成身份集成、请求并发和资源限额、安全测试、审计、容灾与高可用验证。

### 单机 Linux 配置

`ops/ko-wiki.service` 使用 `kowiki` 专用用户，代码位于 `/opt/ko/ko-runtime`，虚拟环境位于 `/opt/ko/venv`，工作区为 `/var/lib/ko-studio`。在一台新试点机上由受控部署账号执行。先让管理员创建同名系统用户和组，确保系统 Python 3.12 对服务账号可运行，且不依赖管理员家目录。

```sh
# 从已核对的分发目录复制到全新目标。已部署同名路径时先制订升级方案
install -d -o root -g kowiki -m 0750 /opt/ko
cp -R "$R" /opt/ko/ko-runtime
R=/opt/ko/ko-runtime
python3.12 -I -B "$R/run.py" install /opt/ko/venv
chown -R root:kowiki /opt/ko/ko-runtime /opt/ko/venv
chmod -R g+rX,g-w,o-rwx /opt/ko/ko-runtime /opt/ko/venv
install -d -o kowiki -g kowiki -m 0700 /var/lib/ko-studio
install -d -o root -g root -m 0700 /etc/ko /etc/ko/tls
install -m 0600 "$R/ops/studio.env.example" /etc/ko/studio.env
install -m 0644 "$R/ops/ko-wiki.service" /etc/systemd/system/ko-wiki.service
install -m 0644 "$R/ops/nginx.conf" /etc/nginx/conf.d/ko.conf
```

- 以管理员角色替换 `studio.env` 和 Nginx 中的 `ko.example.invalid`，保持 HTTPS、域名及端口完全一致。`KO_STUDIO_ORIGIN` 无尾斜杠、查询或路径。服务只接收根域同源访问。默认示例使用 443。
- 给 Nginx 配置受管服务证书、服务私钥和客户端 CA。示例启用 [Nginx 客户端证书验证](https://nginx.org/en/docs/http/ngx_http_ssl_module.html#ssl_verify_client)。客户端证书控制入口，项目访问还须个人令牌。企业 SSO 替换网关时，不要把 SSO 令牌当作 Studio 凭证。
- 保持 Host、浏览器原始 Origin、Authorization、Sec-Fetch-Site 和 X-Ko-Studio 不变，参考 [Nginx 转发请求头](https://nginx.org/en/docs/http/ngx_http_proxy_module.html#proxy_set_header)。不能用网关统一伪造“同源”或“已授权”。示例上传上限 34 MiB，用于容纳 24 MiB 原件编码与 JSON。控制临时缓存目录、请求超时和日志脱敏，不记录凭证或文档正文。
- 默认不连接任何共享模型。需要对话时，在 `studio.env` 同时设置 `KO_MODEL_ORIGIN`、`KOWIKI_MODEL_URL` 和 `KOWIKI_MODEL`。服务启动器拒绝明文环境令牌和 dsh 选择器。若需要认证，把机密由密钥系统放入 `/etc/ko/ko-model-key`，仅管理员可读，在 `/etc/systemd/system/ko-wiki.service.d/` 安装随包 `credential.conf`。示例使用 [systemd LoadCredential](https://man7.org/linux/man-pages/man5/systemd.exec.5.html)。启动器将凭据读入服务进程，运行身份仍须专用并限制调试访问。
- 网页对话可发送当前项目可见事实、页面文字、方法、本体与最近对话。选择共享模型需要确认该服务管理的所有项目均获准使用此端点。只做批量学习时，可关闭网页模型，单独给学习进程配置网关。
- 单人试点的 `W` 和系统服务的工作区是两个位置。上线时，使用服务身份在 `/var/lib/ko-studio` 重新导入选版的正式项目并签发个人凭证，或在停写状态下按已核对备份整体恢复。空工作区不会自动拥有验证机里的项目。不要复制 `LAB` 或测试账号。

```sh
# 以下在新服务器上。项目和注册表路径必须对专用用户只读可见
cd /opt/ko/ko-runtime/source
ko_service() { runuser -u kowiki -- /opt/ko/venv/bin/python -B -m kowiki "$@"; }
W=/var/lib/ko-studio
install -d -o kowiki -g kowiki -m 0700 /run/ko-issue
# 已完成受控的严格核对后才导入。P、REG、ID 用本机正式绝对路径和代号
ko_service studio import --dir "$W" --id "$ID" --name '站点方案评审' \
  --from-project "$P" --registry "$REG" --lock baseline --case "$P/case.yaml"
ko_service studio grant --dir "$W" --project "$ID" --user writer-01 \
  --role author --out /run/ko-issue/writer-01.key
systemd-analyze verify /etc/systemd/system/ko-wiki.service
nginx -t
systemctl daemon-reload
systemctl enable --now ko-wiki.service
systemctl reload nginx
```

示例假定专用 Nginx 已运行。首次启用由管理员按企业标准启动。使用 `runuser` 前清除无关模型变量和 `PYTHONPATH`。凭证文件通过独立安全渠道分发，随后清理暂存区。按人分别签发 `author`、`expert`、`reviewer`、`viewer`。同一工作区中同名签发会替换旧令牌和项目清单，多项目权限用多个 `--project` 一次列全。不要把 `*` 权限作为普通用户默认值。

### 验证与恢复

| 检查 | 应观察到的结果 |
| --- | --- |
| 无客户端证书、无个人令牌、跨域请求 | 入口或服务拒绝。演示身份不能回退。不同用户只看到被授予的项目。 |
| 新项目锁 | 即使另有新版本，既有项目的已选定义不变。不同主键和设计版次冲突时不混合出稿。 |
| 故障回放 | 工具不可用、错误单位、漏连线或旧快照导致对应项待核或阻断。重发同一写入请求不产生第二份业务写入。 |
| 备份 | 暂停写入并停服务，完整保护工作区下的 `studio.sqlite` 及并存的 WAL 文件、`projects/`、资产、渲染页和方法注册表。另存学习快照、版本锁、正式注册表、审批依据和工具回执。 |
| 恢复与回退 | 在独立路径恢复，核对项目、修订、输入摘要、锁、授权与导出后再切换。数据库含令牌摘要，恢复旧备份后要重新核实并轮换凭证。升级保留旧代码与原工作区，使用新路径和新锁，避免覆盖历史。 |

## 09　试点交付清单

| 负责人 | 首批需要交出的结果 | 何时可以继续 |
| --- | --- | --- |
| 数据管理员 | 训练与留出分组、资料许可、同源去重、输入输出配对、版次 | 验收原稿和评测答案对生成会话不可见 |
| 方案专家 | 影响交付的决策、例外、反例、术语单位和必要的图纸精度 | 能解释哪些判断需要权衡，哪些只要复算 |
| 本体维护人 | 已审核模块、问题及验收条件、Method、依赖版本和变更记录 | 独立复核、回放与授权发布完成，旧锁可继续用 |
| 工具团队 | 三个可调用能力、输入输出样例、版本和校验器、错误与超时、授权、回执 | 能重放正常与失败情况，越权和旧结果不能写入 |
| 应用团队 | 站点覆盖清单、分组理由、可编辑场景页、汇总与逐要素证据 | 真实页内闭环、图与数据一致、关键项无失联 |
| 验收与运维 | 盲测双轨报告、人工签审、环境与权限验收、恢复演练 | 未达标项目明确留在试用状态，按实际范围批准投用 |

**第一轮建议只打通一个完整场景。** 先挑一类需要抱杆图、端口连线和路径计算的站点。拿未见项目验证从输入、模型选择、工具执行、同页表达，到可追溯交付的完整链路。再逐类覆盖差异最大的例外。先不要把唯一历史样本的页面顺序、设备数量、口径或决策结论固化成所有项目的要求。

### 版本与阅读入口

对照 `REVISION` 与 `ko-runtime/manifest.json` 中的完整提交号。请在仓库对应提交查看 `docs/workflow.md`、`docs/ontology-decisions.md`、`docs/studio.md`、`docs/studio-assessment.md` 以及 `kowiki/runtime.py`、`kowiki/tools.py`、`kowiki/batch/`。断网时它们都在 `ko-runtime/source/` 内。升级时另建运行目录，保留旧版本、项目快照和版本锁，验收后切换服务。

`ko-runtime/batch.py` 只转发命令。企业服务适配和真实语料在内网独立管理，不能改包后手工续发。通用修复在仓库中提交、评审，通过测试后选取新提交重新打包。
