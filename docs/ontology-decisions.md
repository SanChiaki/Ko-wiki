# 用一套本体表达决策

站点方案的电源线数量是一个例子。现网有四根，不代表能利旧四根。现场核验、客户许可和估算口径都会影响结论。一份方案可能需要在缺少完整现场信息时先给出带假设的结果。详细设计会取得新的证据。

| 问题 | 在哪里表达 |
| --- | --- |
| 什么叫电源线规格 | 共享模块 `infrastructure.CableSpecification` |
| 方案阶段如何使用它 | `solution.CableResourceSummary` 汇总某个范围的资源，关联到共享规格 |
| 哪个判断需要复核 | `solution.CableReuseAssessment` 是普通 Object，`role: decision` 标明业务用途 |
| 判断如何影响交付 | Link 从评估指向工程量估算，再指向方案交付件 |
| 怎样理解未知、禁用、例外和权衡 | 有出处的 Markdown Method，`applies_to` 指向完整对象名 |
| 有哪些计算和可执行动作 | Function 和 Action 描述接口，宿主提供可信实现、身份和权限 |
| 这次为什么这样估 | 带证据、作用域、版本锁和前提记录号的项目实例 |

一次临时推理无需建模。当一个结论要跨环节引用、独立审批、追溯或修订时，再定义相应的对象。模型可自行安排分析顺序。工具不会把 Method 编译成判断树，不会执行文档中的代码，也不依赖模型服务。

本页介绍独立模块、方法和受控决策记录。需要同时组织统计、事实、不同作用域的判断和缺口时，另见[交付评审稿](workflow.md)。

## 先跑通一个项目

在仓库根目录运行，使用 Python 3.9+ 和 `kowiki/requirements.txt`。所有演示均使用自造数据。默认在临时目录运行，指定 `--out` 可保留完整项目。

```sh
P=$(mktemp -d)
python3 -m examples.power_cable --out "$P"
python3 -m kowiki decision check --dir "$P" --registry "$P/registry"
python3 -m kowiki decision show --dir "$P" --registry "$P/registry" --project DEMO --id approved-1
python3 -m kowiki decision impact --dir "$P" --registry "$P/registry" --project DEMO --source survey
python3 -m kowiki ontology view --dir "$P" --registry "$P/registry" --lock baseline --project DEMO --out "$P/decisions.html"
python3 -m kowiki decision export --dir "$P" --registry "$P/registry" --project DEMO --lock baseline --scope scenario:T1 --output solution.SolutionDeck
```

打开 `decisions.html`，从一条记录的输入追到其交付去向。带算式和假设推演的独立演示见[本体浏览器](ontology-view.md)。

[示例宿主](../examples/power_cable.py) 在内存里模拟审核与受控调用。`approved-1` 预计新增三根。新增勘测证据后，`approved-2` 将其修订为两根。同一条新记录也可按 `电源线工程量估算` 导出。`export` 给出可供方案或下游程序引用的 JSON，包含记录号、理由和证据。它不绘制 PPT，也不产生订单。

## 逐步接入

### 从访谈或已有定义起步

下面是独立于上面演示的第二个临时目录。也可以直接编写模块和 Method，跳过访谈。新业务先独立整理历史交付件中的承诺和输入映射，再检索已有定义。区分直接取值、确定性计算、带权衡的决定和暂时无法解释的结果。把会改变结论且缺少证据的分歧带到 [DORA 访谈](../kowiki/protocols/interview.md)。

```sh
W=$(mktemp -d)
E=kowiki/dora/power-cable
cp -R "$E/solution" "$W/project"
R="$W/releases"
D="$W/project"
python3 -m kowiki dora check --dir "$D" --json
python3 -m kowiki dora merge --dir "$D"
```

打开 `$D/proposal/`。如果想生成第二份提案，给 `merge` 指定新的 `--out` 路径，避免覆盖已整理的内容。

| 文件 | 审查重点 |
| --- | --- |
| `ontology.yaml` | 本地对象名与导入边界、单位、关系、动作写入和提交条件。决策的 `properties` 对应实例里的 `result` |
| `methods/*.md` | 可直接阅读和改写的专家判断、反例、信息缺失时的处理与来源。经验变了可以单独发布 |
| `review.yaml` | 项目内部的原始基线、确认卡、被移除的条目和改判。禁止整包复制到共享库 |
| `project-notes.md` | 仅有项目级规则时生成，供项目内核对。要由项目的证据和宿主策略落实 |
| `report.md` | 发布前须处理的歧义与已有定义差异 |

卡片里的 `object_type` 是局部名称。关系条目应显式给稳定 `id`，`requires` 引用该标识。无标识的旧卡按内容生成标识，改写前要给它固定名称。同文不同条件的规则分别保留。被引用的条件不唯一、未定义或只有项目效力时，工具会阻止直接发布提案。不能为了通过检查删去真实的前提。

检查草稿中的案例、属性来源、动作和规则的 `source` 或 `sources`，避免夹带隐私或把局部限制提升到共享模块。模拟访谈禁止冒充真实确认。`review_required` 是审查提示和发布检查项。处理完歧义并得到批准后，再整理可发布的副本。原件保留。全局 Wiki 仍按自身的域、摘要、出处、校验规则维护，项目命令不自动写入个人知识库。

### 由人审核后发布，按项目显式选用

以下审批代号只用于演示。生产中由仓库权限或可信发布服务控制谁能写发布目录与版本锁。`--approved-by` 记录归属，不能验证人的身份。

```sh
for src in "$E/infrastructure.yaml" "$D/proposal/ontology.yaml" "$D/proposal/methods/cable-reuse.md"
do
  python3 -m kowiki ontology publish "$src" --registry "$R" --version 1.0.0 --approved-by demo
done
python3 -m kowiki ontology lock --dir "$D" --registry "$R" --lock baseline solution@1.0.0 --method solution.cable-reuse@1.0.0
python3 -m kowiki ontology context --dir "$D" --registry "$R" --lock baseline --output solution.SolutionDeck
python3 -m kowiki ontology context --dir "$D" --registry "$R" --lock baseline --object solution.CableReuseAssessment
```

模块是带 `module` 的 YAML。`objects` 为映射，`links`、`functions`、`actions` 为列表。属性支持 `string`、`integer`、`number`、`boolean`、`array`、`object` 和 `required`。属性类型和单位由对象的所有者定义。同模块引用用局部名，跨模块引用用 `模块.名称`，并在 `imports` 指定准确版本。`is_a` 继承不能覆盖已有属性。模块名和方法页 id 使用小写字母、数字和连字符。

Method 是带 YAML frontmatter 的 Markdown。下例可供没有卡片的项目直接起草。引用 Wiki 资料时保留其来源页面和版本。发布前先核实这些出处。

```markdown
---
module: solution
id: cable-reuse
type: method
applies_to: [solution.CableReuseAssessment]
---
评估现网资源时要分清现有数量、技术适配和许可范围。缺失值保留为未知。
依据为合成案例 EX-01 第一次复核记录。
```

已有全局 Wiki 的 `type: method` 页面可以在通过 Wiki 校验后直接作为发布源，无须改动原页。给 `ontology publish 页面.md` 额外传 `--module solution --applies-to solution.CableReuseAssessment`，生成带原文摘要与 `from_source` 出处的独立快照。仅显式指定的页面会被读取，不跟随全局 Wiki 自动更新。

`context` 通过 `role: output` 的 Link 和动作的 `outputs` 反查决策，返回定义、相关对象、动作、规则和适用的已锁定方法。没有返回候选时，先核实输出名和关系。它不会把未知解释成零，也不会从单个样本推断企业政策。

### 声明动作的读写范围

动作的 `does` 用业务语言描述触发条件、处理方式和例外。`reads` 可列出本动作读取的属性，`criteria` 引用的校核也能贡献读取字段。`result_fields` 表示交付中要记录的属性或决策结果，`outputs` 保留便于阅读的交付名称。例如盘点差异需要记录在复核单上时，可这样声明一个动作。

```yaml
id: flag-review
label: 标记待复核
does: 同批次差额超出允许范围时，记录复核原因。缺少实盘数时保留待核状态。
reads: [Batch.booked, Batch.counted, Batch.limit]
result_fields: [ReviewNote.reason]
outputs: [盘点复核单]
only_outputs: true
```

示例假设上述对象和属性都已定义。字段路径由所属模块解析。学习时只接受输入对象或前置决策的读取字段，以及输出对象或本决策的结果字段。没有充分依据时可留空。记录交付内容不授予修改源对象的权限。实际修改和新建仍分别使用 `edits` 与 `creates` 并由宿主授权。

### 提出决策并留下依据

```sh
python3 -m kowiki decision propose "$E/draft.yaml" --dir "$D" --registry "$R" --project DEMO
python3 -m kowiki decision check --dir "$D" --registry "$R" --project DEMO
python3 -m kowiki decision show --dir "$D" --registry "$R" --project DEMO --id estimate-1
```

这里得到一条可复核的草稿。结构检查通过时 `ok` 为真，但草稿的 `effective` 仍为假。检查退出码 0 表示结构检查通过，1 表示存在问题，2 表示拒绝执行或参数错误。

- [记录样例](../kowiki/dora/power-cable/draft.yaml) 的 `scope` 区分项目、批次、场景、站点或其他对象。用足以标明业务粒度的稳定标识。不同版本的方案如果要并行生效，应在作用域中明确区分。
- `records/*.yaml` 的根包含 `project` 与 `records` 列表，`lock` 可在文件级或记录级声明。一个修订使用一个新 `id`。前提 `premises` 和替代关系 `supersedes` 只在本项目解析。证据写清 `source`、`version` 和 `location`。可再带 `property`、`unit`、`value`、原始值和对象标识。多条观察可以并置，冲突留待核实。
- 结论字段放在 `result` 内。`rationale`、`assumptions`、`uncertainties`、`methods` 和 `reviewed_by` 等是项目记录信息。`methods` 列出实际引用的 `模块.页面@版本`。只有草稿可以直接由 CLI 追加。
- 宿主用 `kowiki.decisions.append` 追加 `confirmed` 或 `revoked`，传入已验证的当前操作者和 `Host`。先前生效的结论在新草稿提出时仍然保留。新版本确认或撤销以后，依赖原版本的结果会标记为需要复核。用 `decision impact --project DEMO --id approved-1` 查直接和间接引用，也可按来源检索。按来源检索给出受影响候选，工具不会自行改动历史。
- `decision export` 只选指定项目、锁、作用域和交付目标对应的有效记录。`effective` 反映本地文件的结构与依赖状态。正式写入必须重新核实外部事实和审批。发布目录、锁及已确认记录需由可信存储保护，摘要用于发现内容漂移。
- `kowiki.runtime.Host` 按 `模块.规则或动作@模块版本` 绑定受信实现。`authorize` 判断当前操作者能否对这条记录执行该操作。`verify` 核对来源的真实性、时效、适用范围、项目限制和批准依据。调用动作前重新读取记录，核对前提，所有 `criteria` 必须由登记规则输出布尔真。业务系统负责事务、幂等和权限审计。示例只返回模拟回执。

### 计算接口

关系中的 `properties` 指向输入对象的字段。`result_inputs` 声明需要读本次取舍中哪些属性。`returns` 指向结果属性。电源线示例的核实量是可用上限，新增量计算读取的是本次选用量。需求为 6 根，核实能用 4 根，计入 3 根时还需 3 根，计入 4 根时还需 2 根。核实量本身无法决定选择。

宿主按 `reads` 对照实际参数及类型，参数名默认取属性末段。同名参数须用声明中的完整字段路径。提供 `returns` 时还验证返回属性类型。校验规则接收整条记录并返回布尔值。业务单位换算、取值范围与审批仍由可信实现核验。

### 引入第二个业务

```sh
python3 -m kowiki ontology compare "$E/design-candidate.yaml" --dir "$D" --registry "$R" --lock baseline
python3 -m kowiki ontology publish "$E/detailed-design.yaml" --registry "$R" --version 1.0.0 --approved-by demo
python3 -m kowiki ontology lock --dir "$D" --registry "$R" --lock design detailed-design@1.0.0
python3 -m kowiki ontology context --dir "$D" --registry "$R" --lock design --object detailed-design.InstalledCable
```

`compare` 用名称、别名和共同属性召回候选。它可能返回空集合。核对样例、身份、时间、单位、来源和写入权。决定直接引用、在业务内增加关联对象，还是把稳定的公共定义提炼到共享模块。两个相同的根数不能证明实物身份相同。对齐前的候选与已有规格共享截面积和导体材质，但每一根实物的身份不同。经核对的示例直接导入共享规格，具体实物与设计仍归详细设计模块。

- 发布目录在 `modules/<模块>/<版本>.yaml` 和 `methods/<模块>.<页面>/<版本>.md` 保留历史。项目锁位于 `locks/<名称>.yaml`。版本使用 `x.y.z`，重复发布和覆盖已有锁都会被拒绝。
- 修改专家建议可以只发 Method。修改详细设计属性只发详细设计模块。改变身份、含义或计量口径时，保留旧定义，规划映射和数据回放，再使用新的主版本。版本号由维护者给出，工具不自动判断语义兼容性。
- 依赖闭包内同一模块只能有一个版本。组合冲突时分别锁定旧项目和新项目，或显式迁移消费者。工具不会选最新版本，也不会覆盖旧实例。旧记录必须保留其引用的锁和全部发布文件。
