---
name: kowiki-ingest
description: 把一份资料学进 Ko-wiki 知识库：先评估可信度和价值，和人讨论，再写摘要页并改写相关页面。用户说“把这个学进去”“录入这份资料”“记到知识库里”时使用。
---

# 把资料学进 Ko-wiki

这个 skill 不含规则，只负责把你带到规则那里。

1. 读 `kowiki/wiki/AGENTS.md`（完整规则：两个位置、四条铁律、页面格式）。
2. 运行 `python3 -m kowiki wiki where` 找到知识库目录。找不到就问人，不要猜。
3. 完整读 `kowiki/wiki/protocols/ingest.md`，按步骤做。默认是逐份模式：评估完、把建议讲给人听之后要停下等人回话。
4. 资料不在知识库的 `raw/` 里时，先请人确认，再把它复制进去。
5. 收工前必须依次通过：`python3 -m kowiki wiki validate`、`infer`、`index`。

命令要在包含 `kowiki/` 文件夹的目录下运行。
