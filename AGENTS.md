# Ko-wiki 仓库说明

<!-- ko-wiki:start -->
在使用 Ko-wiki 学习历史资料、制作交付件、回放或访谈前，先读 [项目使用规则](kowiki/AGENTS.md)。技能以 `kowiki/skills/` 为准，修改时同步到 `.agents/skills/` 与 `.claude/skills/`。两个客户端使用普通文件，便于 Windows 在禁用符号链接时读取。项目目标、资料、候选与版本锁都属于具体项目。

从 Agent 会话执行学习、试做、出稿、调查或评测时，由当前会话完成推理。使用 [逐轮作答](docs/full-study.md#当前会话如何逐轮作答) 的 `--host`，已有 JSONL 接入时可用 `--stdio`。不要另起模型进程或切换 Harness。

只有用户要求维护或查询 Markdown 知识库时，才使用 [Wiki 应用说明](kowiki/wiki/AGENTS.md) 和 `python3 -m kowiki wiki`。项目工具不要求创建全局知识库。
<!-- ko-wiki:end -->

## 开发和评审

先读 [Agent、工作区与 Studio 的边界](docs/architecture.md)。局部改动先在仓库根目录用 `python3 -IB ci/quick.py` 跑相关回归。已提交的分支可加 `--base origin/main`。用 `--list` 预览并核对范围，漏选时按文档补跑单项。修复后优先复跑失败项，不重复跑本地全量。

- 业务能力要有脱离 Studio 的调用路径。先实现独立调用与测试，再接入网页。Agent 负责学习与执行，评测器负责独立验收，工作区负责权限、版本和持久化。
- Studio 负责交互、展示、会话和请求转发。模型提示、工具决策、结果推导、文件生成、自动补答和评分逻辑都要留在可独立调用的模块。构建向导和工作台共用同一份结果。
- 新增 Agent 运行或评测行为时，补齐双入口对照和失败测试。页面改进要能通过桌面浏览器真实操作。模型不可用时保留已确认版本，明确显示失败。
- 评审检查规则本身的变更时，检查对应的越界反例。禁止为单个示例、站点或验收答案增加分支，禁止为通过测试删减检查或自动采纳模拟访谈。

- 合入前核对 PR 最新提交的 GitHub CI 完整结果。没有可用 CI 时，按文档在最终版本上跑一次完整验证。示例、文档和公开测试只使用合成资料。
- 对 `kowiki/AGENTS.md`、`kowiki/protocols/` 及 Wiki 应用的对应规则、协议和标准模板的更新要经过人工审批。标准模板现在位于 `kowiki/wiki/template/schema/ontology.yaml`。更改其内容时增加版本号，并同步 `kowiki/tests/fixtures/mini/schema/ontology.yaml`。
- 不得把用户的实际项目、模型日志、原始对照或私有路径提交到本仓库。
