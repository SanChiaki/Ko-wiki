# 给 agent 的说明

<!-- ko-wiki:start（把 Ko-wiki 接进别的项目时，只需要把这一段并进那个项目自己的 AGENTS.md） -->
## Ko-wiki 知识库

这个项目带有 Ko-wiki：一个由 agent 维护的个人知识库。它的规则、手册和工具都在 `kowiki/` 文件夹里；知识库本身全局只有一份，不在这个项目里。

只有在下面这些事情上才用到它，其他工作不受它的规则约束：

- 人要你把一份资料学进知识库。
- 人问的问题可能在知识库里有答案，或者要你参考知识库做决定。
- 人要你给知识库做体检。
- 人要你访谈专家、整理决策卡（DORA 访谈）。

遇到这些事，先完整读 `kowiki/AGENTS.md`，再照里面指的手册做。用 `python3 -m kowiki where` 找到知识库的位置。支持 skill 的 harness 可以直接用 `kowiki/skills/` 下的四个 skill：`kowiki-ingest`、`kowiki-query`、`kowiki-lint`、`kowiki-interview`。它们已经链接到通用的 `.agents/skills/` 和 Claude Code 的 `.claude/skills/`。
<!-- ko-wiki:end -->

## 本仓库自己的规则

这个仓库就是 Ko-wiki 本身。改 `kowiki/` 里的工具后运行 `python3 -m unittest discover -s kowiki/tests`。`kowiki/AGENTS.md`、`kowiki/protocols/` 和 `kowiki/template/schema/ontology.yaml` 的改动需要人审批。改标准本体时必须把它的 `version` 加一，并把 `kowiki/tests/fixtures/mini/schema/ontology.yaml` 换成同样的内容；版本号不变，已有的知识库就不会自动更新。
