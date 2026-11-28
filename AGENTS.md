# Ko-wiki：给 agent 的入口

你正在操作一个个人全局知识库。它由三样东西组成：markdown 笔记、一份本体、一组不调用 LLM 的命令行工具。任何能读写文件、能跑 shell 命令的 agent 都可以按本页工作，不依赖特定的 harness。

## 目录

| 路径 | 是什么 | 谁能写 |
| --- | --- | --- |
| `raw/` | 原始资料（书、文章、对话记录），只读存档 | 人放进来，agent 不改 |
| `wiki/` | 笔记，一篇一个概念。frontmatter 里是类型和关系（ABox） | agent 写，人审 |
| `schema/ontology.yaml` | 类型（TBox）、关系（RBox）、推理规则、治理参数 | 只有人能改 |
| `derived/` | 工具生成的内容：推出的关系、索引 | 只有工具能写 |
| `proposals/` | agent 对本体的修改提议 | agent 写，人审批 |
| `protocols/` | 每个操作一份手册 | 只有人能改 |
| `log.md` | 操作日志，只追加 | agent 追加 |

## 操作

一次只做一个操作，做之前先完整读对应的手册。

| 你要做的事 | 手册 |
| --- | --- |
| 把一份新资料学进来 | `protocols/ingest.md` |
| 给已有笔记补关系、找跨领域联系 | `protocols/link.md` |
| 回答问题、辅助决策 | `protocols/query.md` |
| 体检和清理 | `protocols/lint.md` |
| 觉得现有类型不够用 | `protocols/propose-type.md` |

## 工具

需要 Python 3.9+ 和 PyYAML（`pip install -r requirements.txt`）。在仓库根目录运行；知识库在别处时加 `--root 路径`。

```
python3 -m kowiki validate            # 按本体校验所有笔记。退出码 0 = 通过
python3 -m kowiki infer               # 跑推理规则，写 derived/inferred.yaml
python3 -m kowiki index               # 生成目录页 derived/index.md
python3 -m kowiki lint                # 体检：孤立笔记、缺出处、过期文件
python3 -m kowiki search 关键词        # 搜索，可加 --type --domain --json
python3 -m kowiki graph --node ID     # 某篇笔记周围的图，可加 --depth --format json|mermaid|dot
```

## 四条铁律

1. **写完必须 validate。** 任何对 `wiki/` 的改动，结束前都要 `python3 -m kowiki validate` 通过，再跑 `infer` 和 `index`。没通过就修到通过，不能带着错误收工。
2. **不手写推出的内容。** `derived/` 下的文件只由工具生成。你认为两篇笔记同构，就把理由写进笔记的 `relations`；工具推出来的同构会自己出现在 `derived/inferred.yaml`，并标明是哪条规则、根据哪些事实推的。
3. **不改本体。** 不要编辑 `schema/ontology.yaml` 里的类型、关系和规则。唯一例外是在 `domains` 下登记新领域。其他修改一律走 `protocols/propose-type.md`，由人审批。
4. **每条知识都有出处。** 笔记要用 `from_source` 指向一篇 `source` 类型的笔记。说不出出处的内容不要写进来。

## 笔记格式

文件放在 `wiki/` 下（可以分子目录），文件名等于 `id`。

```markdown
---
id: network-effect            # 小写字母、数字、连字符；与文件名一致
title: 网络效应
type: mechanism               # 必须是 ontology.yaml 里的类型
domain: [business]            # 必须在 ontology.yaml 的 domains 里登记过
summary: 用户越多，产品对每个用户越有价值。   # 一句话
aliases: [网络外部性]
relations:
  instance_of: [feedback-loop]                 # 关系名: [目标笔记 id]
  constrained_by:
    - {to: attention, note: 用户注意力有上限}    # 需要说明时用这种写法
  from_source: [some-book]
---

正文用自己的话写，提到别的笔记时用 [[note-id]] 或 [[note-id|显示文字]]。
```

类型怎么选、关系怎么选，定义和判定标准都在 `schema/ontology.yaml` 里，写笔记前先读它。
