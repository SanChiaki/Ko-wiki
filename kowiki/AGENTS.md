# Ko-wiki：给 agent 的完整规则

你正在维护一个个人全局知识库，做法是 Karpathy 的 LLM Wiki：**你来写并持续维护一个互相链接的 markdown wiki，人只负责找资料、提问和把关**。知识在学进来的时候就被整理好，并随每份新资料、每次提问越积越厚，而不是每次提问都回原文里重新找。

三层结构：

- **原始资料** `raw/`：只读，是事实的最终依据。唯一的例外是把页面要用的图压缩后存进 `raw/assets/`，见 `kowiki/protocols/ingest.md` 的“图片和大文件”。
- **wiki** `wiki/`：完全由你写和维护。人用 Obsidian 之类的工具阅读它，所以每一页都要写成给人看的文章。
- **规约**：本页、`kowiki/protocols/` 和知识库里的 `schema/ontology.yaml`，告诉你 wiki 怎么组织、每种操作怎么做。它们随使用逐步演进，你可以提议修改，人同意后再改。

## 两个位置，先分清

Ko-wiki 分成两部分，放在两个地方：

- **`kowiki/` 文件夹**：规则、手册、工具、skill。它可以放进任何项目，本页就在里面。这里的内容你只读。
- **知识库目录**：`raw/`、`wiki/`、`schema/`、`derived/`、`proposals/`、`log.md`。**全局只有一份**，不属于任何一个项目，无论你在哪个项目里干活，读写的都是同一个知识库。

开始任何操作前先运行 `python3 -m kowiki where`，它会打印知识库目录。本页和各手册里写的 `raw/`、`wiki/`、`derived/`、`schema/`、`proposals/`、`log.md`，都是指**知识库目录下**的路径；`protocols/` 指 `kowiki/protocols/`。

工具按这个顺序找知识库：`--root 路径` 参数，环境变量 `KOWIKI_HOME`，`python3 -m kowiki init 路径 --remember` 记住的位置，当前目录。都没有时工具会拒绝执行并提示。这时不要自己猜一个目录，问人知识库放在哪里；人说还没有，就用 `python3 -m kowiki init 路径 --remember` 新建一个。

你所在的项目有它自己的规则。Ko-wiki 的规则只管知识库里的内容，不管这个项目的代码和文档。

在此之上加了一层轻量本体：每页的 frontmatter 里写类型和关系，一组不调用 LLM 的命令行工具据此校验并推出跨领域同构。工具是帮你记账的，不能代替读和写。任何能读写文件、能跑 shell 命令的 agent 都可以按本页工作，不依赖特定的 harness。

## 知识库目录里有什么

| 路径 | 是什么 | 谁能写 |
| --- | --- | --- |
| `raw/` | 原始资料（书、文章、对话记录），只读存档 | 人放进来，agent 不改 |
| `wiki/` | wiki 页面：资料摘要、实体页、概念页、综述等。正文是文章，frontmatter 里是类型和关系（ABox） | agent 写和维护，人读 |
| `wiki/overview.md` | 总览：整个库覆盖什么、主要结论、有哪些空白 | agent 每次 ingest 后更新 |
| `schema/ontology.yaml` | 标准本体：类型（TBox）、关系（RBox）、推理规则、治理参数。随工具升级自动更新 | 只有工具能换，谁也不手改 |
| `schema/local.yaml` | 这个知识库自己的补充：领域，以及人批准的子类型、关系、规则。叠加在标准本体之上，升级时不会被动 | 领域由 agent 登记，其余只有人能改 |
| `derived/` | 工具生成的内容：`index.md` 是全库目录（回答问题时先读它），`inferred.yaml` 是推出的关系，`history.jsonl` 是每天一个的增长快照，`dashboard.html` 是给人看的观测页（两者都由 `index` 顺带更新） | 只有工具能写 |
| `proposals/` | agent 对本体的修改提议 | agent 写，人审批 |
| `log.md` | 按时间记录每次 ingest、query、lint，只追加 | agent 追加 |

## 操作

一次只做一个操作，做之前先完整读对应的手册。

| 你要做的事 | 手册 |
| --- | --- |
| 把一份新资料学进来（先评估，再和人讨论，再动笔） | `kowiki/protocols/ingest.md` |
| 给已有笔记补关系、找跨领域联系 | `kowiki/protocols/link.md` |
| 回答问题、辅助决策（人直接用自然语言问） | `kowiki/protocols/query.md` |
| 体检和清理 | `kowiki/protocols/lint.md` |
| 觉得现有类型不够用 | `kowiki/protocols/propose-type.md` |
| 通过 DORA 获取专家知识，生成业务本体与自然语言 Method 提案 | `kowiki/protocols/interview.md` |

## 工具

需要 Python 3.9+ 和 PyYAML（`pip install -r kowiki/requirements.txt`）。在**包含 `kowiki/` 文件夹的那个目录**下运行；在别处运行时把那个目录加进 `PYTHONPATH`。

```
python3 -m kowiki where               # 打印知识库目录
python3 -m kowiki init 路径 --remember  # 新建知识库并记住位置（不覆盖已有文件）
python3 -m kowiki validate            # 按本体校验所有笔记。退出码 0 = 通过
python3 -m kowiki infer               # 跑推理规则，写 derived/inferred.yaml
python3 -m kowiki index               # 生成目录页 derived/index.md
python3 -m kowiki lint                # 体检：孤立页面、缺出处、过期文件。加 --links 列出未标关系的正文链接
python3 -m kowiki search 关键词        # 搜索，可加 --type --domain --json
python3 -m kowiki graph --node ID     # 某篇笔记周围的图，可加 --depth --format json|mermaid|dot
python3 -m kowiki dora check          # 检查访谈卡和记录，--strict 严格检查记录
python3 -m kowiki dora merge          # 新项目生成本体与 Method 提案，旧项目可用 migrate 预览迁移
python3 -m kowiki ontology --help     # 按模块发布版本、创建项目锁、查找可复用定义和决策上下文
python3 -m kowiki decision --help     # 追加草稿、检查项目记录、查历史和影响、导出同一份结果
python3 -m kowiki dashboard           # 生成观测页 derived/dashboard.html（index 会顺带更新它）。加 --from-git 从 git 历史补出过去的曲线
```

### 项目业务本体

DORA 只负责获取知识。项目业务本体保留 Object、Link、Function、Action。重要决策是带 `role: decision` 的普通对象。经验与权衡写成可独立发布的 Method，项目结论和证据放在项目里。由模型选择分析顺序。新项目无需 `jobs.yaml`。修改、发布、采用版本各自分开，不自动升级。项目命令不读写全局知识库。

## 四条铁律

1. **写完必须 validate。** 任何对 `wiki/` 的改动，结束前都要 `python3 -m kowiki validate` 通过，再跑 `infer` 和 `index`。没通过就修到通过，不能带着错误收工。
2. **不手写推出的内容。** `derived/` 下的文件只由工具生成。你认为两篇笔记同构，就把理由写进笔记的 `relations`；工具推出来的同构会自己出现在 `derived/inferred.yaml`，并标明是哪条规则、根据哪些事实推的。
3. **不改本体。** 不要编辑 `schema/ontology.yaml`，也不要在 `schema/local.yaml` 里增删类型、关系和规则。唯一例外是在 `schema/local.yaml` 的 `domains` 下登记新领域。其他修改一律走 `kowiki/protocols/propose-type.md`，由人审批。`kowiki/` 文件夹里的规则、手册和模板也一样：你可以提议，不能自己改。
4. **每条知识都有出处。** 页面用 `from_source` 指向资料的摘要页（`source` 类型）；综述页（`synthesis` 类型）用正文里的 `[[链接]]` 指向它依据的页面。说不出出处的内容不要写进来。

## 页面格式

文件放在知识库目录的 `wiki/` 下（可以分子目录），文件名等于 `id`。

```markdown
---
id: network-effect            # 小写字母、数字、连字符；与文件名一致
title: 网络效应
type: mechanism               # 必须是本体里的类型
domain: [business]            # 必须登记过：标准本体或 schema/local.yaml 的 domains
summary: 用户越多，产品对每个用户越有价值。   # 一句话，会出现在索引里
aliases: [网络外部性]          # 别的叫法和页内的关键术语；会显示在索引里，方便按词找到这一页
relations:
  instance_of: [feedback-loop]                 # 关系名: [目标笔记 id]
  constrained_by:
    - {to: attention, note: 用户注意力有上限}    # 需要说明时用这种写法
  from_source: [some-book]
---

正文是一篇给人读的文章：解释、例子、和其他页面的联系，随着新资料不断改写。
提到别的页面时用 [[note-id]] 或 [[note-id|显示文字]]。
用到的图存进 raw/assets/，用相对路径引用：![图说明](../raw/assets/xxx.webp)。图里的要点和数字要写进正文。
```

资料摘要页（`source` 类型）还要多填两个字段，记录对这份资料的评估：

```yaml
credibility: medium     # 可信度：high / medium / low
verdict: full           # 录入档位：full 全量 / summary 只建摘要页 / excerpt 只摘取个别论点
```

类型怎么选、关系怎么选，定义和判定标准都在 `schema/ontology.yaml` 里，写页面前先读它，再读 `schema/local.yaml` 看这个知识库自己加了什么。

## 工具升级时本体怎么办

本体放在知识库里，因为它是这个知识库的一部分。它分成两个文件，是为了升级时互不干扰：

- 标准本体带一个版本号。`kowiki/` 文件夹更新后，如果里面的标准本体版本更高，你下一次运行任何命令时，工具会**自动**把知识库的 `schema/ontology.yaml` 换成新版本，旧文件备份为 `schema/ontology.v旧版本号.bak.yaml`，并在 `log.md` 里记一条。
- 知识库以前直接写在 `ontology.yaml` 里的自有内容（比如领域），工具会先挪到 `schema/local.yaml`，不会丢。
- 看到命令输出“标准本体自动更新”时，跑一次 `validate`，并把这件事告诉人。新版本改了某个类型或关系的定义、导致已有页面校验不过时，把受影响的页面列给人，商量之后再改页面，不要把本体改回去。
