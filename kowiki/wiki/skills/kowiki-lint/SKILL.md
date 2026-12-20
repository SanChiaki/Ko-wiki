---
name: kowiki-lint
description: 给 Ko-wiki 知识库做体检：校验、查孤立页面和缺出处，再人工检查矛盾、过时、缺页和空白，列出需要人决定的事项。用户说“体检一下知识库”“检查知识库”“清理一下 wiki”时使用。
---

# Ko-wiki 体检

这个 skill 不含规则，只负责把你带到规则那里。

1. 读 `kowiki/wiki/AGENTS.md`。
2. 运行 `python3 -m kowiki wiki where` 找到知识库目录。找不到就问人，不要猜。
3. 完整读 `kowiki/wiki/protocols/lint.md`，按步骤做。工具报出来的只是一半，矛盾、过时、缺页、空白要靠你读页面去发现。
4. 不要删除页面，不要改本体。这两件事列进清单交给人。

命令要在包含 `kowiki/` 文件夹的目录下运行。
