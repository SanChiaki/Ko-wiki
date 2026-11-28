---
name: kowiki
description: 操作 Ko-wiki 个人知识库：把资料学进来、补关系、回答问题、体检、提议新类型。用户提到知识库、笔记、学习某份资料、跨领域类比时使用。
---

# Ko-wiki

规则不在这里。先读仓库根目录的 `AGENTS.md`，再读 `protocols/` 下对应操作的手册，然后照做：

- 学习新资料：`protocols/ingest.md`
- 补关系、找跨领域联系：`protocols/link.md`
- 回答问题、辅助决策：`protocols/query.md`
- 体检清理：`protocols/lint.md`
- 提议新类型：`protocols/propose-type.md`

每次改动 `wiki/` 之后必须运行 `python3 -m kowiki validate`，通过后再运行 `python3 -m kowiki infer` 和 `python3 -m kowiki index`。
