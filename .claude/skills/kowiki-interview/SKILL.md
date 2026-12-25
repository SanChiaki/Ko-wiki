---
name: kowiki-interview
description: 资料复算后仍有影响交付的分歧时，借助 DORA 访谈专家并形成待审核的业务定义和经验。
---

阅读 `kowiki/AGENTS.md` 和 `kowiki/protocols/interview.md`。复用现有项目证据，选一个有反例或分歧的实际问题。一次只问一件事，保留原说法、改判、理由、例外和未决项。按需要使用 `kowiki/dora/card-template.yaml`。只有专家逐条确认的内容才可标为 confirmed，模拟访谈标明 simulation_only。

有学习目录与 `intake.json` 时，在仓库根目录运行 `.venv/bin/python -m kowiki.agent.authoring --dir "<学习目录>" status --summary`。统一学习使用根目录，工具会定位到对应的能力项目。对 `waiting` 中的分歧，按 `kowiki/skills/kowiki-learn/SKILL.md` 只记录专家明确提供的原话、身份和模拟状态。答完后沿用原授权继续学习。只有知识页时，不编造访谈或候选。

独立访谈卡片项目使用 `python3 -m kowiki dora check --dir 访谈目录` 和 `python3 -m kowiki dora merge --dir 访谈目录`。将核实后的通用内容整理为候选，重新试用和回放。访谈结束不自动发布或更新项目锁。
