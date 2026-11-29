# Ko-wiki

个人全局知识库：沿用 Andrej Karpathy 的 LLM Wiki 思路（由 agent 把资料整理成互相链接的 markdown 笔记），再加一层轻量本体，让不同领域的知识可以被机器对齐，从而推出跨领域的同构，辅助决策。

## 设计

分四层，越往下越核心，上面的层删掉不影响下面的层。

1. **数据层**：`wiki/` 里的 markdown 笔记，frontmatter 写类型和关系；`schema/ontology.yaml` 定义有哪些类型、关系和推理规则。
2. **规约层**：`AGENTS.md` 是所有 agent 的统一入口，`protocols/` 下每个操作一份短手册。
3. **工具层**：`kowiki/`，一组不调用 LLM 的命令行工具（校验、推理、索引、体检、搜索、导图）。同样的输入永远得到同样的输出。
4. **适配层**（可选）：`adapters/` 下的 MCP server 和 skill，只是工具层的薄包装。

## 分工

- **agent** 负责读资料、写笔记、标注类型和关系、提议新类型。
- **工具** 负责校验 agent 写得对不对，并按规则推出新关系。推出的内容单独放在 `derived/`，每一条都带着依据。
- **人** 负责往 `raw/` 放资料、审笔记、审批本体的修改。

## 快速开始

```
pip install -r requirements.txt
python3 -m kowiki validate
python3 -m unittest discover -s tests
```

然后让你的 agent 读 `AGENTS.md`，对它说“把 raw/某某 学进来”。

## 本体一览

10 个冻结的顶层类型：概念、实体、机制、模式、权衡、约束、方法、证据、决策、来源。15 个关系，其中“特化”“组成”“同构于”可传递，“矛盾”“对比”“同构于”对称。3 条推理规则，最重要的一条是：**不同领域的两篇笔记属于同一个模式，就推出它们同构**。完整定义见 `schema/ontology.yaml`。

## 治理

顶层类型冻结，`validate` 会拦住任何增删。新的子类型需要 agent 在 `proposals/` 里提案，列出至少 5 篇会改用它的现有笔记，由人审批。`lint` 会报告实例过少的子类型，提示合并。建议在 GitHub 上给 `schema/`、`protocols/`、`AGENTS.md` 配置 CODEOWNERS 和分支保护，让这些文件的改动必须经人审批。
