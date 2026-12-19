# Ko-wiki

个人全局知识库，按 Andrej Karpathy 的 [LLM Wiki](https://gist.github.com/karpathy/442a6bf555914893e9891c11519de94f) 思路搭建，再加一层轻量本体。

## 理念

常见的做法是把资料丢给 LLM，每次提问时临时检索、临时拼答案，什么都不积累。这里反过来：**由 agent 把资料整理成一个互相链接的 markdown wiki，并一直维护它**。每学一份新资料，agent 会先评估它的可信度和价值并和人讨论，然后写摘要页、改写相关的实体页和概念页、标出和旧说法的冲突、更新总览。每次提问，agent 读的是整理好的 wiki，好的回答再存回 wiki。知识只整理一次，然后越积越厚。

- **人** 负责找资料、提问、判断什么重要。人几乎不亲手写 wiki，用 Obsidian 之类的工具阅读它。
- **agent** 负责所有的整理和维护：写页面、建链接、保持前后一致。这些琐事正是人坚持不下去的地方。

## 两部分，放在两个地方

**一、`kowiki/` 文件夹：规则和工具。** 整个 Ko-wiki 只有这一个文件夹，可以原样放进任何项目。

```
kowiki/
  AGENTS.md        完整规则，所有 agent 的统一依据
  protocols/       每个操作一份短手册：ingest、query、lint、link、propose-type、interview
  skills/          四个 skill：kowiki-ingest、kowiki-query、kowiki-lint、kowiki-interview
  dora/            DORA 决策卡和作业记录的模板，两张完整例子和它们合并出来的本体、作业层
  template/        新知识库的模板（含本体 schema/ontology.yaml）
  adapters/        可选的 MCP server
  *.py             不调用 LLM 的命令行工具：python3 -m kowiki
  tests/
```

**二、知识库目录：你的知识。** 全局只有一份，放在你选的任何地方（比如 `~/ko-wiki`），不属于某个项目。无论 agent 在哪个项目里工作，读写的都是它。

```
raw/        原始资料，只读
wiki/       agent 写的页面：资料摘要、实体页、概念页、综述、总览
schema/     本体：ontology.yaml 是标准部分，随工具升级自动更新；local.yaml 是这个知识库自己的补充
derived/    工具生成：index.md 是目录，inferred.yaml 是推出的关系
proposals/  agent 对本体的修改提议
log.md      按时间的操作记录
```

项目外层只有两个很薄的文件，外加 `.agents/skills/` 和 `.claude/skills/` 里指向 `kowiki/skills/` 的软链接：`AGENTS.md` 里有一小段话，告诉 agent 什么时候去读 `kowiki/AGENTS.md`；`CLAUDE.md` 指向 `AGENTS.md`。

## 在 LLM Wiki 之上加了什么

每个页面的 frontmatter 里写明类型和关系，定义在知识库的 `schema/ontology.yaml`。`python3 -m kowiki` 是一组不调用 LLM 的命令行工具，对应原文里“可选的命令行工具”：

- 校验 agent 标的类型和关系有没有用错。
- 按规则推出新关系，最重要的一条是：**不同领域的两个页面属于同一个模式，就推出它们同构**，供跨领域类比和决策参考。推出的内容单独放在 `derived/`，每一条都带依据。
- 生成目录、体检、关键词搜索、导出关系图。
- 生成观测页 `derived/dashboard.html`（`python3 -m kowiki dashboard`），看整个知识库和本体怎么长大，见下一节。

本体和工具是 wiki 的辅助，不是主体。把它们拿掉，剩下的仍然是一个完整可用的 LLM Wiki。skill 和 `kowiki/adapters/` 下的 MCP server 都是可选的薄包装，不含任何规则：不支持它们的 harness 只靠 `kowiki/AGENTS.md` 和手册照样工作。

## 快速开始

```
pip install -r kowiki/requirements.txt
python3 -m kowiki init ~/ko-wiki --remember   # 新建知识库，并记住它的位置
python3 -m kowiki where                       # 确认工具找到的是哪个目录
```

`--remember` 把位置记在 `~/.config/kowiki/home`。也可以改用环境变量 `KOWIKI_HOME`，或每次加 `--root 路径`。查找顺序是：`--root`、`KOWIKI_HOME`、记住的位置、当前目录。

然后让你的 agent 读 `AGENTS.md`。日常只有三句话：

- “把某某资料学进来”
- 直接提问，例如“某某和某某有什么共通之处”
- “给知识库做一次体检”

用 Obsidian 打开知识库目录，就能边看边让 agent 改。

## 知识库存在哪里

建议把知识库目录做成一个 git 仓库，推到一个**单独的私有仓库**里同步，不要放进 Ko-wiki 这个工具仓库。这样本地一份、远端一份，每次改动都是一次提交，agent 改坏或删错了随时能退回去。

- 不要同时用 git 和网盘（iCloud、OneDrive 之类）同步同一个文件夹，两边会互相冲突，反而容易损坏文件。
- 想更保险，再定期做一份离线备份（比如移动硬盘）。
- 页面用到的图压缩后放在 `raw/assets/`，随仓库同步。高清原图、扫描版 PDF、音视频这类大文件放在 `raw/large/`，新知识库自带的 `.gitignore` 会让 git 忽略它，只存在本地和离线备份里。详见 `kowiki/protocols/ingest.md` 的“图片和大文件”。

## 接进另一个项目

1. 把 `kowiki/` 文件夹放到那个项目的根目录（复制、git submodule 或软链接都可以）。
2. 把本仓库 `AGENTS.md` 里 `ko-wiki:start` 和 `ko-wiki:end` 之间的那一段，并进那个项目自己的 `AGENTS.md`。那个项目原有的规则不用动，Ko-wiki 的规则只管知识库。用 Claude Code 的话，`CLAUDE.md` 里有一行 `@AGENTS.md` 即可。
3. 想用 skill 的话，把 `kowiki/skills/` 下的四个文件夹复制或软链接到 harness 的 skills 目录。通用的位置是 `.agents/skills/`（Agent Skills 开放格式，Codex 等多种 agent 都读它），Claude Code 读的是 `.claude/skills/`。两处的内容完全相同，都是一个文件夹加一份 `SKILL.md`。本仓库里两处都已经链接好了；软链接不能用的系统（比如部分 Windows 环境）改成复制即可。
4. 不需要再建知识库。第一步里 `--remember` 记住的位置对这台机器上的所有项目都有效。

开发本仓库时运行测试：`python3 -m unittest discover -s kowiki/tests`。

## DORA 专家访谈

有些知识不在任何文档里，只在专家脑子里。`kowiki/protocols/interview.md`（skill `kowiki-interview`）教 agent 用 DORA 把它问出来：一次只谈一个决策点，问清 **D**ecision 决策（什么算做对）、**O**bject 对象（看哪些东西的哪些数）、**R**elation 关系（谁约束谁，是产品、公司还是项目的规定）、**A**ction 动作（满足或不满足时怎么做）。

做法是两种方式合用：agent 先根据规范和历史方案“猜”一张决策卡，专家逐条说对、错、要补什么；没有依据的部分由 agent 一问一答地问，每个问题都绑在一个真实案例上。最后专家逐条确认，卡片才算数。

```
mkdir -p dora/cards && cp kowiki/dora/card-template.yaml dora/cards/my-decision.yaml
python3 -m kowiki dora check   # 检查卡片和作业记录，列出双源校验的分类：两边一致 / 只有专家说 / 只有文档写 / 两边冲突
python3 -m kowiki dora merge   # 把已确认的卡片合并成本体草稿和作业层草稿，列出可能重复、冲突和缺口给人判断
```

定义分两层，和 Palantir 的本体对齐。**本体**（`dora/ontology.yaml`）只有四样，所有 Agent 共用：**对象类型**回答“有什么”，比如机柜有散热能力和剩余 U 数；**链接类型**回答“怎么连”，比如设备装在机柜里；**动作类型**回答“能做什么”，写明它改哪个属性、新增哪一类东西、执行前必须通过哪些校核；**函数**是算得出唯一答案的校核和计算。**作业层**（`dora/jobs.yaml`）在本体上面，放要取舍、靠经验的决策，按五问写：定什么、往哪偏（引用“默认利旧”这类总原则）、要说服谁、看哪些依据、怎么选。决策只引用本体，不定义东西。分法很简单：换一个专家来做答案会不会变，不会就是函数，Agent 直接调；会才是决策。

决策卡是给专家看和改的表单，合并时拆到两层：对象和链接指向本体里的类型，硬约束和计算变成函数，每个动作变成一个动作类型，其余（目标、要说服谁、偏好、什么情况选哪个、参考案例）成为作业层里的决策。卡片里出现本体没有的东西，会被列成缺口，提议补进去。决策之间的先后写在卡片里，或者由工具从“谁改了什么、加了什么，谁又读了它”推出来。比如机柜决策加装了热交换器，热交换器是一种设备，电源核算读设备功耗，工具就把机柜排在电源前面，并提醒电源要把热交换器算进去。

每个站跑一次决策，结果记成一条作业记录（`dora/records/`）：选了什么、是假定还是已拍板、依赖了哪些别的记录。Agent 不替一线和客户拍板，等回话时按自己的建议先把下游做完；`dora check` 列出待确认的事和以假定为前提的结果，一线回话后只重做受影响的部分。

本体不需要先建好：每张卡里的对象、属性、链接、关系、动作就是原料，合并几张卡就得到第一版，之后每多一张卡就长一点，每一版都要人批准。决策卡、本体、作业层和作业记录放在做决策的项目里，专家讲的理由和例外照常学进知识库。完整例子见 `kowiki/dora/` 下的 `example-cabinet-reuse.yaml`、`example-power-check.yaml`，合并出来的 `example-ontology.yaml`、`example-jobs.yaml`，以及 `example-records.yaml`。

## 观测页

`python3 -m kowiki dashboard` 生成一个单文件网页 `derived/dashboard.html`。agent 每次改完 wiki 都要跑 `index`，`index` 会顺带重新生成这个页面，所以平时不用单独运行它。页面用浏览器直接打开，不联网、不调用 LLM。它把本体讲成一套造句规则：类型（TBox）是名词的种类，关系（RBox）是动词，页面和关系（ABox）是造出来的句子，例如“网络效应 —属于→ 反馈回路”。页面上有：

- **增长**：三层分开画曲线。健康的样子是 ABox 一直涨、RBox 慢慢涨、TBox 几乎不动。数据来自 `derived/history.jsonl`，每天一个快照，`index` 和 `dashboard` 都会记。知识库放在 git 里时，加 `--from-git` 可以从提交历史补出过去每天的快照。旁边列出 `log.md` 里最近的操作。
- **本体地图**：顶层类型画成圆点，大小是页面数，连线是类型之间实际写过的关系和条数。下面是类型树。
- **关系词典**：每个关系的意思、能连什么、是否对称或传递、人写和推出各多少条，配真实例句。
- **知识图谱**：全部页面的网状图，按类型大类和领域筛选，点一个页面就把它的关系念成句子。
- **跨域涌现**：领域 × 领域的同构矩阵，点格子看是哪个模式把两边连起来的。
- **推理与提案**、**健康**：每条规则推出了多少、定义类成员、本体提案的状态，以及 `lint` 的结果和标为矛盾的页面。

## 本体一览

11 个冻结的顶层类型：概念、实体、机制、模式、权衡、约束、方法、证据、决策、来源、综述。15 个关系，其中“特化”“组成”“同构于”可传递，“矛盾”“对比”“同构于”对称。3 条推理规则，最重要的一条是：**不同领域的两篇笔记属于同一个模式，就推出它们同构**。完整定义见 `kowiki/template/schema/ontology.yaml`。

本体放在知识库里，因为页面离开它就读不懂，知识库应该自己说得清自己。它分成两个文件：`schema/ontology.yaml` 是标准本体，带版本号；`schema/local.yaml` 是这个知识库自己登记的领域和人批准的补充。更新 `kowiki/` 文件夹之后，工具发现标准本体有更高的版本，就会在下一次运行时自动替换知识库里的那一份（旧文件留备份，日志里记一条），`local.yaml` 不会被动。

## 治理

顶层类型冻结，`validate` 会拦住任何增删。新的子类型需要 agent 在知识库的 `proposals/` 里提案，列出至少 5 篇会改用它的现有笔记，由人审批。`lint` 会报告实例过少的子类型，提示合并。建议在 GitHub 上给 `kowiki/AGENTS.md`、`kowiki/protocols/`、`kowiki/template/schema/` 配置 CODEOWNERS 和分支保护，让这些文件的改动必须经人审批。

## 讨论归档

项目在 Claude 里的全部讨论（聊天、讨论串、Artifacts、文档）备份在 [`archive/`](archive/README.md)，结论汇总见 [`archive/决策与结论清单.md`](archive/决策与结论清单.md)。
