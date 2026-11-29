# 操作日志

只追加，不修改。每条格式：`## [日期] 操作 | 对象`，下面写新建和修改了哪些笔记、留给人处理的事项。

## [2026-11-29] ontology | 新增关系 about（涉及）

- 人批准了提案 `proposals/about.md`，按其内容在 `schema/ontology.yaml` 加入关系 `about`：定义域证据、决策，值域实体。
- 测试夹具里的本体同步修改。没有新增规则或定义类。

## [2026-11-29] schema | 向 LLM Wiki 理念对齐

- 应人的要求重写了 `AGENTS.md`、`README.md` 和 ingest、query、lint 三份手册：wiki 是 agent 维护、给人读的文章；ingest 以更新已有页面为主；query 先读索引、好回答存回 wiki；lint 增加矛盾、过时、缺页、空白等检查。
- 本体新增顶层类型 `synthesis`（综述），用于总览、对比和存回的问答。这是对冻结列表的修改，由人在 PR 中审批。
- `lint` 把正文链接也算作连接；综述页以正文链接作为出处。
