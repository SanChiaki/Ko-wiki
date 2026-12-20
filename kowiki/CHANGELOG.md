# 规约和工具的变更记录

这里记的是 Ko-wiki 本身（规则、手册、本体模板、工具）的改动。知识库的操作日志在知识库目录的 `log.md` 里。

## [2026-12-20] 离线本体浏览器

- `ontology view` 从候选或版本锁导出一个只读页面。显式选择项目或回放，可追溯依据、判断、动作和交付去向。
- [电源线示例](../docs/ontology-view.md) 支持修订对比和三个合成条件。支持为访谈产生的决策对象和函数保留可选的中文显示名。

## [2026-12-20] 从历史交付开始的项目工具

- 新增空项目、项目资料、候选学习、组合交付与独立回放。候选和已发布版本分开选择。参见[应用指南](../docs/workflow.md)。
- 保留对象、链接、函数、动作和项目中的决策修订。计算接口区分可用量与实际选用量。经验可直接用文字沉淀。
- DORA 仅用于知识获取。移除旧双文件、作业排序、迁移命令和旧记录状态。Wiki 移至 `kowiki/wiki/`，命令使用 `python3 -m kowiki wiki` 前缀，标准模板内容不变。
- 以下条目记录历史行为，请以本版使用说明为准。

## [2026-12-20] 业务决策对象与独立发布

- 新项目的 DORA 合并生成四类本体定义和自然语言 Method 提案。稳定条目标识、适用范围、证据和专家改判可追溯，项目约束留在项目中。
- `ontology` 支持模块和 Method 独立发布、创建版本锁、比较复用候选和从交付目标反查决策。全局 Wiki 标准本体和自动升级逻辑保持原样。
- `decision` 支持草稿、严格检查、查证、影响分析和交付数据导出。宿主通过 Python 接口确认、撤销或执行受控操作。
- `dora migrate` 默认只读。保留旧双文件导出与旧记录检查，增加 `dora check --strict`。详见[项目决策指南](../docs/ontology-decisions.md)。

## [2026-12-19] protocol | 本体只留四样，决策搬到作业层

- 应人的要求，和 Palantir 的本体对齐：项目的本体 `dora/ontology.yaml` 只有四样，所有 Agent 共用：`objects` 对象类型（原来的 `classes`）、`links` 链接类型（新增）、`actions` 动作类型、`functions` 函数。决策移出本体，放进上面的作业层 `dora/jobs.yaml`，只引用本体。这改掉了 12-17 的“决策是本体里的一类节点”。
- `dora merge` 写两份草稿：`ontology.draft.yaml` 和 `jobs.draft.yaml`。卡片的硬约束和计算合并成带编号的函数（`F1`…，`kind` 为 `check` 或 `calculation`）；偏好留在决策里；每个动作变成一个动作类型，写明 `edits`、`creates`、`outputs`、`criteria`（执行前必须通过的函数，相当于 Palantir 的提交条件）和 `used_by`。决策按五问写：`what`（问题、完成标准、候选动作）、`why`（总原则、目标）、`who`（要说服谁）、`where`（读哪些属性、用哪些计算函数）、`how`（底线、偏好、什么情况选哪个、参考案例）。作业层的 `principles` 是很多决策共用的总原则，由人批准后维护。
- 决策卡新增可选字段：`principle`、`goal`、`persuade`、`examples`、`links`，动作的 `id`（动作类型的名字）和 `requires`（执行前必须满足的关系）。老卡片不用改也能合并。
- 新增作业记录 `dora/records/<项目>.yaml`：每个站跑一次决策的结果，写明选了什么、`assumed` 还是 `settled`、谁拍的板、依赖哪些别的记录。`dora check` 检查它们，并列出待确认的记录和以假定为前提的结果。新增模板 `record-template.yaml` 和例子 `example-records.yaml`。
- `dora check` 新增 `ontology-old-format`、`ontology-link`、`job-gap`、`card-action-id`、`card-requires` 和 `record-*` 一组检查；缺口现在也包括链接类型和总原则。合并报告新增“项目级的函数”，提醒一线和客户敲定的事不该进本体。
- 旧格式（`classes`、`rules`、`decisions` 都在 `ontology.yaml`）和更早的 `knowledge.yaml` 仍然读得到，下一次 `merge` 写出新格式。例子改成 `example-ontology.yaml` 加 `example-jobs.yaml`。`protocols/interview.md`、skill `kowiki-interview`、`kowiki/AGENTS.md` 和 README 相应改写。知识库的标准本体没有改。

## [2026-12-17] protocol | 动作写精确：改了什么、加了什么

- 决策卡的动作新增 `adds`（给现场新增了哪一类东西）和 `only_outputs`（只出结果，不改也不加）。加上已有的 `edits`，每个动作都能说清它动了什么。`equipment` 保留，只用于“用到但不留在现场”的设备。
- 本体的类可以写 `is_a`（比如热交换器 `is_a: 设备`），子类继承父类的属性。
- `dora merge` 多查四样：上游动作新增的东西，下游读它这一类或父类的属性时，上游排在前面，并写明下游要把它算进去；推出的先后和卡片写的 `depends_on` 相反时不改顺序，列为“回头改”请人确认；下游要用的结果上游没有动作写出来；还有哪些动作只有文字。
- `dora check` 新增 `card-action-effect`（`only_outputs` 和 `edits`、`adds` 同时写）和 `ontology-is-a`（`is_a` 指向不存在的类）。
- 新增第二张例子卡 `kowiki/dora/example-power-check.yaml`（电源容量够不够），和机柜那张配成一对；`example-ontology.yaml` 由两张卡合并而成。`protocols/interview.md` 相应补充，访谈时多问“现场多了什么东西”“它算哪一类”。

## [2026-12-17] protocol | 一个本体，决策是其中一类节点

- 应人的要求，不再区分知识本体和决策本体。项目只有一个本体 `dora/ontology.yaml`，里面有三类节点：类（`classes`）、规则（`rules`）、决策（`decisions`）。决策节点连着它读的类和属性、依据的规则和它的动作。决策卡是决策节点给专家看和改的样子。
- `dora merge` 的草稿改了结构：已批准本体里的 `classes` 原样带过来；卡片的关系合并成带编号的 `rules`，属性写成“类.属性”；每个决策带 `objects`（角色和它的类）、`reads`、`rules`、`actions`。草稿里不再有单独的 `objects`、`relations`、`knowledge_used_by`。
- 决策卡的动作新增可选字段 `edits`，写它改了哪个“对象.属性”。`merge` 据此推出决策先后：上游的动作改了下游要读的属性，上游排在前面；卡片 `depends_on` 里没写的会在报告里单独列出。原来的文字描述（`do`、`writes`）照旧可用。
- `dora/knowledge.yaml` 不再使用。工具仍然读得到它，下次 `merge` 把里面的类并进草稿，批准后可以删掉。检查项的代号 `knowledge-gap` 改名为 `ontology-gap`，新增 `ontology-legacy`。
- 例子 `kowiki/dora/example-knowledge.yaml` 换成 `kowiki/dora/example-ontology.yaml`。`protocols/interview.md`、skill `kowiki-interview`、`kowiki/AGENTS.md` 和 README 相应改写。知识库的标准本体没有改。

## [2026-12-06] protocol | 图片和大文件

- 应人的要求，`protocols/ingest.md` 新增“图片和大文件”一节：页面用图压缩成 webp 或 jpg（每张 500 KB 以内）存进 `raw/assets/`，用相对路径引用，网上的图下载到本地不留外链；大文件（单个超过 20 MB 的高清原图、扫描 PDF、音视频）放进 `raw/large/`，不进 git，摘要页写明原件位置，可选 Git LFS；图里的要点、数字和结论必须写成正文文字，图只当证据。
- `raw/assets/` 是 agent 唯一可以往 `raw/` 里写的地方，只能新增。`kowiki/AGENTS.md` 和 `raw/README.md` 相应写明。
- 知识库模板新增 `.gitignore`，忽略 `raw/large/`。已有的知识库需要自己加这一行。
- `lint` 新增四项提示：`image-external`（外链图片）、`image-missing`（图片文件不存在）、`image-no-text`（图片没有说明文字）、`file-large`（图片超过 500 KB 或文件超过 20 MB，`raw/large/` 不查）。`![[图片.webp]]` 这样的嵌入不再被当成指向笔记的链接。
- README 新增“知识库存在哪里”：建议单独的私有 git 仓库，不要和网盘同步混用。本体没有改。

## [2026-12-01] protocol | DORA 专家访谈

- 应人的要求，新增手册 `protocols/interview.md` 和 skill `kowiki-interview`：按 DORA（决策、对象、关系、动作）访谈专家。两种方式合用：agent 先根据文档和历史方案起草一张“猜测”决策卡，专家逐条标对、错、补；草稿没覆盖的地方由 agent 一问一答地问。一次一个决策点、30 分钟以内，问真实案例、例外、规则层级和出处，收尾必须逐条确认。
- 新增 `kowiki/dora/`：决策卡模板、一张完整例子（原站机柜能否利旧）和它引用的知识本体例子。
- 新增 `python3 -m kowiki dora check|merge`：检查卡片，按每条的依据和专家结论自动做双源校验分类（两边一致、只有专家说、只有文档写、两边冲突）；把已确认的卡片合并成决策本体草稿，同名或别名相同的对象并成一个，名字相近、属性重合、层级或单位冲突的列给人判断。人批准后草稿才成为 `dora/ontology.yaml`。
- 知识本体和决策本体分开：知识本体 `dora/knowledge.yaml` 只写类和属性，决策卡用 `class`、`properties`、`equipment` 引用它，不重新定义。`dora` 工具做三项体检：卡片引用了知识本体里没有的类或属性（知识缺口，提议补进去）；知识本体里没被任何决策用到的类；两张卡对同一属性有不同的硬约束、适用条件却一样。卡片的 `depends_on` 记录决策之间的上下游，`merge` 据此排出决策顺序。
- 决策卡和决策本体放在做决策的项目里（默认 `dora/`），不进全局知识库；访谈记录脱敏后照常按 ingest 学进来。知识库的标准本体没有改。
- `kowiki/AGENTS.md` 的操作表和工具列表各加了一行。

## [2026-12-01] tool | 观测页 dashboard

- 应人的要求，新增 `python3 -m kowiki dashboard`：从知识库文件生成单文件网页 `derived/dashboard.html`，展示三层本体和 wiki 的增长、本体地图、关系词典、知识图谱、跨域同构矩阵、规则与提案、体检结果。页面不联网。
- `index` 运行时顺带重新生成观测页，所以页面随 wiki 自动更新，不用单独运行 `dashboard`。
- 增长数据存在 `derived/history.jsonl`，每天一个快照；`index` 运行时顺带记一笔，`dashboard --from-git` 可以从知识库的 git 历史补出过去的快照。
- `kowiki/AGENTS.md` 的工具列表和 `derived/` 说明各加了一行，本体没有改。

## [2026-11-29] ontology | 新增关系 about（涉及）

- 人批准了提案 `proposals/about.md`，按其内容在 `schema/ontology.yaml` 加入关系 `about`：定义域证据、决策，值域实体。
- 测试夹具里的本体同步修改。没有新增规则或定义类。

## [2026-11-29] schema | 向 LLM Wiki 理念对齐

- 应人的要求重写了 `AGENTS.md`、`README.md` 和 ingest、query、lint 三份手册：wiki 是 agent 维护、给人读的文章；ingest 以更新已有页面为主；query 先读索引、好回答存回 wiki；lint 增加矛盾、过时、缺页、空白等检查。
- 本体新增顶层类型 `synthesis`（综述），用于总览、对比和存回的问答。这是对冻结列表的修改，由人在 PR 中审批。
- `lint` 把正文链接也算作连接；综述页以正文链接作为出处。

## [2026-11-29] schema | 增加资料评估机制

- 应人的要求再次对照 LLM Wiki 原文。原文把选资料交给人，ingest 时 agent 要先和人讨论要点，人可以全程参与，也可以批量放手。此前的手册只有一句“把要点说给人听”，没有评估，也没有区分这两种模式。
- `protocols/ingest.md` 增加评估（五个问题、可信度、录入档位）、讨论和收尾复核三步，以及逐份、批量两种模式。
- 本体里 `source` 类型新增必填字段 `credibility` 和 `verdict`，由 `validate` 检查。这是对本体的修改，由人在 PR 中审批。
- `lint` 新增 `weak-source`；索引里每个页面标出依据几份资料，资料摘要页标出可信度。

## [2026-11-29] schema | 目录结构改造：一个 kowiki 文件夹，知识库全局一份

- 应人的要求改造目录，方便和其他项目结合使用。规则、手册、工具、skill、本体模板全部收进 `kowiki/` 一个文件夹；项目外层只留很薄的 `AGENTS.md` 和 `CLAUDE.md`。
- 知识库（`raw/`、`wiki/`、`schema/`、`derived/`、`proposals/`、`log.md`）不再放在仓库里。人决定它全局只有一份。工具按 `--root`、环境变量 `KOWIKI_HOME`、记住的位置、当前目录的顺序去找。新增 `init` 和 `where` 两个命令。
- 原来的一个总 skill 换成三个：`kowiki-ingest`、`kowiki-query`、`kowiki-lint`。它们不含规则，只指向 `kowiki/AGENTS.md` 和手册。
- 本体内容没有变，只是文件挪到了 `kowiki/template/schema/ontology.yaml`，新建知识库时复制过去。
- 这份文件原来是仓库根目录的 `log.md`，现在改作规约和工具的变更记录。

## [2026-11-29] schema | 本体分成标准部分和本库补充，工具升级时自动更新

- 人的决定：本体放在知识库里，工具升级后应当自动更新知识库。
- 知识库的 `schema/ontology.yaml` 现在是标准本体，带版本号，不手改。新增 `schema/local.yaml`，放这个知识库自己登记的领域和人批准的子类型、关系、规则，加载时叠加在标准本体之上。它不能改治理参数，也不能加顶层类型。
- 标准本体版本从 1 升到 2（内容没有变，只是把“本库领域”的位置挪到 `local.yaml`）。工具每次运行时比较版本号，知识库的版本更低就自动替换，旧文件留备份，原来写在里面的自有内容先挪进 `local.yaml`，并在知识库的 `log.md` 记一条。
- 领域登记、提案批准后的落点都改为 `schema/local.yaml`。想改标准本体，要在本仓库改模板并把版本号加一。

## [2026-11-29] skills | 增加通用的 .agents/skills 位置

- 应人的要求，三个 skill 除了 `.claude/skills/`，也链接到通用的 `.agents/skills/`。内容只有 `kowiki/skills/` 下的一份，两处都是软链接。

