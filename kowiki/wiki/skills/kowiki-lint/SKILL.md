---
name: kowiki-lint
description: 给 Ko-wiki 知识库做体检：校验、查孤立页面和缺出处，再人工检查矛盾、过时、缺页和空白，列出需要人决定的事项。用户说“体检一下知识库”“检查知识库”“清理一下 wiki”时使用。
---

# Ko-wiki 体检

如果用户指定了新版学习目录，先看 `docs/full-study.md`，仅在该批次 `knowledge/` 范围内执行 `python3 -m kowiki wiki --root "<学习目录>/knowledge" validate`。核对索引、推断、矛盾、待印证与未读的内容。用 `python3 -m kowiki.agent.authoring --dir "<学习目录>" impact` 反查直接引用和下游决策。对比获准的新快照时加 `--wiki "<对比库>"`，变化项须复核。未经授权不改页，不切换到个人库。

明确要求操作原有全局知识库时，按以下步骤执行。

1. 读 `kowiki/wiki/AGENTS.md`。
2. 运行 `python3 -m kowiki wiki where` 找到知识库目录。找不到就问人，不要猜。
3. 完整读 `kowiki/wiki/protocols/lint.md`，按步骤做。工具报出来的只是一半，矛盾、过时、缺页、空白要靠你读页面去发现。
4. 不要删除页面，不要改本体。这两件事列进清单交给人。

命令要在包含 `kowiki/` 文件夹的目录下运行。
