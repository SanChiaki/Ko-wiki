# 规约和工具的变更记录

这里记的是 Ko-wiki 本身（规则、手册、本体模板、工具）的改动。知识库的操作日志在知识库目录的 `log.md` 里。

## [2026-11-29] ontology | 新增关系 about（涉及）

- 人批准了提案 `proposals/about.md`，按其内容在 `schema/ontology.yaml` 加入关系 `about`：定义域证据、决策，值域实体。
- 测试夹具里的本体同步修改。没有新增规则或定义类。

## [2026-11-29] schema | 向 LLM Wiki 理念对齐

- 应人的要求重写了 `AGENTS.md`、`README.md` 和 ingest、query、lint 三份手册：wiki 是 agent 维护、给人读的文章；ingest 以更新已有页面为主；query 先读索引、好回答存回 wiki；lint 增加矛盾、过时、缺页、空白等检查。
- 本体新增顶层类型 `synthesis`（综述），用于总览、对比和存回的问答。这是对冻结列表的修改，由人在 PR 中审批。
- `lint` 把正文链接也算作连接；综述页以正文链接作为出处。

## [2026-11-29] schema | 增加资料评估机制

- 应人的要求再次对照 LLM Wiki 原文。原文把选资料交给人，ingest 时 agent 要先和人讨论要点，人可以全程参与，也可以批量放手。此前的手册只有一句“把要点说给人听”，没有评估，也没有区分这两种模式。
- `protocols/ingest.md` 增加评估（五个问题、可信度、录入档位）、讨论和收尾复核三步，以及逐份、批量两种模式。
- 本体里 `source` 类型新增必填字段 `credibility` 和 `verdict`，由 `validate` 检查。这是对本体的修改，由人在 PR 中审批。
- `lint` 新增 `weak-source`；索引里每个页面标出依据几份资料，资料摘要页标出可信度。

## [2026-11-29] schema | 目录结构改造：一个 kowiki 文件夹，知识库全局一份

- 应人的要求改造目录，方便和其他项目结合使用。规则、手册、工具、skill、本体模板全部收进 `kowiki/` 一个文件夹；项目外层只留很薄的 `AGENTS.md` 和 `CLAUDE.md`。
- 知识库（`raw/`、`wiki/`、`schema/`、`derived/`、`proposals/`、`log.md`）不再放在仓库里。人决定它全局只有一份。工具按 `--root`、环境变量 `KOWIKI_HOME`、记住的位置、当前目录的顺序去找。新增 `init` 和 `where` 两个命令。
- 原来的一个总 skill 换成三个：`kowiki-ingest`、`kowiki-query`、`kowiki-lint`。它们不含规则，只指向 `kowiki/AGENTS.md` 和手册。
- 本体内容没有变，只是文件挪到了 `kowiki/template/schema/ontology.yaml`，新建知识库时复制过去。
- 这份文件原来是仓库根目录的 `log.md`，现在改作规约和工具的变更记录。
