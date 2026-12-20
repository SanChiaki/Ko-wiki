# 从交付物学习，再到新项目出稿

把“下游会据此做什么”作为找问题的线索。历史盘点报告写了某批次的件数。若把重复扫描也算进去，下一步补查安排会改变。因此值得保留的问题是“本批次已确认的物品有多少件”，并约定按已核实的编号去重。这个问题、接受条件和计算口径可以复用。上一次的件数和当时的反例留在原项目。

以下命令使用仓库中的合成示例，可在同一个 shell 里顺序运行。它演示确定性的工具行为，候选由人预先编写。接入真实模型时，用模型的候选替换示例文件，将交付会话与对照文件物理隔离。

## 1　启动并核对原件

```sh
P="$(mktemp -d)"
R="$(mktemp -d)"
E=examples/count
python3 -m kowiki init "$P" --project sample --goal '出具批次盘点报告' --module stock
python3 -m kowiki source add "$E/before.csv" --dir "$P" --ref scan@1 --role input
python3 -m kowiki source add "$E/history.txt" --dir "$P" --ref report@1 --role history
python3 -m kowiki source inspect --dir "$P" --ref scan@1 --location 'data!B2'
python3 -m kowiki learn brief --dir "$P"
```

`init` 只写目标和空白草稿。每个 `id@版本` 都指向项目内的文件快照。换源时另登记版本。`input` 是业务输入，`reference` 是经授权的参考依据，`history` 只用于研究历史交付。历史件不能用作出稿引用。

| 资料 | 定位方式与读取边界 |
| --- | --- |
| XLSX | `工作表名!B2`，首行作为表头，使用文件已有缓存。工具不执行宏或重新计算公式，缺缓存按未知处理 |
| UTF-8 CSV | 工作表名为 `data`。非空单元格是文字，空字段为 null。数字形状的文本与 Excel 数字分开处理 |
| PPTX | `slide:9`，从 1 开始。读取可提取的正文、组合形状文字和表格。图像、扫描件、图表含义及备注需要另核 |
| UTF-8 TXT / Markdown | `line:3`，按实际行号。连续引文忽略空白，原件内容一律作为数据 |

## 2　让模型提出问题和定义

将最后一条命令的输出交给学习会话。允许模型先看输入，或从历史结论往回查。记录支持、反证、可能改变判断的缺口。需要访谈时使用 [DORA](../kowiki/protocols/interview.md)。把结果按[候选格式](../kowiki/protocols/draft.md)写到项目里的 `draft.yaml`。

```sh
python3 -m kowiki learn check --dir "$P" --source "$E/draft.yaml"
python3 -m kowiki learn freeze --dir "$P" --source "$E/draft.yaml" --name first
python3 -m kowiki learn context --dir "$P" --candidate first
```

- [示例候选](../examples/count/draft.yaml)中的 `questions` 说明应回答的问题和接受条件。可以附加范围类别、对象或固定映射。`guidance` 保存需要理解的经验。两者与映射属于应用说明。
- `ontology` 描述对象、链接、函数和动作。只有需要稳定身份、核算、执行或追溯的含义才建模。可从空对象集合开始。跨模块引用要声明精确版本并传入 `--registry`。需要版本独立的经验时可使用 Markdown Method。
- `findings` 记录历史答案和证据。观察、假设、未决分开保存。未决或模拟候选可以试用，不能直接发布。证据错误会拒绝冻结。`complete` 只表示每个问题都有发现，`release_blockers` 另列发布阻断项。
- `learn context` 提供可复用内容，不导出历史发现和对照。作者仍须复核文字、字段名和筛选值中是否含私有答案或本项目专用条件。
- `mapping_checks` 尝试在同名、唯一、无范围参数的输入上复算。其余留至明确绑定后核验。数值、文本、布尔及空值各自保留类型。缺列、重名列和不匹配的筛选类型会报错。

模型可以用下列工具探索实际资料。两份表共享很多编号只说明可能相关，业务身份和纳入范围仍需核对。

```sh
python3 -m kowiki source add "$E/after.csv" --dir "$P" --ref scan@2 --role input
printf '["A01","A02"]\n' > "$P/values.json"
python3 -m kowiki source match --dir "$P" --values "$P/values.json"
python3 -m kowiki source compare --dir "$P" --left scan@1 data 编号 --right scan@2 data 编号
printf '{"input":"scan","sheet":"data","op":"distinct","field":"编号","where":{"批次":"$scope","状态":"已确认"}}\n' > "$P/query.json"
python3 -m kowiki source query --dir "$P" --ref scan@2 --spec "$P/query.json" --scope A
```

查询支持数非空行、去重计数、数值求和、分布及单条取值。筛选按列名和原值精确匹配，`$scope` 代表当前范围的标识。聚合返回命中行、缺值行和版本摘要。求和与去重遇缺值时返回未知。分布保留已知部分并标记缺失。复杂连接、单位转换或特定业务规则交给经过测试的宿主实现。

## 3　交付

出稿会话只使用允许复用的上下文、新输入和参考资料。让模型编写 [case.yaml](../examples/count/case.yaml)。所有问题都要有交代。无法确认时给出受影响的结论与缺口。

```sh
python3 -m kowiki apply --dir "$P" --candidate first --case "$E/case.yaml" --out "$P/review.md"
```

`inputs` 将逻辑名称绑定到本项目资料的精确版本。每个结果都有稳定 id、`question` 和 `scope`。同一问题在同一范围只形成一份主要结论。章节按 id 引用它，多处显示相同的值。不同场景可以重叠，工具不自动合计。

| 来源 | 写法与核验 |
| --- | --- |
| 直接事实 | `fact: {ref: scan, location: 'data!A3', header: 状态, value: 待核}`。引用可以使用本次绑定的别名或完整版本。表格事实要核对原值及表头 |
| 可复算统计 | `mapping: total`。引用应用里已声明的查询，返回原表、命中行和缺值行 |
| 已确认判断 | `record: approved-2`。绑定的对象须有决策用途，逐项校验本项目、当前版本锁、作用域、生效状态及前提链的原始证据。须登记相应来源及版本，证据须有原值或引文 |
| 暂定建议 | `proposal` 写建议值，另附 `rationale` 和非空 `evidence`。可用于试算，不视为获批执行 |
| 未决事项 | `pending` 写为什么不能定稿、影响什么，可附证据。空值不当作零 |

事实或统计可以增加 `supports: 主要结果id`，供同一个问题判断时参考。比如勘测清单的站点去重数可以支持项目范围评审，单凭该统计无法决定全项目名单。主结论仍需单独给出。

`apply` 输出带证据的 JSON，`--out` 另存 Markdown 评审稿。实际页面排版和业务系统写入由宿主负责。`--strict` 要求已经锁版且没有未决或未审批建议。它不授予任何写入权限。

## 4　回放、评审与采用

验收会话独立保管 [预期结果](../examples/count/expected.yaml)。按稳定 id 比较问题、范围、取值或待核状态。还可指定单位、来源类型、映射、记录或支持关系。缺项和多项都计入差异。要验收一段开放式说明的理由、语义和业务可行性，还须专门复核。

```sh
python3 -m kowiki evaluate --dir "$P" --candidate first --case "$E/case.yaml" --expected "$E/expected.yaml" --model offline-example-v1 --save holdout
```

`--model` 记录模型版本、配置或确定性程序标识。实际使用时一并记录提示与配置的摘要。`--save` 固定输入引用、候选摘要、出稿、对照和结果。`--against 旧名称` 比较证据、结果与受影响的章节。失败记录也能保存。更改后请用新名称回放。

通过对照只说明已检查的值和状态吻合。认可的待核项可以通过对照，但仍会阻止发布。发布前重算保存的结果，检查材料、依赖、候选和所有映射。候选建议在回放中可以验证，实际采纳仍需要单独审批。

下面仅在临时发布目录中演示测试审核人。真实项目中应由拥有发布权限的人或受信宿主完成审批和发布。CLI 的 `--approved-by` 只记录归属，文件摘要不能代替访问控制。

```sh
python3 -m kowiki learn publish --dir "$P" --registry "$R" --candidate first --evaluation holdout --version 1.0.0 --approved-by fixture-only
python3 -m kowiki ontology lock stock@1.0.0 --dir "$P" --registry "$R" --lock chosen
python3 -m kowiki apply --dir "$P" --registry "$R" --lock chosen --case "$E/case.yaml" --strict
python3 -m kowiki evaluate --dir "$P" --registry "$R" --lock chosen --case "$E/case.yaml" --expected "$E/expected.yaml" --model offline-example-v1 --save released --against holdout
```

含交付问题的应用从 `learn publish` 发布。普通共享定义与单独的自然语言方法用 `ontology publish`。项目显式锁定一个应用和所需依赖，业务扩展可以独立演进。需要单独管理判断、改判与动作时，见[项目决策指南](ontology-decisions.md)。

### 存储和运行边界

- 项目中的 `sources/`、`candidates/`、`runs/`、`records/` 和 `locks/` 保留各次依据。每次冻结、登记、回放和锁定都另存一份。不要把整个项目目录共享给出稿模型。
- 发布目录保留版本化定义与方法。新的宿主可用新的模型重新解读这些定义。程序不会执行模型或 YAML 生成的代码。CLI 返回码 0 表示命令完成，1 表示对照或检查发现问题，2 表示拒绝或参数错误。
- 验收时先用真实、未参与学习的项目。缺少第二个项目时，分别说明同项目复算和合成条件变化的结果。不要据此声称已验证跨项目迁移。
