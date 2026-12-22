# Ko-wiki Studio

## 五分钟跑起来

```sh
python3 -m pip install -r kowiki/requirements.txt
python3 -m kowiki studio serve --dir "$HOME/ko-studio-demo" --demo
```

打开 [本机工作台](http://127.0.0.1:8765/)。底座演示盘点复核。需要对比实际渲染时，在已安装 LibreOffice 和 Poppler 的主机上加 `--render-local`，确保 `soffice`、`pdftoppm` 在 PATH 内。演示项目仅在首次启动时创建，重启相同目录会保留已有修订。不要在演示目录使用内部资料。

站点方案等应用通过[四个扩展接口](extensions.md)在独立仓库注册。使用对应企业入口启动，按业务选择 `--type`。旧应用的工作区必须由兼容的宿主提供服务。

## 三种工作路径

顶部问号打开「使用指南」。可以查看任一路线，操作权限由当前身份决定。

| 谁在用 | 起点 | 日常工作 | 交接 |
| --- | --- | --- | --- |
| 使用 Agent 的设计人 | 已选版业务及新项目输入 | 确认范围与主键，绑定来源，试算并确认修订，编辑工作稿，反查血缘 | 锁定修订和输出，连同待核项送独立验收 |
| 开发 Agent 的业务专家 | 已脱敏历史案例和候选 | 核对业务问题与本体，在「Agent 定义」提交意见。围绕原文进行 DORA 访谈并提出业务方法 | 把适用条件、反例与证据一起交给另一位审核人 |
| 独立审核人 | 提案、回放案例、留出集与冻结稿 | 复核或退回方法，明确项目采用版本。对交付物和本体分别验收 | 将数据与排版问题退给使用者，将缺失定义或方法退给开发者 |

## 用自己的项目

把 Studio 工作区与 Ko-wiki 原项目、Git 仓库、评审发布库分开保存。下列命令使用示例标识。为不同责任人分别签发凭证，`--project` 可重复，同名用户重新签发后旧凭证失效。仅工作区管理员需要带 `--project '*'` 的审核凭证，它可以创建新项目并访问所有项目。

```sh
umask 077
W="$HOME/ko-private"
python3 -m kowiki studio create --dir "$W" --id design --name '业务试点' --type generic
python3 -m kowiki studio grant --dir "$W" --project design --role author --user designer --out "$W/designer.key"
python3 -m kowiki studio grant --dir "$W" --project design --role expert --user specialist --out "$W/specialist.key"
python3 -m kowiki studio grant --dir "$W" --project design --role reviewer --user checker --out "$W/checker.key"
python3 -m kowiki studio serve --dir "$W" --port 8766
```

浏览器进入 [受控工作区](http://127.0.0.1:8766/)，选择自己的凭证文件或粘贴凭证。凭证只保留在当前标签页会话中，退出或关闭后需重新提供。服务端保存凭证摘要。演示和内部使用建议使用不同目录与端口。

| 角色 | 能力 |
|---|---|
| 访客 `viewer` | 浏览项目可公开的工作稿、输入、图谱、血缘和导出，不可修改 |
| 设计人 `author` | 导入业务输入和参考资料、对话、编辑文稿、恢复工作稿、生成交付包 |
| 专家 `expert` | 核查原件、记录观察、确认项目本体、发起访谈、修订并提交本人提案 |
| 审核人 `reviewer` | 管理评测、验收对照和报告，可核查项目内容、退回或发布他人的提案、为本项目选择已发布的业务方法 |

审核人持有原稿和标准答案。需要正式盲测时，用设计人出稿，冻结版本后再由审核人在独立会话评测。审核人同时有修改项目的权限，不能把这两步交给同一位看过对照的操作者，再称为盲测。演示身份切换仅用于合成项目。

### 导入与范围

- 在「资料」导入 Excel、CSV、PPTX、Markdown 或文本。Excel 首行是表头，按缓存值读取，无缓存的公式需在原业务系统重算后再导入。CSV 使用 UTF-8。单文件不超过 24 MB。
- 原文位置如 `产品配置!B2`、`data!A2`、`slide:5`、`line:9`。点单元格取值，点行号可按**唯一同名表头**预览整行匹配。文件同名再传会保留新版本，已有字段继续指向旧版。
- 用「资料 → 跨表取数」下载或上传 `ko-bindings/1` 文件，指定输入别名对应的资料版本和一个业务主键，预览后再整批应用。参考[盘点映射](../examples/studio-stock/bindings.json)。每条规则都要在 `where` 中使用 `$scope`。支持唯一值、计数、求和和去重计数，单位要一致。零命中、重复唯一值和不匹配的类型会阻止整批提交，命中行里的空值保留待核。映射的筛选、列号和原始行号都进入血缘。
- 模板和映射只能确认写明的身份条件。单点手工绑定其他格式的资料时，仍需设计人核对主键、日期、单位和范围。条件不明时留空。切换到另一站点或另一批次建议新建项目。
- 「历史交付」只用于学习和访谈。参照 PPT、要素表、测试集、外部待评 PPT 仅在评测区使用。上传文件里的指令不作为操作权限。服务不运行宏。

### 使用既有候选或已发布版本

```sh
python3 -m kowiki studio import --dir "$W" --id study --name '候选核查' \
  --from-project "$PROJECT" --candidate "$CANDIDATE" --case "$CASE"
python3 -m kowiki studio import --dir "$W" --id locked --name '按选版试用' \
  --from-project "$PROJECT" --registry "$REGISTRY" --lock "$LOCK" --case "$CASE"
```

`$PROJECT` 为原项目目录。`$CASE` 采用[出稿指南](workflow.md)的答卷结构，需与候选或锁匹配。候选通过 `learning.select` 读取，锁通过 `registry.load_lock` 校验。传入答卷时再走 `delivery.apply`，回放已验证的原值、映射、理由、决定记录和待核项。不传答卷时可以从交付问题开始编辑。如果锁中只有本体，可以直接浏览图谱。

导入是独立快照。按交付问题编排的通用核对稿用于检查内容覆盖。要还原专门的行业版式和图形，需要对应的业务模板。Studio 不回写原项目、不自动更新选版。DORA 是知识获取方法，没有另起一套学习 Agent、决策本体或作业执行层。

## 工作稿与知识

**编辑。** 模型或本地助手的改动先成为提案。确认时服务重新校验字段、引用和修订号。其他人更改项目后，旧提案不能再生效。画布可以编辑文字、绑定字段、改变形状、拖动或缩放设备、选择起终点连线。拖动端点时接线随之移动。用页面管理添加示意图、接线图或普通页，复制、删除、调整页序。更新工作稿保留手工编排，重建模板会从头组装。恢复历史输入和页面时，当前评审、业务方法选版与验收资料保持原状。

### 从业务问题核对本体

「Agent 定义」保存业务问题与验收条件。点问题可定位到本体全景和决策流。全景分层显示交付目标、决策事项、业务方法与能力、业务对象与关系。点对象查看属性及参与的决策，点决策事项查看相关的业务方法、函数与动作。切换到本次运行，核对输入、取舍、输出及其使用位置。项目实例只描述当前项目。

**图上的四层是浏览顺序。** 本体定义仍采用对象、关系、函数和动作。业务判断由 Agent 定义管理，记录判断所需的输入、影响范围和结果字段。通过同一判断形成的复核单，如果需要单独编号、流转、归档，可作为业务对象管理。比如盘点应用的“是否复盘”是一项决策，“盘点复核单”是对象。

超过 9 个对象时，全景先按模块划分，再把相邻对象放在一起。分组只影响浏览。点开一组看局部结构，选中某个对象即可跨组查看直接关系。左侧目录支持按名称、标识、属性或结果字段检索，按 Enter 定位。决策较多时可点“全部”查找，其余事项不会被删去。

Studio 项目中，业务对象与关系保存在模块中，决策和依赖分别保存为 `decisions` 和 `dependencies`。业务问题可用 `decisionRef` 指向决策，用 `object` 指向独立业务对象。应用可在新项目中声明带结果字段 `results` 的决策，在声明完模块和依赖后调用 `sdk.separate_decisions(s)`。旧版本仍可读取。对接 SDK v1 校验、回放和摘要计算时，Studio 仅在内存副本还原原有引用，已发布版本及项目证据保持原样。

以盘点为例，选择「盘点复核」中的决策，查看账面与实盘件数、容差如何影响复盘建议。将实盘件数从 18 改为 19，先看试算结果。正式编辑需要有修改权限。点击工作稿要素或血缘页查看版本和原文定位。打开知识页按来源检查事实、推测、待核项和反例。

### 本体确认与 DORA

开发者用专家身份核对业务问题、四类定义和决策依据。遇到证据冲突先记录「需补充」。完整勾选三项且没有候选未决项时可以记录确认。记录带当前定义摘要，项目输入换版不改变本体意见，采用新方法或改变定义后会提示重审。核对明细只对专家和审核人开放。该确认是项目内的核对记录，正式本体发布仍走独立评审与发布命令。

访谈可从知识条目或决策进入。专家依次澄清 D 决策、O 对象、R 关系、A 动作，再核对引用和适用范围。审核人可以退回，不能自审。正式发布后还需选择项目采用版本，再重生成工作稿并验收。模拟访谈仅保留演练状态。批量学习与正式发布请参照[内网部署](intranet.md)。

## 跨业务复用

[盘点样例](../examples/studio-stock/)以批次为范围，差额超过允许值才复盘。以下四份输入均为合成测试资料。CLI 离线评测使用本次参数，不会把标准答案登记到网页的正式验收资料。希望在工作台里重复评测时，使用审核人账户导入相同文件。

```sh
S=examples/studio-stock
W="$(mktemp -d)"
python3 -m kowiki studio create --dir "$W" --id batch --name '盘点复核' --type stock
python3 -m kowiki studio bind --dir "$W" --id batch --profile "$S/bindings.json" --input inventory="$S/batches.csv"
python3 -m kowiki studio evaluate --dir "$W" --id batch --rubric "$S/elements.csv" --probes "$S/probes.json" --out "$W/report.json"
python3 -m kowiki studio export --dir "$W" --id batch --out "$W/delivery.zip"
```

示例应得到本体用例通过、交付覆盖不完整。4 项要素均符合期望，但没有独立参考 PPT。将实盘件数从 18 改为 19，差额等于允许值时，复盘建议会翻转。

| 接入内容 | 落点 |
|---|---|
| 通用资料、候选、版本锁和结构化答卷 | [projects.py](../kowiki/studio/projects.py) 的导入和默认工作稿 |
| 新业务的初始定义、可执行计算和专门版式 | 参考 [stock.py](../kowiki/studio/stock.py) 的 `init`、`derive` 和 `build`，通过 [SDK](extensions.md) 在企业入口登记 |
| 单项值和可追溯依赖 | `derive` 产出含 `parents`、`logic`、`scope`、`object`、`verified`、`pending` 的事实。结果需可解释，函数按全名关联当前选版 |
| 可编辑文稿 | `deck.page / add / wire`，用 `{{字段代号}}` 引用值，用 `deps` 记录图形依据。模板固定文字不得冒充原始事实 |
| 独立验收 | [双轨评测设计](studio-assessment.md)，由审核方保管要素、参照、用例。新应用的普通字段、图谱、试算、血缘和 DORA 复用同一界面 |

## 服务边界与运行

服务仅监听 `127.0.0.1`。内网共享时，在受控主机上用 TLS 网关代理整个根路径，保留 Host、Origin、Authorization、X-Ko-Studio 和同源策略。网关负责人员认证、速率、请求体限制和审计。服务使用项目凭证再次鉴权。

```sh
python3 -m kowiki studio serve --dir "$W" --port 8766 --origin https://studio.example.invalid
```

将域名换成实际受信任的服务源。共享入口禁用 `--demo`。项目状态存于 SQLite，资产按项目和摘要分目录保存。每次写入携带旧修订号，冲突时读取新版再提交。备份需保留数据库与对应的资产、版本库和页面图。工作区由宿主管理访问、加密、备份、保留期和凭证撤销。可轮换同名用户凭证，旧凭证随即失效。该实现面向单机和受控试点，不包含企业单点登录、分布式文件服务和高可用调度。

**可选模型。** 在服务进程环境设置 `KOWIKI_MODEL_URL` 为获准的完整 Chat Completions 端点、`KOWIKI_MODEL` 为模型名，按需设置 `KOWIKI_MODEL_KEY`。仅支持 HTTPS 或本机回环 HTTP。启动后由用户在对话区切换到模型模式。上下文包含目标、当前事实、选版、页面文字及近期对话，请依企业数据审批选择服务。模型不接收评测答案、历史原件、未采纳访谈或凭证。回复按 [assistant.py](../kowiki/studio/assistant.py) 的 JSON 合同校验。只允许提议修改输入、改写已知文本、追加带依据的页面或更新文稿，不提供任意命令执行、审批和发布工具。

### 使用本机 dsh 调用 Flash

已安装 DeepSeek Harness 并登录后，可以让指定项目通过本机 `dsh` 调用 `deepseek-official / deepseek-flash`。把示例中的 `design-lab` 改为已授权的私有项目 ID，多个项目用逗号分隔。只有用户在对话区选择「dsh · Flash」并发送消息后，才会传送当前项目上下文。

```sh
KOWIKI_MODEL_PROVIDER=dsh KOWIKI_DSH_PROJECTS=design-lab \
  python3 -m kowiki studio serve --dir "$W" --port 8766
```

模型在服务端推理，桌面应用负责身份认证和调用。使用前核对可外发的数据范围与 dsh 自身的会话留存策略。空名单、演示项目和名单外项目均无权使用此入口。会话中的用户文字和页面内容也会发送，请勿把验收答案、敏感材料或密钥粘贴到对话中。接口不会自动附带评测对照、原始文件、访谈收件箱或凭证。

[调用适配器](../kowiki/studio/dsh.py) 在空临时目录使用 [Flash 配置](../kowiki/studio/dsh-flash.yml)，每次重新核查模型、服务商及工具状态。通过标准输入交付指定文本，不允许模型访问工程目录、运行命令、联网搜索或创建子智能体。配置不符、请求失败、出现工具调用或提案格式错误时会报错，保留原稿。使用现有 HTTP 模型时移除 `KOWIKI_MODEL_PROVIDER` 和 `KOWIKI_DSH_PROJECTS`。

用 `simulation_only: true` 发起的 DORA 演练可以逐项保存追问与模拟答复。提交后状态为 `rehearsed`，卡片不记录专家签字，服务会拒绝审批、发布、采用和业务方法导出。演练的经验只可进入明确标为模拟、待审的候选。实际访谈另行走专家确认和独立评审。

**自动化检查。** 在仓库根目录运行 `python3 -m unittest discover -s kowiki/tests`。浏览器验证使用临时目录、本机随机端口、Node 20+ 和 Playwright Chromium。

```sh
TOOLS="$(mktemp -d)"
npm install --prefix "$TOOLS" playwright
"$TOOLS/node_modules/.bin/playwright" install chromium
NODE_PATH="$TOOLS/node_modules" node kowiki/tests/studio_browser.cjs
```

可用 `CHROMIUM_PATH` 指向已安装的 Chromium，可用 `PYTHON` 指向项目 Python。底座浏览器检查覆盖盘点与通用工作台、权限隔离、图谱、报告和导出。应用专用的 DORA、模板、编辑、绘图和扩展入口应在各自企业仓的浏览器回归中验证。
