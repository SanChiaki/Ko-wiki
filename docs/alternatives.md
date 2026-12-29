# 保留试算，在采用时核对委托

如果一项只读工具同时支持“现货”和“现货加在途”，Agent 可以先算一个口径，也可以试算另一个，最后选回第一份。交付内容取决于本次委托。只问两种口径相差多少，就并列交付。要求报现货时，即使两个数字碰巧一样，指定的统计口径仍要核对。若只要求每项数量与独立清点一致，满足要求的其他方法也可以采用。

## 适用范围

这是[按业务取舍调用工具](option-decisions.md)的可选试做能力。宿主从未附加策略的候选开始，核对输入、问题、各选项的真实作用和已获授权的工具版本。普通对话、自由出稿、直接取表、直接选参和原有 `policy` 路径均保留原行为。已生效的 `policy` 不能自行降级。不要用这个接口放宽查询、外发、写入或审批权限。

| 本次授权的用途 | Agent 可选的结果 | 采用条件 |
|---|---|---|
| `proposal` | 一个建议 | 默认没有方法或目标限制，明示待复核 |
| `baseline` | 一个拟采用方案 | 宿主必须给出指定方法、结果检查或两者，逐一通过后才能出稿 |
| `compare` | 至少两案 | 实际选项组合不同，按需声明必须产生差异的业务问题 |
| `conditional` | 至少两案 | 同上，另须给出确实需要确认的问题，各件均显示基线待确认 |

宿主依据本次委托选择用途，独立保管委托、确认人及适用范围的证据。建议来自学习，不会变成必选项。用途、方法和结果目标随定义固定，模型不能在选择时改写。拟采用方案仍待复核，完成比较也不会获得执行权限。若有明确的禁止操作，应在授权工具之前处理。

## 创建试做候选

沿用原有问题与效果声明。例中 `candidate` 是已核对的未绑定候选，`base_pin` 为另存的定义摘要。示例可直接省略 `record` 与 `study_pin`，仅在确有合规来源时传入同一版本和委托下的私有提炼记录与独立摘要。

```python
from kowiki.agent.authoring import option_study
from kowiki.agent.runtime import Run

request = "对照现货和含在途的两种口径，保留各自明细。"
agent = option_study.alternatives(
    candidate, pin=base_pin, scope="库存复核", request=request,
    use="compare", vary=["countTransit"],
)
run = Run(agent, inputs, "库存复核", instruction=request,
          pin=agent["digest"], allow_trial=True, result_tools=authorized_tools)
result = run.drive(invoke)
```

- 仅当委托指定方法时，才用 `method={"countTransit": "仅报现货"}` 固定相应的业务答案。其余问题仍由 Agent 决定。比较时不能同时固定和改变同一问题。
- 仅当委托人明确要求某种假设也要实际试算时，可传 `required_trials=[{"countTransit": "计入在途"}]`。这只在采用时核对计算回执。一次计算可覆盖多个条件，次序不限。模型可以选回更早的结果，未采用的假设不会自动出现在单案文件中。不能从历史偏好、建议或某个结果目标推定委托人要求走特定步骤。
- 委托只指定结果时，通过 `check={"id": "recount", "sha256": checked_version, "description": "各项与本次独立清点一致"}` 声明检查目标，并单独授权 `Run(..., result_checks={("recount", checked_version): check_counts})`。工作区的 `checkpoint_trial` 接受同样的两个工具注册表。
- 用 `option_study.prepare`、`reconcile` 生成的私有记录可通过 `record=private_record, study_pin=study_pin` 提供建议。从提炼前的候选调用 `alternatives`，不要把已锁定的策略当成候选。可用 `check_record` 复核附带建议的绑定。缺少建议或建议不完整仍可以自己选择。
- 审阅答复格式或引用不合规时，`reconcile` 默认报错。宿主显式传入 `withhold_invalid=True` 可以保留整次待核的记录。保留原答摘要和未采信的阅读序号，整次不产生建议，不能通过另一份答复补选。缺失原答、版本或提示不匹配仍会报错。
- 若要求的做法不能被授权工具准确表达，可先试算已支持的假设，提出缺口或请求确认。宿主不能把近似选项登记为客户指定的方法。只有获准的其他能力可以补充检查。
- 若拟采用方案指定的答案单项均合法，合在一起却没有对应工具行为，`deliveryProgress.unavailable` 会指出冲突的问题和可用的澄清请求。指定方法不满足时不能采用，但仍可试算。明确要求观察的假设无法实现时，`trials` 单列受影响的试算。仅某一次自选假设不可行时，Agent 可以换一种假设，不会因此永久锁定。

## 从证据到选择

多件绑定的试算可以[按需查看定义和样例](bound-delivery.md#按需查看学习结果)。单独用 `inspect` 展开字段映射或切换显示，不会采纳建议、改选方案或推进文件回读。

取证后由 Agent 决定试算多少次和何时结束。可以只算一次。以下消息示意对照流程，每步在收到上一步的真实响应后发送，标识须替换成当次返回值。

```jsonl
{"tool":"record","items":[{"id":"raw","label":"原表","sql":"SELECT * FROM T1"}]}
{"tool":"decide","answers":{"countTransit":"仅报现货"}}
{"tool":"compute","decision":"第一次的判断标识"}
{"tool":"decide","purpose":"explore","answers":{"countTransit":"计入在途"}}
{"tool":"compute","decision":"第二次的判断标识"}
{"tool":"inspect","result":"第一次的结果标识","dataset":"lots","offset":0}
{"tool":"draft","results":["第一次的结果标识","第二次的结果标识"]}
```

- `purpose` 只记录意图，默认 `candidate`。两种试算都要满足自身调用权限、输入、取证和参数唯一性检查。`decide` 的标识单次有效。可用 `{"tool":"decide","use":"advice"}` 引用完整且适用的建议，也可直接作答。
- 候选仅限当前会话。重复查阅同一原表可以保留结果。重新打开输入会使旧候选失效。单案用 `draft.result`，多案用 `draft.results`。选择时复核委托、选定的原表、口径与目标。检查失败会清除旧稿，保留试算，返回差异。系统不替换所选方案。
- 查阅候选明细不能代替逐件 `inspect.file`。每次换稿后重新回读全部实物，核对后发 `{"tool":"finish","summary":"bound"}`。无法继续时可 `defer` 列出问题标识，附可选的 `gap`。若缺少独立证据或能力，无需追问无关的选项，可仅发 `{"tool":"defer","gap":"缺一批独立清点记录"}`。未完稿的缺口说明仅供核对。
- 工作区收到 `ClarificationRequired` 时，可读取 `questions`、`gap`、`run_id` 和完整运行回执副本 `run`。获授权的宿主负责按原权限保存回执。暂停不生成正式项目，不将试算转为基线。
- `ko-selection/1` 只保存所选结果的有序列表、公共原表、采用记录和摘要。各交付件包含同一张口径对照表，各方案的主键、日期轴和视图独立。单独计算不依赖文件格式。未采用方案的选项、依据和结果摘要保留在运行记录中，若要重看全部原始返回，宿主还须留存授权调用记录。

## 宿主检查与复核

`--stdio` 继续只将 `prompt` 帧交给模型，`operation` 帧交给独立授权的只读工具。若便携包清单有 `requiredCheck`，还要单独核对和传入 `--result-check id@sha256`。只允许事先登记的检查函数，不按材料中的路径或指令运行。

`assessment` 帧含检查工具标识、版本、委托摘要 `context`、用途 `use`、目标说明 `goal`、有序结果摘要 `selected`、原表 `inputs` 和所选 `candidates` 的实际 `options` 与 `datasets`。每次发送都带独立的顶层 `nonce`。宿主核对当前授权和 `request == fingerprint({"assessment": frame["assessment"], "nonce": frame["nonce"]})`，逐次调用登记的检查，返回原 `request` 以及 `verdict`，禁止将检查帧交给模型。普通 `operation` 帧保持原约定。Python 回调接收去掉工具标识和版本的载荷，直接返回 `verdict`。

传输中的一次性标识防止旧答复被误当作新答复。运行内保存的采用摘要绑定委托与有序结果，可供确定性回放。宿主仍须验证外部证据的版本和时效。Python 适配器可以保留并修改 `Run.context()` 返回的观察副本，完稿校验始终使用宿主最初核准的定义。

```json
{"request":"原请求摘要","verdict":{"status":"unproven","detail":"缺一批清点记录，不能确认全部数量。"}}
```

`satisfied` 表示目标有充分依据，`rejected` 表示存在具体反例，`unproven` 表示证据不足。只有第一种能通过。只将可对模型公开的简洁差异放进 `detail`。工具不可用、回执错配或无法证明时保留试算，暂停出稿。使用独立核算、已授权的证明或明确的判据。仅凭已试过的几个选项无法证明全局最优。验收材料和参考答案应始终隔离。

在 `deliveryProgress` 中，`recentChecks` 提示最近至多六组尚未通过的选择。每条都对应有序的方案标识。两案一起未通过不影响任一方案用于其他选择。`untriedByGroup` 只列各组选项中尚未观察的行为，无须逐项尝试。若有新依据，允许原样再检。已出稿的 `assessment` 告知 Agent 本次已核对的结果目标，仍需检查文件内容，Agent 可以保留异议。

单独保存结束帧的 `run` 和 `resultDigest`，用 `verify --run-pin "$RUN" --result-pin "$RESULT"` 复核。回放核对实际文件、口径、每次判断、选中的计算、采用检查及交付用途，依赖另存的可信摘要，不重新执行宿主检查。摘要不能证明工具可靠或宿主有权授权。授予人、决策标准、证明能力和最终发布均由宿主负责。双入口回归及反例见 `kowiki/tests/test_alternatives.py`。

## 可选的历史参考

适用于同一 Agent 有审阅记录的多方案试做。没有单独授权时，原提示和工具调用不变。历史参考只在核对本次原表后、选择或比较方案时显示。它不填参数、不调整顺序、不触发计算，不影响已绑定的方法、检查、必需试算和用途。整组未决的建议仍不能用 `use:advice` 执行。

### 准备和核准

先按[选参依据](option-decisions.md)取得私有记录及独立保存的摘要，再从同一未绑定候选调用 `alternatives(..., record=private_record, study_pin=study_pin)`。使用实际获准的本次输入和顺序。下面的编号仅作示意，应由宿主从 `private_record["evidence"]` 的原件中挑选完整条款。

```python
from kowiki.agent.authoring import option_study
from kowiki.sources import fingerprint

packet = option_study.reference(
    agent, pin=agent_pin, record=private_record, study_pin=study_pin,
    scope=scope, request=request, attachments=inputs, refs=["E2", "E3"],
    reading={
        "when": "只在月末已关账的范围内",
        "preference": "现存量排除预报库存",
        "limits": "未说明平时清点的口径",
    },
)
```

- 省略 `reading` 则逐行取审阅时登记的原文，仅限同一来源且行号连续的片段。登记阶段已去掉行首尾空白。两种表达均只允许一至六个原件编号，正文合计至多 480 字。过长时应缩小主题，保留必要限定。
- 由有权人员在项目内核对出处、版本、完整条件、未决范围、反例与展示权。保存私有复核记录及经核准的 `fingerprint(packet)`，不要从待验请求中现算授权摘要。若补充新判断，请另行访谈。引文连续和摘要一致无法证明解读正确。运行时不会从无效答复提取建议。
- 参考同时绑定试做定义、审阅、范围、委托和本次原表的登记摘要。换一项就要重新核对。原件、解读、批准记录和授权回调均在便携包外。

### 展示与核对

Python 的 `Run` 和工作区的 `checkpoint_trial` 接受独立的 `reference_pin` 与 `reference_reader`。每次准备显示参考都会重新调用 `reference_reader(query)`。宿主核对当前操作者、模型、材料、用途、有效期、目标以及摘要。获准后返回封存的 `packet`，已撤权或暂不展示则返回 `None`，仍可正常试算。返回包不符或通道出错时停止本次请求，不静默改用别的材料。

便携运行须另加 `--reference-pin "$HISTORY"`，仅限 `--stdio`。宿主接到 `reference` 帧时核对 `request == fingerprint({"reference": frame["reference"], "nonce": frame["nonce"]})`。其中 `reference` 是上述 query，含 packet 的 target 各字段、pin 和当前 step。每次复核授权后只返回原 `request` 和 `packet`，无权时 packet 为 null。仅把 `prompt` 帧交给模型。

回执的 `historicalReference` 记录摘要和每次形成上下文的轮次、是否展示。同一轮重复读取会重新授权并分别记录。宿主另存各帧、运行摘要及结果摘要。核对实物须同时提供 `--reference-pin`、`--run-pin` 和 `--result-pin`。可在授权范围内按相同输入、历史授权响应和原始工具答复离线重建提示，核对各轮的 `input_sha256`。展示不能证明 Agent 采纳或理解过参考。

提示和宿主日志可能含有获准的原话。运行时不把参考自动写入事件、结构化结果、工作稿或交付文件。展示后发生错误时不回显原始失败请求。撤回展示权只能阻止未来再次分发，不能收回已发出的内容。模型仍可能自行复述，需复核它写的自由文本、取证记录及宿主日志，不应传入无权让本次模型看到的文字。

## 试做时只保留候选原文

原文单独读不完整，或需要区分未提议、待核和另行调查时，可看[渐进式学习](progressive-learning.md)。它沿用本节的试做展示入口。

已有完整、获准的短条款，但没有足够依据给出整套参数时，可选这条路径。没有值得保留的内容可直接运行普通试做。对需要生成可执行建议、裁决冲突或涉及正式承诺的知识，仍需原有审阅与批准。以下示例中的 `base` 是没有政策或选案约束的试做定义。摘要从独立保管的记录读取。

```python
from kowiki.agent.authoring import option_study, passages
from kowiki.sources import fingerprint

# 每个来源项须包含完整适用条件和例外。先在项目内核对来源、范围及展示权。
batch = passages.prepare(base, pin=base_pin, scope=scope, originals=originals)
# 宿主发出请求时记录批次摘要。原始答复跟随该请求返回，模型只写 keep 和 review。
batch_pin = fingerprint(batch)
reply = {"packet": batch_pin, "answer": current_session(batch["prompt"])}
record = passages.reconcile(batch, reply, pin=batch_pin)
record_pin = fingerprint(record)
# 分开保存私有原件、批次、答复和记录摘要。宿主另行核实本次需要引用的完整条款。
terms = dict(scope=scope, request=request, record=record, study_pin=record_pin)
agent = option_study.alternatives(base, pin=base_pin, passage=approved_id, **terms)
trial_pin = agent["digest"]
packet = option_study.reference(agent, pin=trial_pin, attachments=inputs,
                               refs=[approved_id], **terms)
```

- 以宿主发送时登记的批次为准。已有阅读中若能确认同一原文、编号、范围与试做版本，可复用当时绑定的答复。不能按收到答复时碰巧在用的批次补签。协议能发现串批，无法证明人的审核质量。已经核准且可直接使用的条款无需单独请模型筛选。
- 答复仅分 `keep` 与 `review` 两个编号列表，可同时为空。每个来源项的首行编号代表整项。一个批次最多 500 行，编号及原文记录最多 120000 字节。单项 1 至 6 个非空行，可用 LF 或 CRLF 换行，保留原有空格缩进，连同换行最多 480 个字符，超长或必须跨项解释的条款改用原审阅流程，不可截断。自动程序不能证明原文完整、无冲突或真实有效。
- 私有记录可在同一试做版本、同一范围内用于不同委托。每个委托重新核准一条原文、目标试做和输入，并按上节的 `reference_pin` 与 `reference_reader` 逐次授权。可省略引用或后续拒绝展示。撤权无法抹除此前已见的文字。摘要用于核对内容，不能替代人员授权。
- 条款不能产生选项建议或登记为正式版本。试做不会把原句写进定义、计算或选案结果。原件、私有记录、包含原句的提示和诊断须留在授权环境。当前范围仅覆盖已有多方案工具的试做，未引入跨 Agent 共享、自动检索或自动升级。

## 仅观察首次通过检查的选案

新建多方案试做可向 `run --trial` 加 `--stop-at-selection`，或向 `Run` 和工作区 `checkpoint_trial` 传 `stop_at_selection=True`。选案与历史参考可分别启用。不能用于发布版、续稿、检查点、渲染检查或独立交付。原有提示和工具顺序保持不变，Agent 可探索、比较与暂停。首次 `draft` 通过用途、试算、方法与采用检查之后，立即保存采用回执及结构化结果，不调用出件。这一观察早于成品格式验证，不能预测 Agent 见到工作稿后会否改选。

命令行仍以退出码 1 和 `ok=false` 标明交付未完成。`kind=selection` 且 `observed=true` 才表示取得观察，目录中只保存 `run.json`、`selection.json`。暂停不生成选案。工作区入口返回运行结果，既不登记项目也不保存交付文件。选案从不算业务验收、正式基线或成品，不能交给交付 `verify`。独立评测器应分别用本次目标检查所选决策、用原输入复算结构化结果。出件评测仍须另行完成整条流程，检查文件及最终改选。

工作区和 Python 在提前停止模式下直接返回结果。检查 `result["run"]["kind"]`，仅 `selection` 有 `result["selection"]`。`clarification` 表示暂停，保留问题与缺口。观察模式不抛工作区正常出件路径的 `ClarificationRequired`，也不存项目。原表、选案、错误诊断和历史授权记录均按受控材料保管。

单独用 `python3 -m kowiki.agent verify-selection` 复核观察。提供 `--trial --agent ... --pin ... --dir ... --scope ... --input ... --run-pin ... --result-pin ...`，原有委托用 `--request`，有历史授权时补 `--reference-pin`。各摘要必须由宿主在原作业中另存，多份输入按原顺序重复传入。也可调用 `kowiki.agent.runtime.verify_selection`。复核会重读原表、核对选定版本、步骤和采用记录，不重新运行工具或模型。退出 0、`verified=true` 仅表示观察与宿主保管的记录相符，仍是 `delivered=false`、`businessAccepted=false`。自行从待查目录计算摘要不能证明其来源。

评测时分别看本次授权目标下的实际选择、原表推导出的业务对象及属性、最终交付文件与最后选择的对应。若看到初稿后改选，保留每次成功的 `draft`，首末分别评分。已试算未选用、重复提交同版和改选后又选回都要区分。文件忠实表达了错误结果时，错误归到对应业务层。自然语言含义不能客观核对时另列待判读，避免依靠几个词直接判定通过。
