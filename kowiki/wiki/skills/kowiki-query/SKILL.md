---
name: kowiki-query
description: 从 Ko-wiki 知识库里回答问题或辅助决策：先读索引，再读页面，找跨领域类比，带出处作答，有价值的回答存回知识库。用户问“知识库里怎么说”“我学过的东西里有没有相关的”，或做决定前想参考已有知识时使用。
---

# 查询 Ko-wiki

如果用户指定了新版学习目录，先看 `docs/full-study.md`，仅在该批次 `knowledge/` 范围内执行 `python3 -m kowiki wiki --root "<学习目录>/knowledge" search "关键词"`。从索引到来源页核对原始位置，再用完整学习状态的 `knowledgeTrace` 查决策引文。区分知识说明、专家待核项和正式发布的规则。未经授权不改页，不切换到个人库。

明确要求操作原有全局知识库时，按以下步骤执行。

1. 读 `kowiki/wiki/AGENTS.md`。
2. 运行 `python3 -m kowiki wiki where` 找到知识库目录。找不到就问人，不要猜。
3. 完整读 `kowiki/wiki/protocols/query.md`，按步骤做。要点：先读知识库的 `derived/index.md`，再打开页面读正文；论点后面标出依据的页面；库里没有的内容要明说。
4. 只读不写时不需要跑任何命令。把回答存成了页面，才需要 `python3 -m kowiki wiki validate`、`infer`、`index`。

人是在另一个项目里顺口问的时候，回答完就回到原来的工作，不要顺手整理知识库。
