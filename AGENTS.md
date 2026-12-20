# Ko-wiki 仓库说明

<!-- ko-wiki:start -->
在使用 Ko-wiki 学习历史资料、制作交付件、回放或访谈前，先读 [项目使用规则](kowiki/AGENTS.md)。技能入口位于 `kowiki/skills/`，已链接到 `.agents/skills/` 与 `.claude/skills/`。项目目标、资料、候选与版本锁都属于具体项目。

只有用户要求维护或查询 Markdown 知识库时，才使用 [Wiki 应用说明](kowiki/wiki/AGENTS.md) 和 `python3 -m kowiki wiki`。项目工具不要求创建全局知识库。
<!-- ko-wiki:end -->

## 开发和评审

- 在仓库根目录运行 `python3 -m unittest discover -s kowiki/tests`。示例、文档和公开测试只使用合成资料。
- 对 `kowiki/AGENTS.md`、`kowiki/protocols/` 及 Wiki 应用的对应规则、协议和标准模板的更新要经过人工审批。标准模板现在位于 `kowiki/wiki/template/schema/ontology.yaml`。更改其内容时增加版本号，并同步 `kowiki/tests/fixtures/mini/schema/ontology.yaml`。
- 不得把用户的实际项目、模型日志、原始对照或私有路径提交到本仓库。
