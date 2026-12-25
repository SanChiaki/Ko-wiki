---
name: kowiki-ingest
description: 旧的 Markdown 知识录入入口。复用 kowiki-learn 的纯知识模式，保留显式维护原有全局库的操作。
---

阅读 `kowiki/skills/kowiki-learn/SKILL.md`。默认按其授权与续学流程，用 `init --materials` 并附加 `--mode knowledge`。新知识写入学习目录内的 Wiki。想让 Agent 一并判断是否能学会交付时，使用 `kowiki-learn` 的自动模式。

只有用户明确要求维护原有全局库时，阅读 `kowiki/wiki/AGENTS.md` 和 `kowiki/wiki/protocols/ingest.md`，用 `python3 -m kowiki wiki where` 确认目标。按规约逐份讨论或明确授权批量处理，复制原件前确认。完成后依次校验、推理、更新索引。不得自动把项目资料写入全局库。
