# 在同一 Agent 内按需学习

普通任务照常运行。只有明确发起学习，才读获准材料、保存私人提议或额外请求模型。本功能不改变通读、访谈、发布或交付验收的要求。它也可用于术语说明等没有备选参数的任务。

## 先看额外投入会改变什么

- 能直接从本次材料读取的值留在本案。能改变下次处理、条件和例外完整的短条款，保留原文即可。
- 限定跨段、同一范围内存在冲突、原文送达后仍有重要分歧、反复查证成本高或单次后果严重，均可提议一次最小调查。指出可能改变的结果和能推翻解释的例子。无需先积累若干次失败。
- 未知条件继续留空，必要时只找人确认影响承诺的分歧。已经有同样便宜可靠的做法，可以到此为止。一次调查可能发现取证、工具或评测有误，并不一定产生可用解释。
- 要不要保留深入整理的版本，另看同源对照、关键反例、适用范围、成本与维护人。修复和退化逐项列出。只有新增事实或没有有效反例时，不据此扩大使用。不得用平均节省抵消越权、错误承诺或丧失合法选法。

## 一次阅读和单独调查

由可信宿主按主体、范围、用途和接收方先筛出有权材料。学习、展示原文、使用解读、提交和发布是不同权限。`agent` 使用本版摘要，`audience` 绑定这一次的接收范围。来源事件和版本由宿主保管，同事件同版同定位只读一次，不能靠同一原文多份副本投票。

```python
from kowiki.agent.authoring import progressive
from kowiki.sources import fingerprint

packet = progressive.prepare(
    agent=agent_pin, scope="设备说明", audience=recipient_pin, goal="解释面板的空白值",
    sources=[{"event": "说明书", "revision": "4", "location": "第三节",
              "text": "本系列设备未上报显示空白，零读数才显示零。"}])
pin = fingerprint(packet)
result = progressive.consider(packet, pin=pin, invoke=current_host)
coverage = progressive.coverage(packet, result, pin=fingerprint(result))
```

`current_host` 接收一个提示，返回原始答复和宿主输入输出摘要。通过命令行调用时，将获准的 `packet` 保存为私有目录中的 `packet.json`，运行 `python3 -B -m kowiki.agent.authoring --dir 私有目录 consider --pin 请求摘要 --host`。已有 JSONL 宿主可用 `--stdio`。由当前会话作答。也可分开调用 `prompt(packet)` 与 `reconcile(packet, {"packet": pin, "answer": raw}, pin=pin)`，派发时绑定请求摘要。来源编号只在本批有效。答复不能授予权限或指定工具参数。

- 初读支持 `keep`、`review` 和 `study`。均可省略。`coverage` 可抽查未提议位置，不把它们算为错误或明确拒绝。
- 需要进一步调查时，单独调用 `progressive.investigate(packet, pin=pin, refs=["E1"], question="备用仪表是否也采用相同显示？")`。把返回的新请求及其新摘要传入 `consider`。允许直接查一个问题。可返回条件解读 `reading`、缺口 `open` 或空对象。新增专家事实应另建有版本的材料批次，保留前批。
- `proposed` 是建议，`insufficient` 是仍需核实，`empty` 是没有候选，`unsupported` 是没有接入宿主，`failed` 是调用或答复失败。无权材料不得建包。处理空结果和失败均不自动重试、转用其他模型或写入版本。

一个缺口可能只影响一部分判断。例如手册只写明某类设备的空白与零含义不同，未写新型号如何编码。初读可先标记需要核查。若区分已知与未知仍有价值，可以另问“手册对哪些设备写明了什么，哪些型号仍需核实”。核准的解读应保留范围与不确定性。不能从旧型号推断新型号，也不能把待核的原句直接当成已确认规则。若连范围也缺证，就保留问题，等待可核实的依据。

## 构建侧如何提交

`kowiki.builder.service.write` 复用团队开发权限和草稿版本。以下均为显式操作。私人记录与原反馈、正式草稿分开保管。平台不会自动调用这些入口。

| 操作 | 同一 `id`、`rev` 下的字段与结果 |
|---|---|
| `proposalPrompt` | `authorized=True`、`scope`、`goal`、`evidence`。每项为 `material,location`、`feedback` 或 `run,fact`。只读获准学习材料、收件箱消息和已共享运行的可见值。可传 `inquiry={pin, refs, question}`。返回 `packet` 摘要与 `prompt` |
| `saveProposal` | 同样的选择和 `reply={packet, answer}`。重新核权并按批次核对。返回个人 `proposal` 编号。重复保存不新增版本 |
| `readProposal` 或 `dismissProposal` | 凭个人编号核对或搁置。读取返回提议、摘要 `pin` 和抽查范围。搁置不影响其他人 |
| `submitProposal` | `proposal`、`pin`、`confirmed=True`，另给已检查且获准共享的 `title, body, why`。可附当前原评测的 `reportRef` 摘要供追溯。只有已核实的原文或解读可提为待审说明，仍走原 `change → review`。不转发私有请求、报告或运行原件 |

提交前重新核对身份、版本和来源。共享运行撤回或来源失效后，依赖它的待审说明不能合入，可退回。重新共享会产生新的授权。`submitProposal` 和整版 `submit` 独立。主动提交的文字本身会被团队看到，需要提交人事先核实、脱敏。合入的人工文字和历史版本按已有复核、选版及撤销流程治理，撤回不会追删已送出的文字。

材料登记和用途范围分别核对，同样内容在不同范围内不能互代。合入前检查所用原件是否仍可复核。通过后，初读保留的材料或局部调查引用的材料沿用既有输入隔离，保留历史输入回放。只在本批出现但未被采用的材料不会因此新增隔离。撤下已采纳的训练资料时，通过既有 `impact` 步骤复核受影响的定义。

## 正式规则和试做参考分别管理

构建侧的私人提议编号只能用于原草稿。单独试做从受信宿主保管的学习请求和结果开始，`agent` 绑定该次可移植试做的基础版本摘要。构建服务不会把个人编号自动转换成可投放的参考。无备选参数的任务也可以独立初读、调查、按原评审提交文字。下面的逐轮展示只接入现有多方案试做。

获准试做可用 `progressive.offer(packet, result, pin=保存的结果摘要, key="E1")` 取一条原文。核准解读时改用调查请求、对应结果与 `key="reading"`。将返回值作为 `record`，其摘要作为 `study_pin`，同一编号作为 `passage`，按[已有试做接口](alternatives.md#试做时只保留候选原文)创建 `alternatives` 和 `reference`。每项仍限原接口的引用数及长度。过长、冲突未解或只有待查问题时不展示，不能截去限制条件。

`kowiki.workspace.learning.reader(reference, pin=展示包摘要, record=record, refresh=refresh)` 可供试做按轮调用。宿主的 `refresh(target, study, key)` 每次检查接收者、委托、来源版本和对应展示权，返回当前的 `(packet, result)` 或 `None`。撤回原文与撤回衍生使用权分别判定，失效时停用相应引用。授权不明时不提供，记录不符则报错。试做装入的硬限制和受控工具仍走原有授权入口。已发提示不能收回。

两种参考均不生成可执行建议、快捷动作或发布许可。可以试算相反方案、改选、只比较、查证、忽略或暂停。工具调用仍需满足本次授权和明确的硬要求。个人这次没选用不会影响他人。

## 只在原评测侧比较

使用[同一份三层核对](studio-assessment.md)。`preview, report = layers.observe(result, binding=binding, checks=checks, with_evidence=True)` 一次返回预览与本次完整原始业务判据结果。不传判据时第二项为空。既有 `observe` 默认返回值不变。正式报告使用原业务检查与原生文件回读。预览截断、未运行、缺证和独立验收必须分开。

`kowiki.quality.paired.compare(planned, before, after, read=授权读取)` 对已冻结的结果配对。`planned` 按委托编号保存 `basis` 和要追踪的原始 `checks`。`basis` 是同一权限范围、委托、输入、对象标识、工具、模型与预算等共同条件的摘要。两侧按同一编号登记 `basis, outcome, version, sources, report`，后三者为定义、底层信息和原评测报告的独立摘要。超时或失败可只登记 `basis, outcome`。读取函数按摘要返回有权核对的原报告，无法提供时返回空。报告和判据不得送回学习或出稿模型。

配对逐项核对原判据内容、对象路径和版本，无需依赖报告中的行号。条件、判据不同列为不可比。两侧信息不同只比较整条路径。同源不证明盲测、等价送达或因果。缺失的委托仍在分母中。`paired.costs` 以单一单位核算一条路径的学习、执行、额外验证与维护。失败和不适用也算消耗，未知费用留空。首次投入与后续增量分开核算。以上接口都不会为原报告加权、改变签认或自动升级。

建表时从事先登记的委托出发，保留缺失的一侧。按开始时获准的材料判断整条路径有没有机会达标，同时记录执行时真正展示的内容。原料足够却没有送达，仍属于前一种口径的漏失。两个合法选法的预期实例值可能不同，分别按各自选法复算，在配对表中把不同判据单列。只比较已有业务检查的结论时，另交代尚未覆盖的动作、表达和成品检查。
