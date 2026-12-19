---
name: kowiki-interview
description: 用 DORA（决策、对象、关系、动作）做专家访谈：先根据文档和历史方案起草决策卡请专家逐条改，再一问一答补空白，逐条确认后合并进项目的本体（对象、链接、动作、函数）和作业层（决策）。用户说“访谈专家”“做 DORA 访谈”“整理决策卡”“把专家经验问出来”时使用。
---

# DORA 专家访谈

这个 skill 不含规则，只负责把你带到规则那里。

1. 读 `kowiki/AGENTS.md`（完整规则），再完整读 `kowiki/protocols/interview.md`，按步骤做。
2. 决策卡放在项目的 `dora/cards/` 下，从 `kowiki/dora/card-template.yaml` 复制；完整例子是 `kowiki/dora/example-cabinet-reuse.yaml`。定义分两层：本体 `dora/ontology.yaml` 只有对象类型、链接类型、动作类型、函数，所有 Agent 共用；决策放在上面的作业层 `dora/jobs.yaml`，按五问（定什么、往哪偏、要说服谁、看哪些依据、怎么选）写，只引用本体。例子是 `kowiki/dora/example-ontology.yaml` 和 `example-jobs.yaml`。卡片引用本体里已有的东西，不重新定义；没有的作为缺口提议，人点头后再补。每个站跑决策的结果记在 `dora/records/`，模板 `kowiki/dora/record-template.yaml`。
3. 一次只谈一个决策点，30 分钟以内；一次只问一个问题，绑在真实案例上问。
4. 收尾必须请专家逐条确认，之后才能把 `status` 改为 `confirmed`。
5. 每次改完卡片运行 `python3 -m kowiki dora check`；合并用 `python3 -m kowiki dora merge`，报告给人看，人点头后才能把两份草稿改名为 `dora/ontology.yaml` 和 `dora/jobs.yaml`。
6. 访谈记录脱敏后按 `kowiki/protocols/ingest.md` 学进知识库，收工前通过 `validate`、`infer`、`index`。

命令要在包含 `kowiki/` 文件夹的目录下运行；决策卡不在 `./dora` 时加 `--dir 路径`。
