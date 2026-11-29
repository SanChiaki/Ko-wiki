# Ko-wiki

个人全局知识库，按 Andrej Karpathy 的 [LLM Wiki](https://gist.github.com/karpathy/442a6bf555914893e9891c11519de94f) 思路搭建，再加一层轻量本体。

## 理念

常见的做法是把资料丢给 LLM，每次提问时临时检索、临时拼答案，什么都不积累。这里反过来：**由 agent 把资料整理成一个互相链接的 markdown wiki，并一直维护它**。每学一份新资料，agent 会先评估它的可信度和价值并和人讨论，然后写摘要页、改写相关的实体页和概念页、标出和旧说法的冲突、更新总览。每次提问，agent 读的是整理好的 wiki，好的回答再存回 wiki。知识只整理一次，然后越积越厚。

- **人** 负责找资料、提问、判断什么重要。人几乎不亲手写 wiki，用 Obsidian 之类的工具阅读它。
- **agent** 负责所有的整理和维护：写页面、建链接、保持前后一致。这些琐事正是人坚持不下去的地方。

## 三层结构

1. **原始资料** `raw/`：只读，agent 不改。
2. **wiki** `wiki/`：agent 写的 markdown 页面，包括资料摘要、实体页、概念页、综述和总览。`derived/index.md` 是目录，`log.md` 是按时间的操作记录。
3. **规约**：`AGENTS.md` 是所有 agent 的统一入口，`protocols/` 下每个操作（ingest、query、lint 等）一份短手册。规约随使用由人和 agent 一起调整。

## 在 LLM Wiki 之上加了什么

每个页面的 frontmatter 里写明类型和关系，定义在 `schema/ontology.yaml`。`kowiki/` 是一组不调用 LLM 的命令行工具，对应原文里“可选的命令行工具”：

- 校验 agent 标的类型和关系有没有用错。
- 按规则推出新关系，最重要的一条是：**不同领域的两个页面属于同一个模式，就推出它们同构**，供跨领域类比和决策参考。推出的内容单独放在 `derived/`，每一条都带依据。
- 生成目录、体检、关键词搜索、导出关系图。

本体和工具是 wiki 的辅助，不是主体。把它们拿掉，剩下的仍然是一个完整可用的 LLM Wiki。`adapters/` 下的 MCP server 和 skill 是工具的可选薄包装。

## 快速开始

```
pip install -r requirements.txt
python3 -m kowiki validate
python3 -m unittest discover -s tests
```

然后让你的 agent 读 `AGENTS.md`。日常只有三句话：

- “把 raw/某某 学进来”
- 直接提问，例如“某某和某某有什么共通之处”
- “给知识库做一次体检”

用 Obsidian 打开仓库目录，就能边看边让 agent 改。

## 本体一览

11 个冻结的顶层类型：概念、实体、机制、模式、权衡、约束、方法、证据、决策、来源、综述。15 个关系，其中“特化”“组成”“同构于”可传递，“矛盾”“对比”“同构于”对称。3 条推理规则，最重要的一条是：**不同领域的两篇笔记属于同一个模式，就推出它们同构**。完整定义见 `schema/ontology.yaml`。

## 治理

顶层类型冻结，`validate` 会拦住任何增删。新的子类型需要 agent 在 `proposals/` 里提案，列出至少 5 篇会改用它的现有笔记，由人审批。`lint` 会报告实例过少的子类型，提示合并。建议在 GitHub 上给 `schema/`、`protocols/`、`AGENTS.md` 配置 CODEOWNERS 和分支保护，让这些文件的改动必须经人审批。
