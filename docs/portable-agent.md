# 同一版 Agent 在工作台与独立宿主中运行

开发者在图谱里修订一项动作说明，经确认、试做、独立验收和评审后，发布一个版本。网页项目与外部宿主各自选择该版本，提供本次输入。两个入口使用同一份对象、关系、决策、规则、动作和交付要求。模型可以选用不同取证方式或页面布局。核对时看版本摘要、事实依据、决策结果和成品。

另见[访谈修订复测与业务验收](business-checks.md)，了解如何核对同题前后变化，并在新项目分别验收计算、约束、决策和交付。

多份文件需要共享同一结果时，请参阅[按主键绑定结果与交付视图](bound-delivery.md)。当枚举选错会改变结论时，可以[先核对业务取舍再调用工具](option-decisions.md)。
需要跨项目复用同一批产品规格时，参考[共享实例目录](shared-catalog.md)。独立宿主在运行时显式提供目录和经核准的摘要，工作区在项目选版时绑定。

## 先选入口

| 角色或任务 | 从哪里开始 | 看到什么算完成 |
| --- | --- | --- |
| 开发者构建 | Agent 中心 → 团队草稿 → 工作台 | 图谱确认，DORA 分歧处理完毕，试做问题已复验，独立验收、审核和版本发布通过 |
| 使用者交付 | Agent 中心 → 选择已发布的版本 → 上传本次资料 | 工作稿可打开，疑问可追溯到输入和处理方法，导出文件已回读，业务判断由人复核 |
| 外部宿主接入 | 运行与反馈 → 下载运行包，或选择已发布版本的定义 JSON | 离开 Studio 后仍可运行、对话、定位证据和检查导出的文件 |
| 问题回流 | [从调查发现提交反馈](discovery.md)，或在交付评测中反馈要素 | 开发团队在草稿复现问题，必要时访谈，复验后关闭。存量项目保持原版本 |

新建的「从零学习」任务默认使用 `ko-agent/1`。已有学习草稿仍按原方式打开。开发者可在「运行与反馈」选择「切换到独立 Agent」，已学习的知识保留，需重新确认、试做和验收。既有组件继续按原约定运行。已有发布版需另起草稿再改。登录账号、团队权限和审批步骤见[开发工作台](builder.md)。

### 本机配置

先按[从目标和历史交付开始构建](empty-agent.md)在仓外创建工作区和账号，装好依赖，确认本机 dsh 已登录。以下示例只授权一个团队。

```sh
export KOWIKI_MODEL_PROVIDER=dsh
export KOWIKI_BUILDER_MODEL_TEAMS=team-example
export KOWIKI_AGENT_RUN_TEAMS=team-example
export KOWIKI_AGENT_RENDER_CHECK=1
python -m kowiki studio serve --dir "$HOME/ko-local-build/work" --port 8870
```

- `KOWIKI_BUILDER_MODEL_TEAMS` 开放该团队的学习、试做、验收与新项目生成。`KOWIKI_AGENT_RUN_TEAMS` 另行授权独立 Agent 工作稿对话。多个团队用逗号分开。只想授权特定对话范围时，省略后者，按需设 `KOWIKI_DSH_RELEASES=agent-id@1.0.0` 或 `KOWIKI_DSH_PROJECTS=project-id`。
- `KOWIKI_AGENT_RENDER_CHECK=1` 可选。需要 `soffice` 和 `pdftotext` 在服务的 PATH 内。只渲染本次原生导出的 PPT，检查有文字的表格单元格。缺少工具时显示未检查或需人工复核。它不检查自由文本的全部断行、审美和工程连接语义。
- 服务端会将授权的业务内容发送给 dsh 的模型提供方。仅使用获准的材料。对话与模型调用失败时保留原工作稿。没有配置对话权限时仍可手工编辑、检查和导出。
- 图谱中的业务定义、版本包和推演结果都可能包含敏感知识。只在授权范围内存储和传递。不要向模型暴露账号、密钥、文件系统或发布权限。

### 开发者怎么检查一次修改

1. 按项目配对历史输入与交付件，另行登记手册、产品资料和适用范围。不要将独立验收答案作为学习资料。模型先从交付件识别要求，再用历史输入试做，从差异中归纳候选定义。
2. 在工作台用当前候选和历史输入或新资料试做。可以先出稿，再根据成品中的疑问，从图谱的决策或动作发起 DORA。访谈待办不阻止试做，仍会列在发布检查中。模拟访谈只可用于试做。在「运行与反馈」下载试做运行包。
3. 用同一组新资料在网页和独立宿主分别出稿。核对两边的 `run.agent.digest` 和 `inputDigest`。文件顺序与名称也参与输入摘要。检查图表是否真实生成、数据引用是否正确，以及未核内容是否明确。相同版本不承诺逐字或逐像素相同。
4. 保留另一组未参与学习的输入与标准答案做独立验收。先冻结该次生成结果，调整评分标准不会再发起一次生成。分别核对交付物和本体，完成签认、送审、审核与发布。
5. 示例中，若专家将某类项目从「允许时扣除预留」改成「不允许利旧」，同一新输入下的利旧数、新增数和新增总长应同时变化。旧项目仍引用原定义。升级先看差异，确认后另建工作稿，应用时使用刚刚预览过的结果。

### 使用者怎么改稿

工作台左侧直接调用 dsh Flash。可以提问「这页的新增量从哪里来」，也可以要求「只改标题，保留表格和图」。问答只新增消息。改稿须先比对原稿和候选稿，由发起人确认应用。修订变化会使未确认的提案过期。含手工修改的稿件需要再次确认替换。

手工编辑后，打开「交付评测」点「重新检查」。检查重新导出并回读文件，不调用模型。仅新增对话或反馈时，业务内容可能不变，文件摘要仍绑定原检查修订。可从修订历史恢复工作稿。反馈前请去掉敏感内容，确认后只向开发团队共享填写的说明、类别、版本和定位信息，不附项目文件和取值。反馈不会直接改变发布版。

## 不启动 Studio 也能运行

发布包内有 `manifest.json`、`agent.json`、精简 Python 源码、依赖说明和启动示例。包内不含 Studio、用户库、学习语料、模型凭据或独立答案。定义保留已确认的文字及阻止误用历史交付件等资料的摘要。生产环境应独立核对发行来源、程序内容及获批定义摘要。包中自带的散列值只能帮助核对内容变化。

在新的隔离目录解压，安装 Python 3.11+ 和依赖。`--pin` 使用宿主保存的获批摘要。以下是正式版本的示例。使用试做包时，`run` 和 `verify` 都需要额外的 `--trial`。直接复制包内 README 的命令已包含对应开关。下文的 `--host` 由当前 Agent [逐轮作答](full-study.md#当前会话如何逐轮作答)，程序宿主也可使用 `--stdio`。

```sh
python -m pip install -r requirements.txt
python -m kowiki.agent inspect --agent agent.json
PIN="替换为获批的完整摘要"
python -m kowiki.agent run --agent agent.json --pin "$PIN" --host \
  --input "产品配置.xlsx" --input "客户规划.xlsx" --input "现场勘测.xlsx" \
  --scope N-306 --request "给出评审稿、可编辑连接图与数量表，标明待核事项" \
  --format pptx --render-check --out result
python -m kowiki.agent verify --agent agent.json --pin "$PIN" --dir result
python -m kowiki.agent returned --agent agent.json --pin "$PIN" --dir result --file 改过的.pptx
python -m kowiki.agent run --agent agent.json --pin "$PIN" --host \
  --input "产品配置.xlsx" --input "客户规划.xlsx" --input "现场勘测.xlsx" \
  --scope N-306 --from-run result --ask "只修改首屏标题，保留图表" --out suggested
```

`--input` 接受文件或目录，可重复、可混用。例如把上面两条命令的三个 `--input` 都换成 `--input "./本次输入"`。Python 宿主也可以传路径、路径列表或原有的 `(相对名称, bytes)` 列表。续问必须保持原输入、顺序、范围和版本。`--style` 只提取授权的 PPT 视觉样式。`--format` 可重复，支持 `pptx`、`docx`、`xlsx`。已有的版本交付要求仍生效。`--out` 必须是新目录。进程正常提交返回 0，输出存在明确缺口返回 1，调用失败返回 2。外部宿主自行负责预览、确认与持久化，问答只有运行记录，改稿另存候选。

如需[修订失败批次、回看大查询、单独导出逐轮统计或继续中断的普通新稿](delivery-continuation.md)，可使用同一运行入口。诊断和私有检查点各自按需启用。

### 目录和阅读范围

只选择允许本次作业使用的原件。把 Agent、学习资料、样式、旧结果、输出目录及独立验收资料放在输入目录外。宿主递归登记普通文件，按相对路径区分同名文件，分块计算原件摘要。隐藏项、临时文件、链接、明显的验收答案和越界路径会触发提示。文件名检查和已知摘要比对不能证明项目独立。

运行不设文件数、单文件体积、合计体积或后缀准入表。目录先给清单。少量小文件仍会预先打开。模型用 `explore` 的 `folders` 和 `list` 看目录，`find` 搜索正文或单元格，`open` 取得真实表号和文档位置。按返回的 `next` 继续翻页，再用 `record` 回到原址取证。文件名和检索命中不能直接当成业务事实。`run.json` 中的 `inputCoverage` 给出登记总数、打开和搜索过的编号、未读原因及尚未查阅的数量。打开、检索范围可重叠，都不保证全文已核实。

学习与运行共用文档读取器、原址和图像判读。能识别的 PDF、Office 文档、常见图片及可读文本可以按内容读取。表格支持 XLSX、CSV、TSV。原件只作数据，无法安全解析时报告缺口。处理压缩包、像素、单次模型请求和生成物仍有保护。读图须在本次 `run` 显式传 `--allow-images`，再由模型用 `figures` 定位、`visual` 按需判读。图像观察保留待复核状态。

整稿默认最多 48 轮模型调用，续问与改稿默认 24 轮。可用 `--turns N` 调整本次上限，范围为 1 到 80。模型可以按批生成页面，下一轮可见已回读的页名、检查摘要和模型记录的剩余任务。每轮的进度提示不构成完稿证明。

出稿达到上限时，已有成功回读的稿件会按原样保留，运行记录标明 `incomplete: true` 和 `stopReason: "turn_limit"`，退出码为 1。尚无稿件或续问没有有效答复时，调用失败。宿主应区分未完成稿与正式提交，检查缺口后再决定如何补充。

### 在文件目录中试用作业记录

新导出的独立运行包根目录带有 `AGENTS.md`。它包含通用文字要求，随包清单一起校验。工作台和命令行会把相同的追溯要求直接交给模型，因此无需开启 dsh 的目录读取或终端权限。

用 Ko-wiki 运行时工作时，照常从 `run.json`、`scene.json`、`lineage.json` 和成品核查本次作业。已有工具请求和输出格式保持不变。

若外部宿主支持目录指令，且使用者明确指定了可写的独立输出目录，可以直接在文件模式下试验。只把获准的定义和输入放入隔离目录。查看该次输出下的 `observations.jsonl`，沿 `reference` 找到成品位置和结果字段，再沿 `decision.inputs` 找到 `fact.source`，对照原件、范围和单位。核对未知量是否保留为空，已有依据是否仍可见。

这些是模型按文字约定留下的记录。可能漏记或错记，不能据此认定某个脚本已执行或业务已验收。Studio 的 Agent 中心可以[只读打开作业目录](directory-trace.md)，从 PPT 的原生文字或表格单元格查到业务判断和原表。请将本次作业、意见和原始资料留在授权范围内。

### 记录对象属性和判断范围

批量输入的主键与属性列只需登记一次。出现 `job.instanceRequirement` 时，先核对 `job.instanceFields`、`job.inputs.tables` 和已有的 `job.population`。运行时可以识别主对象中能唯一对应标识、属性名或标签的表头。未建立索引时须先用 `instances` 明确主对象、主表和标识列，再出稿。要补齐映射或分组，请在第一次绑定实例或出稿前提交完整计划。

假设借用登记的 A 列是借用单号，B 列是借出数量，第二张表按借用单号记录经手部门。下例用已定义的属性完整路径指定列，不提交手抄值。

```json
{"tool":"instances","plan":{"object":"business.loan","table":"T1","key":"A","sources":{"T2":["C"]},"bindings":{"business.loan.loanId":"A","business.loan.qty":"B","business.loan.department":{"table":"T2","key":"C","column":"D"}}}}
```

`sources` 只登记候选关联列。跨表取值还须在 `bindings` 内填明该表的 `key`，运行时按标识的类型和值核对。有 `job.suggestedInstancePlan` 时，核对建议并补齐属性列后再提交。批量对象仍有未映射的属性时，在 `plan.unmapped` 说明缺少哪些直接依据，或哪些值须另行计算。未映射的列仍保留在主表原行。不得按行号拼接不同表或将项目合计填进成员属性。

用 `{"tool":"inspect","instance":"R1"}` 搜索标识。核对 `key`、原行和实际返回的 E 编号，再用该编号和 `properties` 列出待查的属性完整路径，单次最多 12 个。运行时保存所有有效标识的行，查询窗口与事实记录数量不限制保存的成员数。取值文件上限为 400 万格及 64 MiB，超出时需拆分输入。

要在稿中引用单项属性，用 `record` 绑定该成员的单元格或同一成员的计算结果。将下例中的编号换成本次查到的 E 编号。

```json
{"tool":"record","items":[{"id":"qty","label":"借出数量","cell":"T1!B2","field":"business.loan.qty","targets":["E0123456789abcdef"],"scope":"R1","unit":"件"}]}
```

运行时核对属性路径、标识行、类型和单位。项目级单值查询、计算和只读工具结果可用 `field` 与空数组 `targets: []`。建立索引后，属性与判断都要显式声明范围。单项属性只接受一个 E 编号。判断可以关联 E 编号或 G 分组编号，仅当结论和依据共同适用时才合列多个编号。用 `results` 保存类型明确的判断结果，未知值保留 `null`。文字范围 `scope` 仅作说明。

输出目录和试做复核包内的 `instance-values.json` 含本项目逐项原值，请按原始输入的权限保管。续问和改稿需保留该文件。它不能用作验收时独立编制的 `instances.json`。

### Honeycomb 或其他宿主

对接点是通用进程协议和 Python 接口。没有绑定某一款 Honeycomb 产品的私有 SDK。宿主负责选择可信运行环境、授权输入、提供模型和工具、保存结果。可沿用同一份 Agent 定义。

**JSONL**　按 `manifest.stdio` 参数启动进程，指定输入、范围和输出路径。工具进程只通过标准输入输出收发 JSON 行。

包中有 `requiredOperation` 时，出稿需要[已授权的只读业务工具](bound-delivery.md#接业务工具)。独立核对工具标识和摘要后，在 `--stdio` 之外明确传入 `--result-tool id@sha256`。只把 `prompt` 交给当前模型。收到 `operation` 时由已登记的工具计算，返回同一 `request` 和 `datasets`，禁止让模型代答。没有所需工具时停止。

启用[多方案试算](alternatives.md)且包中有 `requiredCheck` 时，另行授权 `--result-check id@sha256`。只把 `assessment` 交给核对过的检查函数，并独立留存运行与所选结果的摘要。

1. 读一行 `{"done":false,"prompt":"…"}`。将 prompt 作为该轮完整上下文交给宿主模型。宿主不需要额外拼接历史资料。若显式授权 `--allow-images`，图像判读轮还会带 `images` 数组，每项是 Base64 编码的图像。宿主用同一请求中的图片和提示词返回一行判读 JSON。未授权时没有该字段。
2. 回写一行模型生成的工具请求，例如 `{"tool":"inspect","page":1}`。运行时验证参数与已有权限，把结果或拒绝原因放进下一轮。
3. 重复直到 `done:true`。检查退出码、`kind`、`ok` 与成品评测。标准错误用于诊断。不要把模型的输出当成可执行命令。

源码中的 [JSONL 宿主示例](../examples/jsonl_host.py) 提供 `run_agent(..., call_model=你的模型调用器)`。回调接收一段字符串，返回 JSON 字符串或字典。要用本机 Flash 在宿主侧验证，在源码根目录运行下面的命令，按实际包状态增加 `--trial`。

```sh
python -m examples.jsonl_host --runtime ./unpacked --pin "$PIN" --allow-dsh \
  --scope N-306 --input "产品配置.xlsx" --input "客户规划.xlsx" --input "现场勘测.xlsx" \
  --from-run result --ask "第 3 页新增量如何计算，哪些条件待核？" --out answer
```

回答项目事实、判断或计算时，模型须在 `refs` 引用已登记且有效的记录。缺少引用会退回模型修正。宿主收到的 `citations` 来自这些记录，列出指标名、取值、算式代入与原始位置，工作台可从回答打开原文。只请求补充资料等未给出项目结论的回答，可用 `unreferencedReason` 说明未附依据的原因，宿主保留该说明。仍需人判断引用是否充分、未附依据的理由是否成立。

**Python**　已有模型调用器时，宿主可以直接使用同一运行时。`call_model` 是宿主提供的规则，返回一条 JSON 工具请求，也可返回请求与调用回执组成的二元组。

```python
import json
from pathlib import Path
from kowiki.agent.runtime import Run

def deliver(call_model, approved_digest, inputs, scope):
    bundle = json.loads(Path("agent.json").read_text(encoding="utf-8"))
    run = Run(bundle, [(p.name, p.read_bytes()) for p in inputs],
              scope, pin=approved_digest)
    return run.drive(call_model)
```

模型决定查哪张表、引用何处、采用哪些判断、画哪些图及如何修正。运行时提供只读查询、数值核算、引用校验、Office 文件生成与检查。外部只读计算通过 `Run(..., capabilities={name: (approved_pin, callback)})` 传入，仅启用定义中同名同版本的能力。回调只接收显式引用的已核值，返回标量。图形可使用原生节点、连接、表格和图表。企业专用绘图、写入业务系统等能力仍由宿主按[扩展约定](extensions.md)接入和授权，运行包不会自行执行企业脚本。

## 逐行生成与核对 Excel

普通画布中的表格会导出为可编辑的工作表。单个原值绑定保留类型，手填文本保持文本。各页各表独立导出，不猜测被省略的行，也不替代完整清单。程序会核对工作表是否存在、可见，列名、行数、类型与值是否同工作稿一致。

一个输入表对应一张完整结果表时，使用 [逐行试算](record-learning.md#让试做工作表直接采用已复算的结果)。有锁定快照的试做候选自动启用。没有快照时可显式用 `--tabular --format xlsx` 或 `Run(..., tabular=True)`，由模型提出统一表达式。用重复的 `--column` 或有序的 `columns` 固定所需列名与顺序。只输出 XLSX。单次支持 1 至 250 条记录，2 至 64 个原字段，最多 8000 个输入格、16 个结果、20 个交付列，另受内容长度和页面数量限制。

- 使用 `record` 查看本次原始资料，按需要用 `instances` 核对主键。用 `derive` 指定表号和主键表头。绑定候选调用 `use: "trial"`，不能重写步骤。自行提出推导时提交 `steps` 和 `outputs`，保留模型选择的假设。只能用受限的比较、逻辑、条件和算术，禁止代码和外部调用。
- `draft.sheet` 按原始身份逐行绑定已有结果。`rename` 只改表头。`flags` 根据输入匹配多选标签，有分类时须逐类指定是否展示。没有命中时用 `none` 指定非空文字，默认“无”。数量待核仍为空白。类型冲突会退回，条件值本批未出现时请看 `unmatched`、核对是否拼写错误。`explain` 自动引入本行取值和结果，`notes` 按第一条匹配条件附加定性说明。项目本身没有规定的列不必添加。
- 核对真实文件回读。逐行完稿时用 `{"tool":"finish","summary":"worksheet"}` 直接报告工作表名、完整行列数和核查限制，不能在消息中另报数值。推导有误回到 `derive`，展示有误重做 `draft`。更改失败时不可将旧稿标为完稿。若无依据修正，用 `{"tool":"finish","incomplete":true,"message":"待核实的缺口和影响"}` 保留未完稿。锁定公式需要改变时回到学习与人工复核环节。工作表和血缘记录保留静态核算结果，外部手工修改不会自动重算。
- `draft.sheet` 指 `{"tool":"draft","sheet":{...}}` 中的工作表参数。标题只写用途，不填数量或引用。如需项目编号、日期等带数字的标识，可将完整的宿主范围 `--scope` 原样放在标题开头。工作表标题、定性说明、分类名称和自拟条件的业务含义仍需人工复核。
- 启动修改即挂起上一稿，包括附带的 `focus` 有误时。未知工具、查询或完稿中夹带其他工具的参数均被退回。新增取证、更换实例、再打开输入要重新推导和出稿。仅查看记录或翻页的请求即使位置不对，也不影响之前核对过的工作表。请求无法解析时，无法区分是否要修改计算，需要重新推导和出稿。逐行工作表的 `--from-run` 与 `--ask` 仅供答疑，不能用改标题、编辑或自由完稿消息更新数字。要修改请用相同原件另行试做。重开时核对血缘、推导与完稿摘要，续问也要核对磁盘成品。
- 多选匹配用数组，如 `{"结算":["未付","部分付款"]}`。若把多个实际类别拼成不存在的单个类别，模型自拟的规则会被退回。原数据确有该完整名称时仍按原文匹配，本批未出现的字面组合可用单元素数组明示。核对后发现重复出稿的版本和文件均未改变时，`unchanged` 提示重交次数，保留已展示的范围。重新推导或改动工作稿、文件后须重新查看。

## 如何读检查结果

| 文件 | 可以证明什么 | 仍需核对什么 |
| --- | --- | --- |
| `run.json` | 本次定义摘要、输入摘要、调用步骤、纠错与提交状态 | 是否适用本次业务，是否存在未完成的范围 |
| `scene.json` | 可编辑页面、记录、公式和交付约定 | 手工修改后要重新检查 |
| `lineage.json` | 可见要素的来源、直接引用和上游依赖 | 依赖可达不代表该项已完整回答 |
| `delivery.*` | 实际导出的文件 | 在目标办公软件中打开，检查文字、版式和图形关系 |
| `evaluation.json` | 文件摘要、结构回读、版面、引用、可选渲染、错误与待核项 | 业务结论由人核实。缺少独立标准时没有还原分 |

`pending` 的判断仍可能在页面中被引用。「有引用」「有证据」「业务已确认」要分别核对。`wordingReview` 会提示判断中出现“待核”“暂估”等措辞但未标为待核的情况。文字检查可能误报或漏报，不改变原判断。`verify` 对照已记录的场景与报告并读取成品，不会启动 Office 打开外部传入的文件。`businessAccepted` 不会被模型自行设置为通过。网页导出包中还提供人可读的血缘 HTML 和 CSV。

## dsh Flash 出稿与复核

本节仅适用于显式授权 `--allow-dsh` 的旧脚本和单独配置 dsh 的 Studio。当前会话的 `--host` 和 `--stdio` 不使用这些设置。

默认保留原始提供方的推理设置。出稿时只传当前任务所需的工具说明、可用输入结构和近期回执，已登记的事实可以通过工具按需回看。每轮都保留本次范围，起草或修订后可对照页面实际文字与引用自查。终稿仍需检查业务口径及用户明确排除的内容。技术检查通过只能说明文件和受检要素满足对应检查项。

如要单独做对照，可在运行进程中设置 `KOWIKI_DELIVERY_EFFORT`。默认值 `provider` 沿用模型配置。显式的 `off`、`low`、`high` 是出稿调用的推理下限，允许连续工具失败后临时提高档位。该变量不改变全局 dsh 配置，也不改变学习或访谈设置。比较同一请求时请同时核对 Agent 摘要、输入摘要、可编辑内容、回查位置和待复核项，并另计改稿时间。

## 从源码独立学习与访谈

在 Codex 或其他 Harness 中直接调用 [`kowiki-learn`](full-study.md)，由当前会话通读获准图文，按原目录续学。

使用完整源码和仓库依赖。运行包用于消费既有定义，学习命令另在源码里提供。以下 CLI 登记单个历史项目，可重复传入输入、历史交付件和通用参考。多项目分组及团队审核使用开发工作台。

```sh
python -m kowiki.agent.authoring --dir learning init --goal "生成可复核的评审稿" \
  --input input.xlsx --history approved.pptx --reference guide.md
python -m kowiki.agent.authoring --dir learning learn --host
python -m kowiki.agent.authoring --dir learning status
```

首次 `learn` 加 `--allow-images` 可以授权当前会话读取图像。参见[逐块通读、并发设置与断点继续](full-study.md)。

可选的 `--elements focus.txt` 可重复提供。学习时模型可从这些重点反查历史证据，保留适用范围与例外。试做阶段只读取本次项目的输入。留出的验收标准单独交给评测器，不能用同一清单上的覆盖度代表独立验收通过。

查看 `waiting` 和 `interview`。一个待办对应一个决策。新计划用 `focus` 记录需要澄清的分歧。网页端从[决策或动作开始访谈](builder.md#在图谱上访谈和修改)。独立宿主也可调用 `kowiki.agent.authoring.dialogue.context(cards, focus)` 构造授权范围，用 `dialogue.turn(goal, topic, messages, invoke=宿主回调)` 生成下一问。每条消息提供 `id`、`role`、`text`，追问时保留先前答复，指定 `review=True` 可要求整理纪要和引用了原话的候选修改。宿主负责保存会话、重新校验版本及权限、由人确认，不应自动采用模型输出。

CLI 的 `answer` 用来登记已核对的纪要，默认写入一条 `dialogue` 记录。旧计划仍可按原有维度依次登记，不能混填。模拟答复必须添加 `--simulated`。用 `--once` 可以每次只推进一个学习步骤。

```sh
python -m kowiki.agent.authoring --dir learning answer \
  --decision "替换为提问中的决策标识" --by "答复人" < answer.txt
# 回答完待访谈项后继续
python -m kowiki.agent.authoring --dir learning learn --host
python -m kowiki.agent.authoring --dir learning export \
  --id review-agent --name "评审助手" --out trial.json
```

此入口只导出试做定义。团队发布仍在有账号授权、独立验收和审核记录的环境完成。学习目录含来源、模型回执和访谈原文，保存在受控位置，不随定义分发。

新导出的 `guards` 记录资料摘要和用途标记。`study` 标记学习或模板材料，`sealed` 标记封存的验收材料。两类材料都不能混作项目输入。评分时，参考 PPT 与学习样稿或模板在文件或内容上重合，只能用于回归观察。仅匹配封存记录时继续做独立检查。匹配旧版无用途标记的摘要时，报告会说明独立性待核。用途和摘要不发送给模型。未匹配到摘要也不能单独证明材料从未被使用。

学习时可以按资料代号和原址查看授权范围内的历史交付页，也可检索原词。返回的 `role=history` 标记与项目事实分开。PPT 按页提供图元计数，最多列出前 256 个图元的源坐标、简短文字和文件声明的连接端点，超出时标记截断。组内坐标需按父级解释。平铺的矢量线段、图片和视觉邻近都不能直接证明设备之间的关系。发现与对照可看授权样例，分组比较只能查阅本组样例。被封存的位置不会出现在检索和图元记录中。独立试做和新项目出稿仅查询当次输入。

## 不启动 Studio 也能评测

以下命令在完整源码目录运行。执行包本身只含运行、导出与技术复核。执行端不持有验收方的参考稿、用例预期或评分脚本。用可信渠道取得的定义摘要设置 `PIN`，不要用待检查文件自行宣称的值作信任依据。

```sh
# 直接检查一份可信的 PPTX，无需 Agent 和参考稿。也可以只读原生对象，省略 --trusted-local。
python -m kowiki quality visual --pptx delivery.pptx --trusted-local \
  --visual-profile briefing --out visual.json

# 从冻结的运行结果出发，读取实际成品、记录和血缘。
python -m kowiki quality run --agent agent.json --pin "$PIN" \
  --dir result --delivery-mode autonomous --rubric acceptance.xlsx --actual-images pages --out comparison.json

# 按独立准备的行为用例验证规则。只把必要定义及用例的输入交给模型。
python -m kowiki quality exercise \
  --agent agent.json --pin "$PIN" --cases behavior.json --host --out exercise.json

# 本机受信操作员在独立的工作区副本上对照某个项目当前修订。
python -m kowiki quality project --dir "$WORK" --id "$PROJECT" \
  --rubric acceptance.xlsx --gold reference.pptx --probes probes.json --out project-report.json
```

- `run` 和 `exercise` 接受已发布定义。隔离试做时显式追加 `--trial`。报告文件须为新路径。命令执行成功代表完成复核，查看 `technical`、`incomplete`、`delivery.state` 或 `exercises.rows` 判断具体结果。两条命令都不能替代团队的发布审批。
- `run` 默认按自主出稿检查。提供独立要素表、原稿、成品页图或明确选择 `--delivery-mode autonomous`。传入 `--gold` 仅增加对照。明确要求复刻时用 `--delivery-mode template --gold reference.pptx`，缺页会阻断。按页码对齐只作诊断。旧要素表如直接引用页或图元标识，换版后可能找不到目标。保留原始失败和映射变更记录，再复核含义、单位和出处。
- `visual` 和 `run` 都接受 `--actual-images` 或 `--trusted-local`。模型单稿检查用 `--visual-quality`，可用 `--visual-profile general|briefing|technical` 和 `--visual-goal` 指定用途。双图判读用 `run --multimodal`，另需原稿和 `--gold-images`。已获授权的当前验收会话加 `--host` [逐轮作答](full-study.md#当前会话如何逐轮作答)。默认不跨命令缓存，可用项目专属的 `--cache-dir` 复用实图及判读。见[视觉质量与判读边界](studio-assessment.md#单独检查成品的视觉质量)。
- `exercise` 只接受 `behavior` 用例。对照[本体验收用例](studio-assessment.md)填写决策、结果属性、输入、预期和关键性。输入须包含判断依赖的上下文。预期未知用 JSON 的 `null`，勿把待核当作 0。
- `project` 使用本地工作区权限，适用于可信的本地运维环境，禁止将目录访问作为远程多用户接口。运行前备份或使用副本。业务对照、独立性和人工判读的具体含义见[评测说明](studio-assessment.md)。

### 脱离 Studio 评测一个要素

独立学习目录完成原件对照后，可用 `--preview` 导出仍有待访谈项的试评版本。省略该选项时仍需完成本轮访谈。使用导出时的摘要、当前定义中的决策标识和要素原名。

```sh
python3 -m kowiki.agent.authoring --dir learning export --preview \
  --id review-agent --name "盘点助手" --out preview.json
python3 -m kowiki quality decision \
  --agent preview.json --pin "$PIN" --trial --dir learning \
  --decision business.chase --element "跟进" --out check.json --host
```

有多个历史项目时传 `--case` 指定其中一个。省略 `--element` 回放整项决策。使用 Ko-wiki 源码目录中的评测器执行，交付给使用者的运行包不包含历史答案。报告含内部原文与查询片段，按学习资料的权限保管。详见[结果解释](studio-assessment.md#按要素核对一项决策)。

### 在本地复核两次 Flash 调用

选择同一发布版、同一项目范围、相同文件和相同用户要求，分别从独立入口和 Studio 运行一次。工作台生成后立即下载原始 PPT 和「交付评测」中的 JSON，保留在同一修订。开发工作台中可从同一次试做下载 PPT 和「下载原始回执」。不要用浏览器解析后另存的 JSON 替代回执。部分小数的文本形式会变化，导致摘要不一致。回到源码目录执行以下命令。两个入口如用的是同一试做定义，再追加 `--trial`。

```sh
python -m kowiki quality hosts --agent agent.json --pin "$PIN" \
  --dir result --web-report download.json --web-pptx download.pptx \
  --dsh-flash --out host-check.json
```

该命令不调用模型，不需要网页服务或登录。它核对版本、范围、输入、模型配置、首轮请求、回执与实际文件。启用 `--dsh-flash` 时还要求回执标明同一版 dsh、当前 Flash 配置，且两份运行记录不得相同。条件或文件不符返回 1，记录不完整或技术检查阻断返回 2。通过时仍须另验业务内容。报告中的页数、表格数和连线数来自实际 PPT。对照脚本不采信自然语言中的自报数量。摘要核对不能证明记录来源可信。

真实模型后续步骤可以不同。另在 CI 用固定模型回执逐项对照页面、判断和血缘。两类检查的范围见[架构原则](architecture.md)。

### 把网页试做稿带走复核

在开发工作台中下载对应版本的试做定义和「离线复核包」。定义与运行时用于重新执行，复核包用于检查已经生成的那一稿。复核包包含本次实际交付、运行回执、原始工作稿、血缘和技术评测。它不打包账号、历史原件或独立验收资料，但含有项目事实和来源，需按项目权限保管。旧试做没有原工作稿时只提供已有回执。

在受信环境中核对定义、试做范围与包来源。把下载文件分别存为 `agent.json` 和 `result.zip`，使用此前确认的 `PIN`。以下命令与独立运行使用同一入口，无需启动网页或调用模型。

```sh
mkdir web-result
python -m zipfile -e result.zip web-result
python -m kowiki.agent verify --agent agent.json --pin "$PIN" --trial --dir web-result
python -m kowiki quality run --agent agent.json --pin "$PIN" --trial \
  --dir web-result --gold reference.pptx --out web-check.json
```

宿主可独立保存 `run` 返回的运行摘要，使用 `verify --run-pin "$RUN"` 核对历史步骤。多件绑定另有 `resultDigest` 对应的 `--result-pin`。请从独立留存的回执取值。

`verify` 失败时先查 `changed`。文件未变仍可能是原稿自报未完成或技术检查已阻断。这两种情况可以继续做对照，不能据此签认。`quality run` 还可以使用独立要素表或成对的渲染目录。

未发布候选也可以在[对话中试用和收集建议](builder.md#用同一入口对话和改进-agent)，不创建使用项目。以下命令仅适用于需要创建隔离试做项目的演练。

## 在隔离演练区试用未发布定义

另建空目录，保留本机模型配置，按演练区团队显式设置 `KOWIKI_BUILDER_MODEL_TEAMS` 和 `KOWIKI_AGENT_TRIAL_TEAMS`。以下命令以本机演练团队为例。

```sh
KOWIKI_MODEL_PROVIDER=dsh KOWIKI_BUILDER_MODEL_TEAMS=team-studio \
KOWIKI_AGENT_TRIAL_TEAMS=team-studio KOWIKI_AGENT_RENDER_CHECK=1 \
python -m kowiki studio serve --builder-lab --dir "$HOME/ko-trial-lab" --port 8871
```

只供本机合成资料演练。开发者在工作台形成可运行候选后，从「运行与反馈」选择「在工作台试用」。系统记录试做修订与摘要，不生成发布记录。用同一候选导出试做包即可在另一台主机复核。模拟访谈仍阻止正式发布。正式部署不要设置试用授权，不要开放本机演练服务。

关于能力归属和提交检查，见[架构原则](architecture.md)。


## 回归检查

```sh
python -m unittest kowiki.tests.test_portable_agent kowiki.tests.test_harness kowiki.tests.test_dialogue kowiki.tests.test_delivery_budget
PYTHON="$(command -v python)" node kowiki/tests/agent_browser.cjs
PYTHON="$(command -v python)" node kowiki/tests/harness_browser.cjs
```

桌面回归需要 Playwright 与 Chromium，可设置 `CHROMIUM_PATH`。回归使用临时目录和合成模型回执，测试浏览器交互、权限、版本与成品，不能证明模型在真实项目中的正确率。
