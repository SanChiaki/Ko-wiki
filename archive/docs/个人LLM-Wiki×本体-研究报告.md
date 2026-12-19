# 个人 LLM Wiki × 本体：打造跨领域决策涌现的全局知识库

Nov 28, 2026 · @oamoam

## 摘要

核心主张：把个人知识库当成一个**被 LLM 持续编译的代码库**，再给它加一层**轻量本体（类型 + 关系 + 证据）**，跨领域决策的“涌现”就不再靠运气，而是靠可被 agent 反复遍历的结构。

- **Karpathy 的 LLM Wiki 解决了“谁来维护”**：原始资料不可变，wiki 由 LLM 增量编写，schema 文件规定规则；ingest、query、lint 三个动作让知识随时间复利，而不是每次问答都从零检索。
- **本体解决了“如何跨域连接”**：markdown 页面是节点，frontmatter 里的类型化字段和类型化链接是边。不需要 OWL 全家桶，十来个类型、二十来种关系就够个人使用。
- **决策涌现来自“结构同构”**：把不同领域的知识都抽象成同一套元类型（机制、约束、反馈回路、权衡），agent 就能在“供应链库存”和“个人精力管理”之间发现同一个模式，这正是 Munger“思维模型格栅”的工程化版本。
- **最大风险是“虚假的连贯”**：LLM 写得通顺不等于对。来源溯源、置信度、过期机制和人工审阅点必须从第一天就设计进去。
- **落地路线**：先跑通单领域 wiki（第 1 阶段），再引入本体 schema 与类型化链接（第 2 阶段），然后加入决策日志和跨域类比 agent（第 3 阶段），最后才考虑图数据库与混合检索（第 4 阶段）。

## 1. Karpathy 的原始思路

Karpathy 在 2026 年 4 月 4 日发布了一份「idea file」[llm-wiki.md](https://gist.github.com/karpathy/442a6bf555914893e9891c11519de94f)，它不是代码，而是用来直接贴给 Claude Code、Codex 等 agent 的说明书。它的一句话概括：“the wiki is a persistent, compounding artifact.”

**三层结构**

| 层 | 内容 | 谁来写 |
| --- | --- | --- |
| Raw sources | 文章、论文、笔记、剪藏，不可变，是唯一事实源 | 人投喂 |
| Wiki | 摘要页、实体页、概念页、对比页，全部是 markdown | LLM 拥有并维护 |
| Schema | `CLAUDE.md` 或 `AGENTS.md`：目录结构、命名规约、工作流，原文称为“the key configuration file” | 人与 LLM 共同演进 |

**三个动作**

1. **Ingest**：读一份新资料，可能同时修改 10–15 个 wiki 页面（更新实体、补充交叉引用、标注矛盾）。
2. **Query**：先读 `index.md` 定位页面再回答；好的回答可以再归档为新页面，提问本身也在增长知识库。
3. **Lint**：定期体检，找矛盾、过期说法、孤儿页、缺失的交叉引用。

两个特殊文件：`index.md` 是内容目录（原文称在约 100 份资料、数百页的规模内够用）；`log.md` 是只追加的时间日志，用 `## [2026-04-02] ingest | 标题` 这样的前缀让 grep 可用。

**为什么不是 RAG**：RAG 每次提问都“从零重新发现知识”，综合工作不积累。人类维护 wiki 失败的原因是“it's the bookkeeping”，而 LLM 不会厌倦，一次能改 15 个文件，维护成本接近零。他把这个想法追溯到 1945 年 Vannevar Bush 的 Memex：Bush 没解决的是“谁来维护”。

**推荐工具**：Obsidian 作为浏览器（“Obsidian is the IDE; the LLM is the programmer; the wiki is the codebase”）、qmd（本地 BM25 + 向量 + 重排，带 MCP）、Dataview（按 frontmatter 查询）、Web Clipper、Marp。

**对本课题的启示**：Karpathy 刻意保持抽象，没有规定类型系统、置信度或跨域推理。这恰好是本体层要补的空位。社区的判断是“[The Schema Is the Product](https://cozypet.github.io/llm-wiki-schema/)”：真正可迁移、最值钱的是 schema，而不是 wiki 文件本身。

## 2. 社区实现与工具版图

工具可以分成四类：存储与浏览、结构化笔记、图谱化检索、agent 记忆。个人场景下，**Obsidian + 一个编码 agent + git** 已经是事实标准，其余工具按需叠加。

| 类别 | 代表 | 对你有用的点 | 局限 |
| --- | --- | --- | --- |
| LLM Wiki 社区实现 | [Karpathy-LLM-Wiki-Stack](https://github.com/ScrapingArt/Karpathy-LLM-Wiki-Stack)、[obsidian-llm-wiki](https://github.com/green-dalii/obsidian-llm-wiki)、[llm-wikid](https://github.com/shannhk/llm-wikid)、GitHub 话题 [karpathy-llm-wiki](https://github.com/topics/karpathy-llm-wiki) | 现成的 schema 模板和 ingest/lint 提示词，可直接拿来改 | 大多只做了 wiki 层，缺类型、置信度、溯源 |
| “LLM Wiki v2”路线 | rohitg00 的扩展（经 [这篇文章](https://cozypet.github.io/llm-wiki-schema/) 介绍） | 增加置信度衰减、取代链、遗忘曲线、类型化图谱、超过约 200 页后的混合检索 | 复杂度高，适合第 3 阶段以后 |
| 存储与浏览 | Obsidian（本地 markdown、双链、图谱视图、Dataview、Bases） | 文件即数据，agent 可直接读写；人可视化审阅 | 双链没有类型，“链接”不等于“关系” |
| 大纲与块 | Logseq、Roam | 块级引用，适合日志流输入 | 块结构对 agent 批量重写不友好 |
| 对象化笔记 | Tana（supertag）、Capacities（object type）、Notion 数据库 | 已经是“轻量本体”：类型 + 字段 + 关系 | 数据在云端专有格式，agent 编译受限 |
| 方法论 | Zettelkasten（Luhmann）、Building a Second Brain（PARA）、Evergreen notes（Andy Matuschak） | 原子化、用自己的话重写、链接优先于分类 | 为人工维护设计，需要改写成 agent 规则 |
| 图谱化检索 | Microsoft GraphRAG、LightRAG、HippoRAG | 自动抽实体与关系、社区摘要，适合“全局问题” | 抽取噪声大、重索引成本高，是检索侧而非编译侧 |
| Agent 记忆 | Graphiti / Zep（时序知识图谱）、Mem0、Cognee、Letta | 带时间戳的事实、自动失效旧事实 | 面向应用开发，不是人可读的 wiki |
| 检索小工具 | qmd、ripgrep、SQLite FTS、本地向量库 | 给 agent 用的“搜索引擎”，可走 MCP | 需要自己组装 |

结论：**编译侧（LLM Wiki）管质量，检索侧（GraphRAG/向量）管规模**。个人知识库前几千页以编译为主，检索作为加速器。上表中社区仓库之外的工具描述来自我的既有知识，未逐一打开核实最新版本。

## 3. 本体与知识图谱：给 wiki 一副骨架

个人场景的最佳策略是**借 Palantir 的思想、用 markdown frontmatter 的载体、保留导出 RDF 的可能**。三种传统各取一点：

| 传统 | 核心思想 | 借什么 | 不借什么 |
| --- | --- | --- | --- |
| Palantir Ontology | 本体 = 对象类型 + 属性 + 链接类型 + **动作（Action）**，把数据变成“企业的数字孪生”，决策直接写回本体 | “决策也是对象”、“动作会更新状态”，这是跨域决策的关键 | 企业级权限与数据管道 |
| W3C 语义网（RDF/OWL/SKOS） | 三元组、类层级、推理机、开放世界假设 | 稳定 URI（页面 ID）、`broader/narrower/related`（SKOS）、可导出为 Turtle | OWL 描述逻辑和重型推理机，对个人投入产出比太低 |
| 属性图（Neo4j / Kuzu） | 节点与边都能带属性 | 边上带证据、置信度、时间 | 一开始就上数据库；应当从 markdown 生成图，而非反过来 |
| 上层本体（BFO、DOLCE、schema.org） | 定义“实体/过程/角色/质”等最抽象类别 | 参考它们来设计你的“元类型” | 全盘采用 |

**核心设计：两层类型**。领域类型（公司、药物、论文、人物）每个领域各自生长；**元类型**是跨领域共享的少数抽象类型，它们是类比与涌现发生的地方。

| 元类型 | 含义 | 跨域例子 |
| --- | --- | --- |
| Entity | 可被指称的东西 | 公司、城市、你自己 |
| Concept | 抽象概念 | 复利、熵、网络效应 |
| Mechanism | 产生结果的因果过程 | 正反馈、选择压力、安全边际 |
| Claim | 可被证伪的断言，带证据与置信度 | “X 的边际成本在下降” |
| Model | 可复用的思维模型 | 瓶颈理论、逆向思考 |
| Tension | 两个目标或断言之间的权衡 | 速度 vs 质量、探索 vs 利用 |
| Decision | 你做过或将做的选择，含预期与复盘 | 换工作、投资、技术选型 |
| Source | 原始资料，只读 | 论文、播客、对话 |

**关系词表（建议先控制在 20 个以内）**：`supports` / `contradicts` / `refines` / `supersedes`（证据类），`causes` / `enables` / `constrains`（因果类），`instance_of` / `part_of` / `analogous_to`（结构类），`informed` / `tradeoff_of` / `outcome_of`（决策类）。其中 `analogous_to` 必须附带“映射说明”，否则就是乱连。

一个 Mechanism 页面的 frontmatter 示例：

```yaml
---
id: mech/positive-feedback-loop
type: Mechanism
domains: [biology, economics, personal-habits]
aliases: [正反馈, 自增强回路]
relations:
  - {rel: instance_of, to: concept/feedback}
  - {rel: analogous_to, to: mech/network-effect,
     mapping: "个体增加 → 吸引力增加 → 个体增加", confidence: 0.8}
  - {rel: constrains, to: tension/growth-vs-stability}
sources: [src/2026-03-meadows-thinking-in-systems]
confidence: 0.9
last_reviewed: 2026-11-28
---
```

要点：**正文给人读，frontmatter 给机器读**。Dataview 或一个小脚本就能把全部 frontmatter 抽成三元组，写入 SQLite 或 Kuzu 做图查询；schema 本身用 JSON Schema 或 SHACL 风格的约束文件描述，由 lint 校验。

## 4. 跨领域决策的涌现

“涌现”在这里可以被工程化定义为：**一个领域的问题，经由共享的元类型，连接到另一个领域已验证的机制或模型**。这不是神秘现象，而是图上的一条路径。

**四个理论来源**

- **Munger 的思维模型格栅（latticework）**：从多个学科各取几十个大模型，把经验挂到模型上，而非孤立记忆事实。本体中的 `Model` 类型就是格栅的节点，`instance_of` 是“挂钩”。
- **结构映射理论（Gentner）**：好类比映射的是**关系结构**，不是表面属性。“原子像太阳系”有效，是因为“吸引 + 质量差异 → 绕转”这一关系链相同。所以类比必须在因果边上匹配，而非在嵌入向量上匹配。
- **TRIZ 与交叉应用创新**：Altshuller 发现大量发明可归结为少数“矛盾 + 发明原理”。对应本体中的 `Tension`：同一类权衡在不同领域的解法可以互相借用。
- **决策科学**：Annie Duke 的决策日志、Kahneman 的外部视角（base rate）、Gary Klein 的事前验尸（pre-mortem）、Ray Dalio 的「原则」。它们都把决策当成可复盘的对象，这正是 Palantir “决策写回本体”的个人版。

**把涌现变成一个可重复的查询**

1. **描述当前问题**：创建一个 `Decision` 草稿，写下目标、约束和已知的 `Tension`。
2. **抽象化**：让 agent 把问题翻译成元类型语言，例如“这是一个带延迟的负反馈 + 探索/利用权衡”。
3. **跨域召回**：在图中找共享相同 `Mechanism` 或 `Tension`、但 `domains` 不同的页面。
4. **结构映射检验**：逐条核对因果边是否真的对应；对不上的部分就是类比失效点。
5. **多模型交叉**：至少调用 3 个不同学科的 `Model`，并强制一次逆向思考（“怎样保证失败？”）。
6. **写回**：决策页记录依据链、预期结果、复盘日期；复盘时更新相关 `Claim` 与 `Model` 的置信度。

**三种可让 agent 定期跑的“涌现器”**

| 名称 | 做什么 | 产出 |
| --- | --- | --- |
| 同构扫描 | 找两个不同领域中结构相似但未互联的子图 | “候选类比”列表，等人确认 |
| 矛盾热点 | 统计 `contradicts` 密集的节点 | 值得深研或重新取证的主题 |
| 结构空洞 | 找在两个大簇之间只有极少连接的桥接位（Burt 的 structural holes） | 下一步该读什么 |

关键判断：**向量相似只能找到“说的是同一件事”，类型化的因果边才能找到“做的是同一件事”**。跨领域的价值全在后者。

## 5. Agent 维护工作流

让 agent 做全部“记账”，人只在两处介入：**决定投喂什么**，以及**审阅 agent 提出的结构性改动**（新类比、新类型、矛盾裁决）。

*Diagram: 人只在两处介入：投喂资料与审阅队列 (维护工作流 · 8 个环节，2 个人工介入点)*

各角色的职责建议写进 schema 文件（`CLAUDE.md` / `AGENTS.md`），每个角色一节：

| 角色 | 触发 | 允许做 | 不允许做 |
| --- | --- | --- | --- |
| Ingest | 新资料进入 raw/ | 新建或更新页面、补 frontmatter 关系、追加 log.md | 改 raw/；删除页面；新增元类型 |
| Lint | 每晚或每次 ingest 后 | 修断链、标注矛盾与过期、校验 schema | 静默合并矛盾说法 |
| 涌现扫描 | 每周 | 生成候选类比、矛盾热点、结构空洞报告 | 直接写入 `analogous_to` 边 |
| 决策查询 | 人提问时 | 按第 4 节六步法产出 Decision 草稿 | 替人拍板 |
| 复盘 | Decision 的复盘日期到期 | 对比预期与结果，调整相关 Claim 与 Model 的置信度 | 改写当初的推理记录 |

**落地细节**

- 每次 ingest 一个 git commit，commit 信息即 log.md 条目，便于回滚。
- 用 MCP 暴露三个工具给 agent：全文/向量搜索（如 qmd）、图查询（frontmatter 抽出的三元组）、schema 校验。
- 审阅队列就是一个 `inbox/proposals/` 目录，每个提案一页，人改一个字段 `status: accepted` 即可生效。
- 涌现扫描与复盘可以用定时任务（cron 或云端定时 agent）跑，结果只进审阅队列，不直接改 wiki。

## 6. 风险与反模式

最危险的不是知识库太乱，而是它**太通顺、太自信却不对**。

| 反模式 | 表现 | 对策 |
| --- | --- | --- |
| 虚假连贯 | LLM 把矛盾说法“抹平”成流畅的综述 | 每个 `Claim` 必须挂 `sources`；矛盾显式写成 `contradicts` 边，不许合并 |
| 自我引用循环 | query 的回答被归档后又被当作证据 | 区分 `Source`（外部）与 `Synthesis`（自产），后者不能作为唯一证据 |
| 本体膨胀 | 类型和关系越加越多，没人记得清 | 元类型锁定 8–10 个；新关系先进“候选区”，用满 5 次再转正 |
| 伪类比 | 表面相似就连 `analogous_to` | 要求写出映射关系链和“不成立之处” |
| 大爆炸式导入 | 一次导入十年笔记，wiki 瞬间失控 | 按主题分批 ingest，每批后 lint + 人工抽查 |
| 人的理解被外包 | 知识在库里，不在脑里，决策时无法判断 | 保留“个人批注”区域只由人写；定期用问答卡自测 |
| 过时知识 | 一个 3 年前的说法仍被当作定论 | `last_reviewed` + 置信度随时间衰减；`supersedes` 链保留历史 |
| 工具先行 | 先搭 Neo4j、向量库、插件，内容却很少 | 先有 100 页再谈基础设施 |
| 隐私与泄露 | 健康、财务、人际信息被发到云端模型 | 敏感目录分区，可配本地模型；git 仓库私有 |
| agent 误删改 | 一次批量重写破坏大量页面 | wiki 全量在 git 里，每次 ingest 一个 commit，raw/ 只读 |

## 7. 分阶段落地架构

顺序比工具重要：**内容先于结构，结构先于基础设施**。每个阶段的闸口是进入下一阶段的判断标准，时长仅供参考。

*Diagram: 先跑通单域 wiki，再加本体，最后才上基础设施 (落地路线 · 4 个阶段，3 个闸口)*

建议的目录骨架（第 2 阶段定型）：

```text
vault/
  CLAUDE.md            # schema：角色、规则、工作流
  ontology/            # 元类型、关系词表、校验规则
  raw/                 # 只读原件，按日期命名
  wiki/
    entity/ concept/ mechanism/ model/ claim/ tension/
    decision/          # 决策与复盘
    domain/            # 每个领域的入口页
  inbox/proposals/     # agent 提案，等人审阅
  index.md  log.md
```

第一周就能做的三件事：把 Karpathy 的 gist 贴给 Claude Code 生成第一版 `CLAUDE.md`；在其中加入第 3 节的 8 个元类型作为“预留字段”；选 10 份你最看重的资料做首批 ingest，然后亲自审阅产出。

## 8. 延伸阅读与开放问题

**值得一读**（本文打开核实过的为前两项，其余为经典参考）

- [Karpathy：llm-wiki.md](https://gist.github.com/karpathy/442a6bf555914893e9891c11519de94f)：原始 idea file
- [The Schema Is the Product](https://cozypet.github.io/llm-wiki-schema/)：把 LLM Wiki 读成编译器，强调 schema、溯源与置信度
- Vannevar Bush《As We May Think》（1945）：Memex 与“联想路径”
- Charlie Munger《穷查理·芯中的智慧》：思维模型格栅
- Dedre Gentner 的结构映射理论论文（1983）：类比为何在关系结构上成立
- Donella Meadows《Thinking in Systems》：Mechanism 类型最好的种子库
- Microsoft GraphRAG 论文（2024）与 Graphiti：图谱化检索与时序事实
- Palantir Foundry Ontology 公开文档：对象、链接、动作的分层设计
- 社区实现：[Karpathy-LLM-Wiki-Stack](https://github.com/ScrapingArt/Karpathy-LLM-Wiki-Stack)、[obsidian-llm-wiki](https://github.com/green-dalii/obsidian-llm-wiki)、[DEV：LLM Wiki skill with Claude Code and Obsidian](https://dev.to/alireza_rezvani/llm-wiki-skill-build-a-second-brain-with-claude-code-and-obsidian-2ljg)

**开放问题（值得你自己先想清楚）**

- [ ] 你最常做的 3 类决策是什么？元类型应该从它们反推。
- [ ] 哪些领域是“输入域”（大量阅读），哪些是“行动域”（需要决策）？涌现通常发生在输入域向行动域的迁移。
- [ ] 哪些内容绝不能离开本机？这决定模型和存储的选择。
- [ ] 你愿意每周花多少分钟审阅 agent 的改动？这决定自动化程度。
