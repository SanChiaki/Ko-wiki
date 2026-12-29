# 出稿纠错、回看与中断恢复

普通出稿可以继续使用原有的 [命令和工具](portable-agent.md)。不需要改变 Agent 定义。短稿无须开检查点。资料结构提示、局部修订、诊断统计和中断恢复各自独立。

## 只修订被退回的部分

`record` 整批成功才会保存。失败回执可能含 `issues` 和 `repair`。前者是出错项在本批中的位置，从 1 开始。后者只在当前运行保留一份未提交的请求，包含本批编号、记录 id、失败项的有限预览和已知的后续引用位置。`dependents` 只追踪显式 `refs`，不能替代整批复验。

例如，某批第 2 项的单元格地址错误。可提交完整 `items`，也可用失败回执中的 `repair.id` 局部修改。

```json
{"tool":"record","repair":"本批编号","replace":{"2":{"id":"value","label":"原始取值","cell":"T1!B2"}}}
```

每个替换值为一条完整记录。也可给出按顺序插入的完整记录数组，例如把一条记录换成前置判断和本项判断。`[]` 代表从未提交的候选中移除该项。其余位置按原批次编号处理。所有记录按新顺序整批重验，仍受 1 至 64 项及原有引用、范围和容量限制。不会擅自补值、补前置判断或改动已登记事实。

- 旧批次不能直接用于出稿。新一批提交、打开资料或调整实例后，旧修订编号失效。可以先 `inspect` 核对实际标识。
- 涉及外部技能、缺少所需索引、逐行核算或多件绑定时，沿用原来的完整提交方式。无需为给定的简单事实创建判断。
- 首稿后新开明细才需要实例索引时，普通新稿可以首次建索引。已经生效的对象和分组不会被替换。新证据或索引要经过编辑、续写或 `{"tool":"edit","refresh":true}` 重新回读，才能完成交付。仅翻阅资料不改动旧工作稿。

## 回看实际依据

`job.inputs.tables` 中的 `structure` 只提示重复表头的列字母、行宽差异计数和原行样例。按授权原件核对物理位置。程序不会据此移动一列、补零或中止整份任务。`cellState` 区分读取器返回的空格值 `blank` 与原行缺少该位置 `absent`。文件格式本身可能已经补齐了空白。超出表头宽度的值不会自动成为 SQL 列。

SQL 单值保留完整内容，过大时会明确退回。`queryBasis` 说明 SQLite 报告读了哪些内容。`columnsRead` 表示读到物理列，可能仅用于筛选、排序。`rowSet` 表示只有行集依据，计数仍可以使用，不能将常量当作源列取值。工具核验无法证明业务含义。`complete` 表示这一查询的行集是否取完，受查询本身及最多 40 行的窗口限制。`partial` 和 `previewOnly` 表示展示有省略。

普通模式用 `{"tool":"inspect","record":"q"}` 回看记录。多行或多列结果可按 `readRows` 或以下请求查看。

```json
{"tool":"inspect","record":"q","offset":0,"column":0}
```

按 `window.next` 翻页，`offset` 和 `column` 从 0 开始，分别指已登记结果中的行和列。`longCells` 列出的单元格可用对应行列加 `start:0` 分段读取。运行时在原输入上只读重查，并比对原结果摘要。原结果无法复核会明确提示。更大范围要另行限定列与原行查询。绑定交付的 `inspect` 仍专用于核对成品文件。

## 需要跨进程恢复时

以下命令使用当前会话作答。示例假设已有经授权的正式版和本次输入。试做版仍要显式加 `--trial`。不启用检查点时，不额外保存中间工作稿。

```sh
python -m kowiki.agent run --agent agent.json --pin "$PIN" --host \
  --scope "本次复核" --input input.csv --out result \
  --checkpoint private-run --diagnostics counts-1.json
```

若中断，保持原定义、原件及顺序、范围、要求、样式、授权和宿主通道。改用原检查点，选择新的输出位置。

```sh
python -m kowiki.agent run --agent agent.json --pin "$PIN" --host \
  --scope "本次复核" --input input.csv --out resumed \
  --resume-checkpoint private-run --diagnostics counts-2.json
python -m kowiki.agent verify --agent agent.json --pin "$PIN" --dir resumed
```

- 普通新稿每轮完成后保存，核对过的文件和新增依据分开记录。中断时可能存在已发出但未收回的宿主请求。恢复后从最后保存的完整工具轮继续。已提交的工具请求不重发，不能保证中断前已发生的模型计费会被取消。
- 恢复沿用原轮次上限。上限耗尽且已有条件稿时，原预算可直接重导该稿，仍标为未完成，不调用模型。若需继续出稿，明确指定更大的 `--turns` 总数，已消费的轮次计入其中。上限耗尽且没有工作稿时，只能增加预算后继续。模型已经提交的结果只可重导，不能用恢复改成交付完成。
- `--from-run --ask` 用于围绕已有稿件提问或改稿。对话、逐行核算、多件绑定保持各自的版本与回读规则，不使用这套普通新稿检查点。工作台不会自动在用户机器上创建此目录。
- 检查点目录由受信宿主独占，含业务原文、模型提交内容、工作稿和历次暂存文件。与输入目录、成品及诊断分开。按原件权限保管和清理。摘要仅检测内容变化，不能鉴别身份。宿主在恢复前负责重新核对当前用户权限。不要载入来源不明的检查点。

Python 宿主先按当前授权创建新的 `Run`。同一任务的 `owner` 由宿主提供，包含稳定的账号及工作区范围。`resume=True` 从既有目录恢复，默认沿用保存的上限。确需改变总预算时，明确设置新 `Run` 的 `max_turns` 和 `keep_budget=False`。宿主继续使用原有回调，保存函数仅在该会话内有效。

```python
from kowiki.agent.checkpoint import session

with session(run, directory, owner=authorized_scope, resume=resume, keep_budget=True) as save:
    result = run.drive(invoke, on_step=save)
```

## 只需要统计时

单独指定 `--diagnostics counts.json` 即可。正常交付、用尽轮次和驱动捕获到宿主中断时都会尝试写入新文件。进程被强制终止时，最后一次导出可能来不及执行。Python 调用 `run.diagnostics()` 得到同样的内容。

`stop` 区分 `submitted`、`submitted_incomplete`、`host_interrupted`、`turn_limit`、`selection`、`clarification` 和仍在进行的 `open`。`firstPreview` 记录第一次成功回读的轮号。仅保存选案或出稿前暂停时该值为空。`unpreviewedRecords` 记录尚未进入最近稿件的记录数。`hostSeconds` 统计已得到答复的轮次中等待宿主的时间。中断尝试另在 `interruptions`，不与工具退回混算。预检、推理和重试可能已经包含在宿主时间内，不能重复相加。未知的尝试次数和用量不补零。提供方用量按原口径分列。

诊断只保留固定类别、计数和计时，排除模型原文、错误原文、文件名、路径及项目标识。传出前仍须依本地规则核对。要分享文本时只复制经过批准的统计，勿附 `state.json`、`run.json` 或成品文件。

## 在本地复核待核来源

`--diagnostics` 的 `pendingCauses` 只给出分类计数。`records` 统计有效待核记录，`judgments` 只统计其中的判断记录。同一决策在不同范围可以有多条记录。失效或已被替代的记录单列为 `inactive`，不据这些数字推算独立缺口个数。

需要定位到具体引用时，在受信环境对已有交付目录运行以下命令。无需重新请求模型或修改 Agent。

```sh
python -m kowiki.agent verify --agent agent.json --pin "$PIN" --dir resumed --explain
```

`impact.records` 按记录编号列出待核项和判断，包含直接引用页 `directPages`、所有关联页 `pages` 和待核上游 `pending.via`。沿编号逐项回查即可还原路径。未被页面引用的项保留空页列表。已登记的前置判断在 `prerequisites` 中按决策编号列出。只统计仍有效的实际引用。没有找到记录时保留空数组。

`referenced` 统计从页面直接引用沿有效记录可达的条目，并纳入实际成品复核列出的 `projectedRecords` 字段，去重后计数。标有 `projected` 的字段可能只出现在 Word 或 Excel 中，页面列表可以为空。引用路径遇到失效项时停止。

| 标记 | 可以从记录确定的事 |
| --- | --- |
| `local` | 本项待核，没有已记录的待核上游 |
| `upstream` | 本项原状态为提案，因待核上游传递而待核 |
| `mixed` | 本项已单独标为待核，也有待核上游 |
| `outside` | 已明确标注不适用，沿用原有复核状态 |
| `unknown` | 旧记录没有保留传递前状态，或上游已失效，不能区分 |
| `pending: null` | 该记录没有待核标记，仍需依本次要求确认可用范围 |

`sameIds`、`sharedIds`、`differentIds` 只比较两项声明的编号。不同分组的成员可能重叠，跨对象对照也可能合理。`projectInvolved` 表示有一端明确为项目级，`unspecified` 表示有一端没有声明。它们都不改变交付、审批或阻断状态。

`--explain` 的结果含本地标识，与交付件同等保管。文件已变化时，校验会列出变化并跳过该视图。未完成的稿件仍按原命令返回非零状态。
