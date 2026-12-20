# propose-type：提议修改本体

**输入**：你在 ingest 或 lint 时反复遇到现有类型或关系装不下的情况。
**输出**：`proposals/` 下的一份提案。你不修改 `schema/ontology.yaml`，也不在 `schema/local.yaml` 里加类型和关系。

## 先确认真的需要

大多数“不够用”其实是没用对。提案之前逐条检查：

- 现有类型加一个正文说明能不能解决？能就不提。
- 是不是只有一两篇笔记需要？是就不提，先用更宽的父类型。
- 想加的是顶层类型吗？顶层类型已冻结，不接受提案。只能提议某个顶层类型下的子类型。

## 准入门槛

新子类型必须满足：库里已经有至少 `governance.new_type_min_instances` 篇（当前是 5 篇）笔记会改用它。先有实例，再有类型。

## 步骤

1. 复制 `proposals/_template.md` 为 `proposals/你的类型名.md`。
2. 填写：
   - `proposed`：新类型或新关系的 id。
   - `kind`：`type` 或 `relation`。
   - `parent`：父类型（提议类型时必填）。
   - `candidates`：会改用它的现有笔记 id 列表。
   - 正文：判定标准是什么；为什么父类型不够用；有了它之后能多做什么校验或推理。说不出最后一点，就不该提。
3. 运行 `python3 -m kowiki wiki lint`，确认没有 `proposal-*` 警告。
4. 在 `log.md` 追加一条记录，然后停下。不要提前按新类型写笔记。

## 审批之后（由人做，或人明确指示后再做）

批准：人把类型加进知识库的 `schema/local.yaml`（只对这个知识库生效，工具升级不会动它），把提案的 `status` 改为 `accepted`，再安排 agent 把 `candidates` 里的笔记改过去。
拒绝：`status` 改为 `rejected`，在正文写明理由，提案留档，避免以后重复提。

## 定期修剪

`lint` 报出 `type-underused` 的子类型，由人决定并回父类型。合并时把相关笔记的 `type` 改成父类型，再从 `schema/local.yaml` 删除该子类型。

## 想改标准本体

觉得某个改动对所有知识库都该生效（比如新增一个通用关系），那是对 Ko-wiki 本身的修改：在 Ko-wiki 仓库里改 `kowiki/wiki/template/schema/ontology.yaml` 并把 `version` 加一，由人审批合入。之后各知识库会在工具升级时自动拿到它。
