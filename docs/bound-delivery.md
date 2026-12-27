# 让多份交付件引用同一版结果

一个项目需要提交不同用途的文件时，让开发者先定义数据来源、主键、类型、各件看到的列和共同说明。业务工具只管计算，返回有主键的原始值。模型查看原件、选择参数和结果。运行时负责生成、回读、比对和保留证据。业务是否合理另交独立评测和人审。

| 对象 | 保存的内容 | 能回答的问题 |
|---|---|---|
| 交付定义 `delivery.binding` | 来源、只读工具及版本、可选参数、结果类型、视图和输出 | 被授权读什么、算什么、交什么 |
| 选定结果 `result.json` | 输入登记与原行、参数、结果集和完整摘要 | 哪个对象采用了哪个值 |
| 工作稿 `scene.json` | 页面、逐项记录、结果快照和引用关系 | 页面和成品应怎样引用这些值 |
| 原件 `delivery.*` | 可编辑的原生单元格、表格和文字 | 实际收件人拿到什么 |
| 技术复核 `evaluation.json` | 逐件回读、映射位置、成对差异、文件摘要 | 有没有遗漏、跨版本混用或转写偏差 |
| 运行回执 `run.json` | 模型和工具各轮操作、结果摘要、文件已读范围 | 何时重新计算、选择和读完了哪一版 |

## 从原表开始

这份合成清单可直接当作结果。为同一批次输出工作表、报审稿和简报，不需要写业务程序。将下列内容分别保存为 `stock.csv` 与 `views.json`。

```csv
仓库,货号,入库日,数量
西库,002,,0
西库,007,2030-03-06,38
```

```json
{
  "source": {
    "inputs": {"lots": ["仓库", "货号", "入库日", "数量"]},
    "datasets": {"lots": {
      "key": "货号",
      "fields": {"仓库": "text", "货号": "text", "入库日": "date?", "数量": "integer"},
      "covers": ["lots", "货号"]
    }}
  },
  "intro": {"dataset": "lots", "title": "{{仓库}}盘点单", "statement": "本次复核范围为{{仓库}}。"},
  "views": {
    "存量": {"dataset": "lots", "columns": ["货号", "数量"]},
    "明细": {"dataset": "lots", "columns": ["货号", "入库日", "数量"],
             "labels": ["货号", "登记日期", "数量（件）"]}
  },
  "outputs": {"xlsx": ["明细", "存量"], "docx": ["存量", "明细"], "pptx": ["存量"]}
}
```

已有学习会话可在导出时绑定经审核的 JSON。它必须覆盖原来已要求的文件。选择适合此项目的定义，在本地先核对摘要。命令中的目录、版本和摘要由开发者或授权宿主指定。

```sh
python -m kowiki.agent.authoring --dir study export --name 库存复核 --id stock --version 0.2.0 --binding views.json --out-dir stock-trial
python -m kowiki.agent run --agent stock-trial/agent.json --pin "$AGENT_PIN" --trial --scope 西库 --input stock.csv --out trial-out --stdio
python -m kowiki.agent verify --agent stock-trial/agent.json --pin "$AGENT_PIN" --trial --dir trial-out --result-pin "$RESULT_PIN"
```

也可通过 Python 的 `definition.seal` 指定 `delivery={"formats": list(binding["outputs"]), "binding": binding}`。原有页面编排和逐行试算路径继续使用各自协议。绑定交付不混用逐行模式、交付单元或样式样稿。

## 接业务工具

有计算时，在 `source` 内增加 `operation`，通过 `datasets` 约定返回形状。这里以只读库存工具为例。版本示意值必须替换成宿主审核过的完整 SHA-256。

```json
{
  "id": "stock",
  "sha256": "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",
  "options": {"basis": {"net": "净量", "gross": "总量"}}
}
```

Python 宿主使用 `Run(..., result_tools={("stock", approved_sha): fn})`。试做宿主 `workspace.agent_host.checkpoint_trial` 也接收相同的只读注册表。网页请求不能携带函数。宿主自行审核实现、限制资源并核对代码版本。定义不提供执行路径，摘要不能证明宿主诚实或实现正确。

- 函数只接收 `{"inputs": {"lots": [原行, ...]}, "options": {"basis": "net"}}` 的独立副本，返回 `{"lots": [结果行, ...]}`。永远不传文件格式、样式、历史交付、评分器和答案。输入列按实际值传入，CSV 数字可能为文字。须按结果类型返回 JSON 数据。
- JSONL 宿主明确添加 `--result-tool stock@完整摘要`。带 `prompt` 的帧才发送给模型。带 `operation` 的帧由宿主核对工具标识、版本和 `request` 摘要，只调用本机已授权函数，原样带回 `{"request": "本轮摘要", "datasets": {…}}`。不要把这两条通道混用。命令行授权独立于包内声明。
- 模型经 `record` 查询本次原始行，调用 `compute` 选择有限参数，再用 `draft.result` 指定最近一次结果。逐份调用 `inspect.file` 查看实际文件。每轮按 `offset` 连续读取，最后使用 `{"tool":"finish","summary":"bound"}`。修改参数、追加输入或无效改稿都会使既有回读失效。完稿说明从同版绑定生成。已有稿件可答疑，改动需要重新生成整组。
- 宿主应独立保存首次成功回执中的完整 `resultDigest` 及文件摘要。每份文件可见的短版本号便于人工核对。独立运行时的 `result.json` 和工作稿保留原表，须按原输入授权保管。外发时只选择被批准的成品。

## 定义和核验边界

- 输入按全表头和列序唯一匹配。当前支持每表 1 至 500 行、最多 48 列，全部输出结果合计最多 8000 格。文本主键保留前导零。日期为 ISO 日期，数字须能无损表示。类型有 `text`、`date`、`bool`、`integer`、`number`，加 `?` 允许 null。空值在表内留空。每个结果集有唯一的文字或日期主键，`covers` 可要求原始主键完整、顺序不变。未声明逐项覆盖的聚合结果须独立核查范围。
- 视图首列为主键，`columns` 引用字段，`labels` 设置读者看到的表头，`widths` 指定列宽权重，`where` 引用非空布尔列。各件至少共用一张表。标题和说明可引用一条记录或所选行中一致的值。可空字段用 `{"ifPresent":"日期","present":"{{日期}} 到货。","absent":"{{货号}} 到货日期待定。"}` 绑定不同文案。审核者负责模板措辞和字段语义，模型不能另填数值。
- XLSX 的视图可增加 `"timeline":{"axis":"days","start":"起日","end":"止日"}`。日期轴由名为 `days` 的结果集的日期主键提供，须递增且不超过 120 列。业务工具决定哪些日期可用。交付层只按给定日期轴和首尾范围绘制、读取并检查色带。
- `bindings.materialize(binding, snapshot, docs)` 可从同一已核对快照生成另一组页面、记录与计划字段，无需再次调用工具。变更视图仍须重新核对成品并取得新的提交回执。只读 `verify` 使用现有文件，不调用业务工具和模型。
- 只交文档或工作簿时，工作区显示交付目录、共用说明和版本。成品直接取所选视图，明细无需适配幻灯片。目录不承担逐行复核，原生文件回读仍覆盖每一行。选择 PPTX 时，工作稿还包含简报的可编辑页面。只为汇报选用能在投影上看清的列，较宽的明细可仅供工作表使用。
- 核对以每个结果集、原始主键和字段为准。相同字段可有不同显示列名。各格式先与所选版本比较，再按两两交集比对。单一格式的成对一致性为空。文件一致不证明业务最优，也不验证照片、任意手写文案或未声明的额外业务要求。Office 替换字体或打印机设置还会影响实际版面。
- 成对比较按主键和字段去重。重复出现的值只要互相冲突，就会导致该字段不一致。原件逐处核对另计，不去重。必须同时检查 `fileCheck.ok` 和 `alignment.matchesResult`。仅看 `alignment.consistent` 会漏掉各件一起写错、表外说明错误或私有列缺失等情况。
- 技术核验还会读取实际字体、实色背景、隐藏状态和页面边界等属性。此模式要求可见正文至少 8 磅，前景与背景对比度至少 4.5。它只识别本生成器支持的样式，无法预言所有打印缩放、主题或查看器下的外观。重要版面需交给可信宿主渲染检查。不要让 Office 打开来源不明的目录。
- 目前适用于经过声明的表格、段落和日期区间。它不自动推断业务算法，不自动把旧表格和自由文本变成绑定视图。只读工具的适用条件、业务验收和正式发布仍需人工确认。
