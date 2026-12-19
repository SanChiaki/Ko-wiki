# 讨论串：搭建 DORA 智能访谈 skill

- 线程 ID：cmsg_01XCPEa27dUWP1jvZZKR1MGcFxFBpAjtkncoZmLxkjLwEb
- 时间：2026-12-01 ～ 2026-12-07（UTC）
- 产出：PR #12（已合并）
- 说明：原样保留消息正文；进度清单等自动状态省略；协调者转述保留为引用块。

---

**oamoam · 2026-12-01 16:02**

我想用agent 当访谈者+agent 先出草稿，专家改的方式

**Claude · 16:02**

先读 PR 11 里的流程文档和 kowiki 现有的 skill 结构，然后设计访谈流程和决策卡格式。

> 协调者转述（16:08）：User asked to include the knowledge-ontology / decision-ontology collaboration structure in the DORA skill. Summary of what was agreed in chat:
> - Knowledge ontology = what exists (classes, properties, e.g. 机柜 with 散热能力, 剩余U位). Decision ontology = when/what to look at/how to judge/what to do. Decision cards must REFERENCE knowledge-ontology entries, not redefine them: O column points to classes, R column uses existing properties (热耗 ≤ 散热能力), A column points to equipment (热交换器); D is unique to the decision ontology.
> - Three directions: knowledge→decision (decisions pull properties/rules; knowledge updates propagate); decision→knowledge (unknown things mentioned in DORA become proposals into the knowledge ontology); decision↔decision (one decision's output feeds another, e.g. 产品选型 → 电源设计/机柜利旧; record these dependencies so the agent knows order).
> - Health checks: card references a non-existent knowledge entry → knowledge gap; knowledge class never used by any decision → redundant or missing decision point; two cards contradict on the same property → ask expert for applicability conditions.

**Claude · 16:12**

DORA 访谈 skill 做好了，PR 在这里：[#12](https://github.com/SanChiaki/Ko-wiki/pull/12)。你在聊天里提的知识本体和决策本体怎么配合，也已经写进去了。

**访谈怎么进行**（照你选的方式，两种合用）：
1. agent 先根据规范、指导书和历史方案“猜”一张决策卡，每条都标明依据：文档、案例，还是猜的。
2. 访谈时一条一条念给专家听，专家只要说对、错、还要补什么。
3. 草稿没写到的地方，agent 按 D→O→R→A 的顺序一问一答。每个问题都落在一个真实的站上，并且追问例外、这条规定是哪一级（产品、公司还是项目）、出处在哪里。
4. 一次只谈一个决策点，控制在 30 分钟以内。最后必须请专家逐条确认，卡片才能进库。

**两个本体怎么配合**：
- 知识本体只写有什么，比如机柜有散热能力和剩余 U 数。决策卡只引用它，不重新定义：对象指向类，关系用已有的属性，动作指向设备类（比如热交换器）。
- 专家提到知识本体里没有的东西，会列成“知识缺口”，你点头后才补进去。
- 决策之间的上下游写在卡片里，比如“产品配置”的结果交给“机柜利旧”，合并时自动排出先后顺序。
- 还会自动做几项检查：哪些地方缺知识；哪些知识没有任何决策用到；两张卡对同一个属性说法不同、适用条件却一样；每一条属于双源校验的哪一类。
- 两个本体都不用事先建好，从卡片里一点点长出来，每一版都要你批准。

完整例子用的是“原站机柜能不能利旧”，里面有一段访谈示范。59 个测试全部通过。仓库规则要求，改 `kowiki/AGENTS.md` 和 `protocols/` 都要你审批。你看完 PR 觉得可以就合并，有要改的直接告诉我。

> 协调者转述（16:17）：The user approved merging PR 12 into main, including the kowiki/AGENTS.md and protocols/ changes. PR 11 is being merged first by the other thread; once it is on main, rebase if needed and merge PR 12.

**Claude · 16:17**

PR [#12](https://github.com/SanChiaki/Ko-wiki/pull/12) 已经合并进 main，DORA 访谈 skill 现在可以用了。#11 只改了 `docs/` 下的一份文档，和这次的文件没有重叠，所以先合哪个都不会冲突。

> 协调者转述（2026-12-07 01:37）：用户问：触发 DORA skill 的时候，处理逻辑是什么？请根据仓库里 skill 和 dora check/merge 工具的实际内容，用中文、通俗的方式讲清楚完整流程（触发条件、每一步做什么、产出什么、何时调用 check/merge），配一个具体例子，在本线程直接回答。

**Claude · 2026-12-07 01:38**

触发 DORA skill（`kowiki-interview`）后，agent 走的是一条固定流程：**先读规则，再起草一张“猜”的决策卡，访谈时请专家逐条改，没写到的地方再一问一答补上，最后专家逐条确认，用工具检查、合并，你批准后才入库**。下面按顺序讲，内容以仓库 main 上的版本为准（#12 合并后没再改过）。

**什么时候触发**
你说“访谈专家”“做 DORA 访谈”“整理决策卡”“把专家经验问出来”这类话时触发。skill 本身不写规则，只负责把 agent 带去读 `kowiki/AGENTS.md` 和 `kowiki/protocols/interview.md`，然后照手册一步步做。

**第 1 步：选一个决策点**
一次只谈一件“某个人在某个时刻要拍板的事”，控制在 30 分钟以内。“电源怎么设计”太大，“原电源够不够、不够怎么扩”就合适。还要写下“什么结果算做对了”（`done_when`），这一点说不清，说明决策点还没选好。

**第 2 步：起草决策卡（agent 自己做，不需要专家在场）**
- 复制模板到项目的 `dora/cards/<id>.yaml`，状态是 `draft`。
- 查资料：先查知识库，再看规范、指导书、产品文档，最后挑一个专家亲手做过、最近交付的站作为案例。
- 填 O（对象）、R（关系）、A（动作）。每条都注明依据：`doc` 文档、`case` 历史案例、`guess` 自己猜的。关系还要标层级（产品 / 公司 / 项目）和类别（硬约束 / 偏好 / 计算）。
- 对象尽量指向知识本体 `dora/knowledge.yaml` 里已有的类和属性，不重新定义。上游依赖哪张卡写进 `depends_on`。
- 跑一次 `python3 -m kowiki dora check`，确认格式没错。

**第 3 步：访谈（状态改为 `interviewing`）**
- **3a 先过草稿**：一条一条念给专家听，专家只要说对、错、还要补什么。结论记成 `ok` 对 / `fixed` 改过（原写法留在 `was`）/ `removed` 不成立（条目保留，写明理由）/ `added` 新补。每条说“对”的，再追问一句有没有例外。
- **3b 再补空白**：草稿没写到的地方，按 D→O→R→A 的顺序一次问一个问题，而且都落在那个真实的站上问，比如“S-01 那次你看了哪些数？”。听到“比较重”就问多重，听到“看情况”就问看什么情况；每条规则都问清层级和出处。专家提到知识本体里没有的东西，照样记进卡里。
- 快到 30 分钟就停止补空白，没问完的记进 `open_questions`，留到下次。

**第 4 步：逐条确认（不能省）**
整张卡从头念一遍，请专家逐条说“确认”。之后状态才能改成 `confirmed`，并填上专家代号和日期。再跑一次 `dora check`：已确认的卡里只要还有一条没有结论，工具就报错。

**第 5 步：双源校验（`dora check` 自动分类）**
工具按每条的“依据 × 专家结论”分成四类，agent 再逐类处理：
- **两边一致**：有文档依据，专家也说对。
- **只有专家说**：专家新补的，或者 agent 猜的被专家确认了。这是访谈最值钱的产出。
- **只有文档写**：文档里有，专家说不用看。要问清是文档过时，还是只适用于别的场景。
- **两边冲突**：文档写的被专家改了。两种说法都保留，先找适用条件上的差别。

**第 6 步：合并和体检（`dora merge`，需要你批准）**
工具把所有已确认的卡重新合成一份决策本体草稿 `dora/ontology.draft.yaml`，同时写一份报告 `merge-report.md`，列出：
- 可能重复的对象（比如“原电源”和“原电源模块”）
- 层级或单位冲突
- 两张卡对同一属性说法不同、适用条件却一样
- 知识缺口（卡里用到、知识本体里没有的东西）
- 没被任何决策用到的知识
- 按上下游依赖排好的决策顺序

卡片有错时工具会拒绝合并。agent 把报告讲给你听，**你点头之后**才把草稿改名为 `ontology.yaml`；你同意补的知识，agent 才写进 `knowledge.yaml`。

**第 7 步：回流**
- 访谈记录去掉人名、客户名、站点位置后放进知识库的 `raw/`，按 ingest 学进 wiki，专家讲的理由和例外写成 wiki 页面。
- 决策卡留在项目里，供规则库、对象库和函数读取。
- 没问完的问题，以及依赖了却还没访谈的上游决策点，进下一次访谈的待办。
- `log.md` 里记一条访谈记录。

**一个例子：原站机柜能不能利旧**
1. agent 根据利旧指导书起草了一条：“电池已用年限 ≤ 8 年才能利旧”，依据是文档（`doc`）。
2. 访谈时专家说：“我们一律按 5 年，S-01 那批电池第 6 年容量就掉得厉害。”这一条就记成 `fixed`，原来的 8 年留在 `was` 里。
3. 草稿里“散热不够就换柜”是 agent 猜的。专家改成“先加热交换器，不行再换柜”。热交换器在知识本体里还没有，于是被列为知识缺口。
4. 专家又补了一条草稿里没有的：“空开要逐路核对电流”，记成 `added`。
5. 专家逐条确认后，跑 `dora check`。这张卡的结果是：两边一致 7 条，只有专家说 3 条，只有文档写 1 条，两边冲突 1 条。工具还提醒：它依赖的上游卡“产品配置”还不存在，那是一个还没访谈的决策点。
6. 跑 `dora merge`，得到第一版决策本体草稿，你看完报告点头后才生效。

完整的卡片和一段访谈示范在仓库的 `kowiki/dora/example-cabinet-reuse.yaml` 和 `kowiki/protocols/interview.md` 里。

（注：这段流程描述对应 2026-12-07 的仓库版本；之后 PR #14、#15、#16 把格式改成了一个本体，再改成“本体四元素 + 作业层”，以仓库现状为准。）
