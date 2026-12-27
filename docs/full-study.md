# 用 dsh 学习几百份混合资料

需要在大文件读完前查看已核片段，或希望在继续学习时先收到问题，可在新任务中选择[学习试点](study-pilots.md)。下文默认流程保持原有授权和覆盖方式。

## 在 DeepSeek Harness 里使用

在有终端权限的会话中打开含 `.agents/skills/kowiki-learn/SKILL.md` 和 `kowiki/` 的源码仓根目录。dsh 按最近的 Git 仓库查找技能，打开外层工作区时不会递归加载子仓库的技能。使用已登录的 dsh 及安装了仓库依赖的 Python。无需启动 Studio。

> /kowiki-learn 学习「资料」文件夹。我同意把这批合成资料的全部文字和图片（含局部放大）发给 dsh Flash。

单个文件、手册目录、书籍、扫描件和混合资料都可以直接登记。先将独立验收件移出目录。文件名、扩展名、目录结构和用户的目标都不能单独证明一份文档是历史成品。以下流程适用于 dsh 中的统一 Skill，工作台和旧项目的显式配对入口仍可用。

| 实际内容和约束 | 自动判断与结果 |
| --- | --- |
| 资料里有专家列出的业务要素，尚无配对案例 | Agent 从原文建立本体草稿，后续知识按检查点补充依据和规则，记录缺口和冲突 |
| 只有教材、规范、案例说明或无配对的成品 | `knowledge`，写来源页、主题页和总览，保留出处和疑点 |
| 可交叉核对的同一项目原始输入、实际成品，可另有手册 | `ability`，先整理知识再继续试做、原件对照和归纳，缺少明示目标时从成品中推断 |
| 同类交付分散在多个项目，每个项目的输入和成品都有明确的对应标识 | 按原文标识分开核对，每组都通过且目标一致才学共同能力。查询按项目隔离 |
| 输入和成品只在不同项目间凑得齐、对象不符或一个文件混入两种角色 | 保留知识，说明配对缺口。请按实际项目分开，不跨项目拼接 |
| 明确要求只建库 | `--mode knowledge`，即使材料齐全也不试做 |
| 明确要求学会交付、材料却不足 | 保留登记的 Agent 和有依据的知识，状态 `needs_examples` 提示缺口，未核实的能力不可试用 |

资料角色先由 dsh 逐块判断，输入不含文件名或用户诉求。引擎核对每块引文和主题引用。发现输入与成品后，再把双方依据和诉求交给 dsh 检查项目、对象、时间范围、可重做性和目标。同一项目的大批候选分窗口核对，窗口间保留共同的输入和成品。多个项目需要能在原文核实的项目代号或完整名称，每份候选原件只能归属一个项目。各自复核后，再核对是否能复用同一交付目标。`route.cases` 是对应关系，盲试只接收输入一侧的匿名分组。任一组不能确认时保留为知识。对模型判断存疑可查看完整 `status` 的 `route.evidence` 和 `route.checks`。图像观察是待核推断。全量送读的覆盖报告和知识归纳的正确性应分别核对。

技能先登记并核对数量。尚未明确授权的批次应停在登记阶段，确认图文发送范围后继续。已授权则按默认图文流程运行，获准的非空内容全量送读，并发上限默认 4。首次只授权文字就不发送图像。模型调用会消耗额度。外层会话可读技能和执行命令，内层学习请求关闭 shell、文件和技能工具，用独立临时目录保存 dsh 运行状态，登录仍由 dsh 自己管理。

学习目录默认放 `.kowiki-study/项目名`，已加入本仓的 Git 忽略列表。可以指定其他受控位置。用 `/kowiki-learn 只查看 .kowiki-study/项目名 的进度` 检查覆盖、图像疑点和访谈待办。恢复同一批次时指明原学习目录。目录不会自动同步改动过的原件。答复由人提供并记录来源，技能不代答、审批或发布。

## 从通读到独立试做

使用安装了项目依赖的 Python。模型调用只通过 dsh。以下示例中的目录都可替换，`init` 只登记。请在获准发送本批图文后执行 `learn`。

```sh
python3 -m kowiki.agent.authoring --dir .kowiki-study/demo init --materials ./资料 --summary
python3 -m kowiki.agent.authoring --dir .kowiki-study/demo learn --allow-dsh --allow-images --summary
python3 -m kowiki.agent.authoring --dir .kowiki-study/demo status --summary
python3 -m kowiki.agent.authoring --dir .kowiki-study/demo notes --ref doc1@1
python3 -m kowiki wiki --root .kowiki-study/demo/knowledge search "盘点"
```

- 可重复 `--materials`，可加 `--goal '核对每笔借还，标出待核项'`。只通读和判断时在首次 `learn` 加 `--once`，下一次单步才建库，之后每次推进一个能力阶段。继续原批次时沿用首次授权，运行同一条 `learn`，不要重复 `init`。在原学习目录用 `answer` 答复待访谈项，用 `export` 导出试做定义。
- 学习目录保存受控的原件快照、核图记录、分块引文与 `route.json`。默认 Wiki 在本批次的 `knowledge/` 内，`wiki/overview.md` 是阅读入口。`derived/learning.json` 将资料编号、原件摘要、角色与来源页及主题页相连。页面在临时目录中编排，通过校验、推理、索引后整体写入。看见 `complete_with_gaps` 时检查未读文件和图像。
- 下一批需要续写指定库时，在**新目录**初始化时附加 `--base-wiki .kowiki-study/demo/knowledge`。这会复制选定库的原件、页面、规约和日志到受控快照，按内容摘要去重，在同类型同名的自动主题后补充新依据。旧库不变。旧库只供本轮续写，模型只会读取本次明确登记的材料。要复用以前的说明，可对每篇获准页面加一个 `--wiki-ref 页面ID`，或把获准的 Markdown 页面单独加入 `--materials`，同时核对来源版本。不会自动遍历个人库或向其他项目共享。
- `ability/` 存放独立能力学习项目。前面读过的资料改按核实后的角色使用，同一批文字和图片不再整体送读。盲试只可见本次输入，历史交付、手册、Wiki 综述和评测答案不进入盲试。后续核对和归纳可回查授权原件。完整 `status` 的 `knowledgeTrace` 按决策列出直接引用的原件位置和对应来源页，关联主题只供进一步阅读。
- `kowiki-ingest` 保留为旧兼容入口，默认走知识学习。只有明确要求维护已有全局库时才按原 Wiki 规约办理。

### 从清单开始构建本体

在 Harness 中可以直接说明“用这批资料构建器材核验 Agent”。把专家清单和规范放在同一批即可。登记时只记录材料和 Agent 身份。获准学习后，dsh 根据正文判断哪些材料定义判断范围，并在原始位置核实分组、条目和别名。Agent 可以把几个相关要素归到一个判断，也可以区分不同分组中的同名条目。宿主只提供通用的原文位置，检查每个编号是否有引用或排除理由。覆盖全部编号不能保证语义理解无误。

如果已经知道清单的位置，可在 `init` 加 `--elements ./要素清单.xlsx`，需共同确定初始范围的多份清单可重复此参数。同一文件路径已在 `--materials` 范围内时只登记一次。也可先只用 `init --elements ./要素清单.xlsx --agent-name "器材核验"` 建立初始范围。只有清单时，判断条件保留缺口。未经核实的内容不会变成交付能力。

识别清单后会提前安排一次整合，连同此前已提交的知识一起核对。以后的检查点处理新增和改变的主题。每组核对全部主题和要素编号。模型只能选择给定的引文。原文修订会替换旧的映射，互相冲突的依据暂停相关规则，仍可用旧版本查原结论。没有配对案例或仍有用途不明的材料时，也能查询这些结果。后到清单中的相同要素补充原文出处，新增要素列在 `scopeReview` 中，摘要用 `newElements` 报数，不直接扩展已确定的范围。

```sh
python3 -m kowiki.agent.authoring --dir .kowiki-study/demo ontology
python3 -m kowiki.agent.authoring --dir .kowiki-study/demo ontology --element "归还期限"
python3 -m kowiki.agent.authoring --dir .kowiki-study/demo ontology --at CP-0001 --graph
```

- `elements` 统计已列入的要素，`decisions` 统计判断，`supported` 统计有可用依据的要素，`withRules` 统计已有明示判断条件的要素。另列 `notCovered`、`conflicts`、`verifySource` 和 `pending`，分别表示缺依据的要素、存在分歧的要素、来源需复核的要素和待核建议数。一次判断可涉及多个要素。按 `--start` 继续翻页。
- 明确的引用可补充证据。对可信度高或中等的直接参考，只有高信心匹配的通用规则原文能进入判断草稿。中等可信度的规则标记来源待核。案例仅作参考。新结构、冲突、低可信、用途不明和图像推断留待核实。清单不能为自身提供规则。
- 本批建库后，`knowledge/derived/impact.json` 保留原表位置、主题、原文和待核原因。`proposed.patch.yaml` 列示采用、待核及未覆盖项。`ontology-draft.json` 和 `ontology-draft.yaml` 由同一检查点生成。遇到同名文件内容不一致，保留原文件并另存自动结果，以 `status --summary` 返回的 `ontologyFiles` 目录为准。Studio 关联的学习中 Agent 展示同一份草稿。能力归纳可参考已核实的范围，盲试仍只看案例输入。
- 旧版已建库的知识批次可补接清单。先确认本批证据及新清单文字均已获准发送，再在原学习目录执行下一条命令。引擎读取已核实的通读记录和现有结论，只为范围识别和影响判断请求 dsh。保留原件、Wiki 正文和登记版本，不会读取新清单中的图像。已有范围不能通过这条命令直接替换。

```sh
python3 -m kowiki.agent.authoring --dir .kowiki-study/demo learn --allow-dsh --elements ./要素清单.xlsx --summary
```

### 不等整批结束，先查已读材料

用 `--materials` 登记的资料逐份推进。纯文本可立即通读。图像清点在后台进行，一份材料自己的图片和放大请求都有结果后，就将视觉观察连同该份正文送读。可读正文不会因别的文件含图而等待。若有多个待处理的文件，优先推进剩余图片较少的文件。读图、正文和增量整合共用 `KOWIKI_STUDY_WORKERS` 个名额，默认 4，可设 1 到 8。并发只改变处理顺序，材料、页、分块的最终顺序仍按原登记和原文排列。

同一批次只运行一个学习进程。可以在另一个终端执行以下只读命令，不会发送模型请求。

```sh
python3 -m kowiki.agent.authoring --dir .kowiki-study/demo status --summary
python3 -m kowiki.agent.authoring --dir .kowiki-study/demo pages
python3 -m kowiki.agent.authoring --dir .kowiki-study/demo pages --query "适用期限"
python3 -m kowiki.agent.authoring --dir .kowiki-study/demo notes --ref doc3@1
```

`pages` 按登记顺序列出已可查的单份知识页。关键词会匹配页内的主题、正文、短引文和图像观察。用返回的 `path` 在学习目录内打开 Markdown，或把 `ref` 传给 `notes` 核查引文与位置。每页最多 24 条，按 `next` 的数字加 `--start` 继续。通读中已有的记录标记为 `provisional`，重新从头查询可看到先前尚未就绪的资料。

| 在 `status --summary` 的 `activity` 中查看 | 含义 |
| --- | --- |
| `documents.ready / documents.total` | 本轮已核对全部可读分块、可查单份笔记的份数。含图的有 `readyWithImages` 份。出现未读图的 `withGaps` 和读图存疑的 `uncertain` 均为其中的子集，可能重叠。 |
| `documents.empty`、`documents.blocked` | 空文件、只有不可辨认图像的文件均不计入就绪。后者会阻止整批完成，其他材料仍能通读。 |
| `inFlight.total`、`workers`、`peak` | 在 `updatedAt` 时刻学习进程在途的 dsh 请求数、本轮上限、峰值。包括读图 `images`、正文 `reading` 和活动中的整合 `integration`。 |
| `inventory.completed / inventory.total` | 已清点的可能含图文件数。清点完成前，`images.discovered` 仅为已发现的图片任务数，`images.total` 为空。 |
| `images.completed / images.total` | 已处理图片任务数与清点后的总任务数，包括未读。局部放大和格式重试计入 `calls.images`，不增加图片任务数。`images.cached` 和 `blocks.cached` 分别记录纯复用的图片任务数和分块数。 |
| `images.perHour`、`images.etaSeconds` | 取最近至多 201 个需要新调用的图片任务。至少 11 个且首尾跨度满 60 秒才计算速率。清点完成后按剩余图片数估算读图秒数，暂停时不给剩余时间。后续正文、跨文档综合、访谈和能力学习用时另计。 |

`done` 只记录整批阶段。单份内容保存在 `working-knowledge/`，原始引文索引见 `points/`。增量整合期间已可查询跨文档结论。全批通读后再核实资料角色和案例关系、生成索引、校验并写入 `knowledge/`。正式整合使用经验证的原始学习记录，手改临时页面不会改变候选。疑似独立验收答案的材料不会生成单份页，整批停止。

旧版 `phase=images` 的 `completed` 单位是图片任务。升级不会改变已经启动的进程。原进程退出并释放写入锁后，在同一目录、同一图文授权下继续原 `learn` 命令，不重复 `init`。引擎用原件、位置、图像和请求内容校验回执，已通过的请求可复用。续跑时统计随本轮重新核验推进。读图预算用完时，已就绪材料可继续通读，未完成的图片保留到恢复后再核对。勿并行启动第二个写入进程或手动清空学习目录。

显式配对和 Studio 使用同一调度处理获准读图的五份及以上资料。配对模式可用 `notes` 查询原始分块笔记，跳过自动建库。Harness 的显式配对在输入和历史交付齐备、通过对照后同样提供阶段试做。四份及以内保留小批一次完整送读的判断，超出窗口时仍全量分块。单步 `--once` 保留原有阶段边界，首次通读不会额外启动能力训练。

### 从旧版读图阶段切换

先准备新版代码和相同的 dsh 图像配置。确认旧任务已正常退出，保留原学习目录。对已开启图文学习的 `--materials` 批次，在新版仓库根目录检查。将 `OLD` 设为含 `intake.json` 的原目录，`NEW` 设为原目录以外尚不存在的路径。

```sh
python3 -m kowiki.agent.authoring.verify_resume --source "$OLD" --copy-to "$NEW"
```

省略 `--copy-to` 就只检查。工具使用本批快照、图像和 dsh 回执离线核对，不发送模型请求。可加 `--expect-materials` 和 `--min-receipts` 指定已核实的材料总数和回执下限。发现写入标记、原件变化、回执失配或缺少关联 PNG 时会停止。请核对配置和备份，保留原登记和锁文件。

确认 `ok`、`copyCreated` 为真，`receipts.unmatched` 为零。`imageTasks.fullyCached` 是完整命中的图片任务数。原图与放大各有回执，`needsZoomOnly` 表示只需补放大。尚未落盘的调用可能重发。核对副本状态和剩余额度后，在原有图文授权范围内仅对副本运行 `learn`。保留原目录和旧代码即可退回停写时的进度。

```sh
python3 -m kowiki.agent.authoring --dir "$NEW" status --summary
python3 -m kowiki.agent.authoring --dir "$NEW" learn --allow-dsh --allow-images --summary
```

默认沿用原来的 Agent 登记和模式。两种复制方式都保留原件顺序、已登记的相对路径和原批次的读取方式，避免新版目录读取改变图像位置。若用户明确要求给没有 ID 的旧学习新建 Agent，可在复制时加 `--new-ability-agent "名称"`，只适用于首轮读图中断且尚无后续成果、无基础 Wiki 的自动或能力学习。此选项会建立新身份，未指定目标的 `auto` 会变为 `ability`。工具不会关联 Studio 团队或发布。已关联的 Agent 仍绑定原目录和团队。

### 学习中查询知识和试用 Agent

普通 `learn` 默认边学边整合。每累计 **50 份**新就绪的非空资料，或首份未整合材料等了 **10 分钟**，就安排一次检查点。最后一组在收尾时整合。任一条件满足即可，没有新增资料时不会重复调用。`KOWIKI_STUDY_CHECKPOINT_FILES` 和 `KOWIKI_STUDY_CHECKPOINT_SECONDS` 可分别调整这两个正整数。这里的份数控制提交频率，全部材料仍逐份通读。整合时最多占用学习并发中的一个名额，其他名额可继续读图和读正文。并发为 1 时依次推进。

首个检查点前可先看 `pages` 和 `notes`。有版本后，以下命令只读已提交的记录，无需模型授权。示例中的版本、主题 ID 和案例 ID 请以实际返回值为准。

```sh
python3 -m kowiki.agent.authoring --dir .kowiki-study/demo checkpoint --list
python3 -m kowiki.agent.authoring --dir .kowiki-study/demo checkpoint --query "归还"
python3 -m kowiki.agent.authoring --dir .kowiki-study/demo checkpoint --topic "主题ID" --history
python3 -m kowiki.agent.authoring --dir .kowiki-study/demo checkpoint --at CP-0002 --case "案例ID"
```

- `status --summary` 的 `checkpoint` 表示已提交的最近版本。`covered / total` 是已整合份数与登记份数，`added` 是本次新增份数。`trials` 是可试用的 Agent 数，`pendingCases` 包括配对不足、需核实或仍在训练的候选，`training` 是其中等待训练完成的数量。`withGaps`、`uncertain` 以材料为单位。图像任务数另看 `vision` 或 `activity.images`。
- `checkpoint` 返回当前主题和试做列表。`--query` 检索标题、结论、修订理由和引文。按返回的 `topic` 配合 `--history` 追溯历次证据。`--at` 固定到某次提交，查询和试做开始后都不会切换版本。有 `next` 时传 `--start` 继续翻页。`--case` 展示候选的判断方法、依赖与直接引文。
- 同类型同名的主题会带上旧结论和引文供 dsh 复核。新材料点名其他主题或已有直接关系时，也会对照相关结论。后读到的材料没有天然优先权。`new` 表示新增，`confirm` 表示确认，`revise` 表示修订，`conflict` 保留分歧。仅有图像判读、低可信或未核实的证据不能单独推翻旧规则。修订保留先前结论和出处，存疑项带 `caution`。不同措辞之间的关联仍可能漏判，重要决策应回查原件。
- `learning` 提交本次证据和知识结论。案例配对核实后，先用其输入盲试，再对照实际交付、归纳方法。每个候选单独提交 `preview`。自动学习中，无关主题不触发已核实案例的重复归纳。同一案例的输入、历史交付、隔离范围与盲试请求完全一致时可复用经校验的盲试回执。关联结论改变时，受影响的候选会从最新列表撤下，复核后再给新版。分歧未解时可查历史。`--mode knowledge` 不训练能力。
- `integrated` 表示完成整批覆盖检查和 Wiki 建库。全批重新核对范围、项目分组和共同目标。多个项目分别通过配对核验但目标不同，保留各自的试做版本，禁止强行合并。能继续共同能力学习的会按原流程产生 `trial`，可能仍需访谈。未完成的版本不会替换最近一次成功提交。历史版本只用于回查与试做，不能作为独立验收、审核或发布记录。

#### 在新输入上试做

仅在用户要求试用并允许把本次新输入发送给 dsh 后执行。先用 `checkpoint` 查 `trials`。只有一个候选可省略 `--case`。省略 `--at` 即使用命令开始时的最新提交。试做可与学习同时运行，独立消耗 dsh 调用额度。

```sh
python3 -m kowiki.agent.authoring --dir .kowiki-study/demo trial --allow-dsh --at CP-0002 --case "案例ID" --input "新项目.csv" --scope "本次核对范围" --format pptx --out "试做结果-01"
```

`--input` 可选文件或目录，可重复指定。若用户授权试做时按需读取新输入中的图片，加 `--allow-images`。用 `--request` 补充本次要求。输入、输出和学习目录须分开放置，试做不接受改名后再次提交的原学习资料。输出另存检查点、案例、Agent 和作业摘要的对应关系 `checkpoint.json` 以及 `run.json`。有成稿时另含 `delivery.*`、`scene.json`、`evaluation.json` 和 `lineage.json`。检查 `ok` 与评测记录后再说明结果，试做不会更新原候选或写回学习事实。

#### 确认中断后续学

确认本批原进程已经退出，保持资料和图文授权不变，重新运行原来的 `learn` 即可。引擎核验原件、通读回执、图像记录和已提交版本。未提交的整合保留选中的同一组资料，已成功的请求按原提示和摘要复用。新版写入进程非正常退出时，系统会自动释放进程锁。旧版遗留的未知占用标记会阻止写入，需先核实原进程。原目录内的 `checkpoints/` 包含证据、试做定义和中间记录，按原件权限保管。

### 复用旧 Wiki，检查版本变化

> /kowiki-learn 学习「新案例」，基于「前一轮」的 Wiki 快照续写。只允许复用里面 ID 为 stock-count 的旧页，旧页只用作参考。本次允许将新案例图文和这一页提交给 dsh Flash。

```sh
python3 -m kowiki.agent.authoring --dir .kowiki-study/next init --materials ./新案例 \
  --base-wiki ./前一轮 --wiki-ref stock-count --summary
python3 -m kowiki.agent.authoring --dir .kowiki-study/next learn --allow-dsh --allow-images --summary
python3 -m kowiki.agent.authoring --dir .kowiki-study/next impact
python3 -m kowiki.agent.authoring --dir .kowiki-study/next impact --wiki ./待对照的知识库
```

换成实际知识库目录和页面 ID。只复制旧库不会把整库交给模型。`--wiki-ref` 锁定指定 Markdown 版本，不自动发送引用的其他页面或原始附件。即使该页引用了完整历史结论，也不能补齐缺少的交付案例。引用处可回查冻结的 `base-wiki/`。普通 Markdown 按正文判断，带 Ko-wiki 页面标识、类型和领域或关系的旧文只作参考。

`impact` 在指定的学习目录内反查候选。直接引文列在 `direct`，按决策依赖受影响的项列在 `downstream`。对比库只读，按页面 ID 和字节摘要报告变动、缺失或旧记录缺版本的情况。普通原件另保留文件摘要，对比的是对应来源页。检查 `review` 中的判断是否需要用新材料重新验证。页面变化本身无法说明原规则错误。这里不跨目录扫描其他 Agent，不修改原库、候选、版本锁或运行结果。

### 导出与交付

在归纳完成并处理访谈后，可另存一份符合[独立 Agent](portable-agent.md)目录约定的试做包。明确要在访谈完成前试评时，先完成原件对照与修订，然后加 `--preview`。只有 Wiki 的批次无法导出交付能力。

```sh
python3 -m kowiki.agent.authoring --dir .kowiki-study/demo export --id stock --name 盘点助手 --out-dir ./试做包
python3 -m kowiki.agent inspect --agent ./试做包/agent.json
```

`--out-dir` 生成 `agent.json`、`AGENTS.md`、`manifest.json` 和精简运行时，与同一定义的 ZIP 包清单一致。也可用 `--out ./agent.json` 仅保存定义。两种方式均不发布。核对试做版本摘要，使用新项目的输入[出稿、核验与独立对照](skill-handoff.md)。不要将整个学习目录、原始资料或独立答案交给出稿模型。作业记录由执行时产生。

## 核对本体变化

能力学习在访谈和修订阶段检查现有对象、属性、关系与判断逻辑。`status --summary` 显示提案标识，`impact` 把提案和已有决策引用分开列出。`python3 -m kowiki quality evolution list --dir .kowiki-study/demo` 可查看具体操作、前后差异和下游依赖。已有项目可重新分析原件。详见[本体演进与回放](ontology-evolution.md)。

## 在 Studio 接着构建 Agent

### 从登记开始查看进度

在 Harness 中一次说明目标、材料和授权范围即可。下面使用合成资料和已有的[团队开发者账号](empty-agent.md#本地桌面操作)。

> 用「资料」里的历史输入、成品和通用参考构建「盘点助手」。允许 dsh Flash 读取本批合成图文及局部放大，允许把本批原件、证据和访谈交给 ./工作台 的 team-example 团队。登记后就打开 Studio，我想边学边试。请保留待核问题，不要发布。

`kowiki-learn` 按以下顺序操作。先在学习根目录登记 Agent，再将其关联到已获授权的工作区。两步都不调用模型。

```sh
python3 -m kowiki.agent.authoring --dir .kowiki-study/盘点 init --materials ./资料 \
  --agent-name 盘点助手 --summary
python3 -m kowiki studio link-study --dir ./工作台 --from-study .kowiki-study/盘点 --team team-example
```

核对登记回执的 `agent.id` 与关联回执的 `id` 一致。团队共享和交给 dsh 处理分别授权。只在 Harness 使用时可省略工作区关联，后续随时用原目录接入。已授权学习时运行下面两条命令，学习和服务各使用一个终端。已运行的 Studio 只需重新打开根地址或刷新 Agent 中心。

```sh
python3 -m kowiki.agent.authoring --dir .kowiki-study/盘点 learn --allow-dsh --allow-images --summary
KOWIKI_MODEL_PROVIDER=dsh python3 -m kowiki studio serve --dir ./工作台
```

- **登记时**就生成固定 ID，写入 `intake.json`。未指定名称的混合批次使用 `--mode ability` 或明确的 `--goal` 也会登记身份。普通自动学习和 `--mode knowledge` 不预建 Agent。显式配对的 `--folder` 可加 `--agent-name`，含隔离位置的学习目录不可转入团队。
- **开发者登录后**会在原工作区打开这个 Agent。登记发生在原件复制之前，团队草稿首次打开才写入开发者身份。已有项目保持原样，指定项目的链接仍可直接打开。普通成员、其他团队和演示身份无法接收这份记录。
- **学习页打开期间**自动检查新进度。材料就绪、跨资料整合和读图分别计数。浏览器关闭后 Harness 仍可继续学习，重新打开会追到最新提交。中断时对同一原目录沿用首次授权重新执行 `learn`，无需重新登记或导入。
- **阶段试用**从首个已核实配对且完成原件对照的能力检查点开始。只整合知识时不开放试用。团队已获 dsh 权限时，选择相应案例的「试用此版本」，在新标签页提供新输入。运行的是与命令行同一摘要的试做定义。工作稿和作业记录仅本人可见，不生成正式项目。缺配对时按提示补充，冲突或需重核时暂停受影响的候选，旧稿保留原版本。
- **全批候选完成原件对照后**接入同一 Agent 的可编辑草稿。此时才复制必要原件和学习记录，整库、调用日志和独立验收材料留在原目录。可继续访谈、独立验收和签认。接入不会确认访谈、代替验收或发布。工作区有人工修订后，以工作区为准，后续 Harness 同步不会覆盖它。

### 接续已有学习目录

也可在启动服务时一次指定学习根目录与团队。工作区必须位于学习目录外，自动分流时请指定包含 `intake.json` 的根目录，切勿传 `ability/`、`agent.json` 或试做包。

```sh
KOWIKI_MODEL_PROVIDER=dsh python3 -m kowiki studio serve --dir ./工作台 \
  --from-study .kowiki-study/盘点 --team team-example --name 盘点助手
```

有固定 ID 的批次可省略 `--name`。第一次接入会绑定团队、原学习路径和登记摘要，请保留原目录。普通重启直接使用 `studio serve --dir ./工作台`。之前没有登记 Agent 身份的旧批次，需保留 `--name` 并完成原件对照，按同一工作区、团队、名称和学习快照复用已接收的草稿。`studio import --from-project` 用于创建交付项目。

经核验的 Harness 批次可整体接入。Studio 另行上传的材料仍有 500 份上限。同名参考资料保留各自的引用，先在「学习资料」说明版本适用范围再续学。旧版四段访谈如有某个判断只答了一部分，请先在原学习目录答完这一项。尚未答复的判断可以留在草稿中继续。

## 在工作台使用

1. 在开发工作台的「从零学习」草稿中写明交付目标。多选资料，按项目配对历史输入和交付件。把手册、规范和要素清单单独登记，核对范围与版次。独立验收材料留给评测器。
2. 确认材料可以交给 dsh Flash。希望 Agent 读图时，在首次学习勾选「允许 dsh Flash 逐图读取」。只授权文字时不会发送图片。纯图片和纯扫描件必须授权读图，读不到有效内容会提示补充原件。
3. 查看「读取范围」。逐份核对已读位置、字符、图像、例外与分歧线索。点开「通读笔记」查看汇总前的引文和发现。打开「图像核对」查看实际送读的图片、放大区域、观察和疑点。没有可用内容、未授权图片、无法判读的图片和已读但存疑的图片要分开处理。
4. 在对照、决策和访谈里核实会改变判断的证据。补充资料可以用「新增知识」一次选多份。系统逐份保存学习记录和建议，失败时仅重试失败项。专家确认后再应用建议。

工作台和命令行可以选择文件或目录。资料登记不按文件数量、大小、扩展名拒收。读取器按内容和格式识别正文、表格、PDF、Office 文档与常见图片，未知后缀的可读文本按行定位。空文件、无法可靠解析的二进制原件和含宏的文档保留未读原因，不能用来补齐缺失的证据。单次请求、解压和渲染仍有资源保护。批量学习会增加模型请求量，请核对读取范围与团队额度。

`--materials` 授权整个选定范围进入学习。学习会逐块通读并保留引文，已读历史输入可以进入 Wiki。用现有 Agent 办理本期项目时，请改用[出稿命令](portable-agent.md)，只提供本期输入目录。运行使用同一套读取器，按需查阅并保留作业记录。独立评测须使用未进入学习的项目。

## 已标注角色的兼容入口

使用已安装 `kowiki/requirements.txt` 的源码环境和获准的 dsh Flash。独立命令登记一个历史项目，工作台可登记多个。初始化时学习目录应为空或尚未创建，且放在资料目录之外。

```sh
export KOWIKI_MODEL_PROVIDER=dsh
export KOWIKI_STUDY_WORKERS=4
python3 -m kowiki.agent.authoring --dir .kowiki-study/demo init \
  --goal '复核每项观测、适用条件、例外与待核事项' --folder ./资料 --summary
python3 -m kowiki.agent.authoring --dir .kowiki-study/demo learn --allow-dsh --allow-images --summary
python3 -m kowiki.agent.authoring --dir .kowiki-study/demo status --summary
```

- `--folder` 按上述用途递归收集文件，遇到链接、隐藏项、临时稿或未归类内容时停止并报出位置。系统元数据 `.DS_Store`、`Thumbs.db` 和 `desktop.ini` 除外。自定义结构可把 `--folder ./资料` 换为 `--input observations.csv --history report.pptx --reference ./手册 --reference drawing.png`，每个参数接受文件或目录。
- `--summary` 返回登记数量、实际有内容的文件数、字符和分块数、并发上限、读图统计与待访谈项。它只缩短终端回显，不缩减学习范围。去掉该参数可看单份资料和图像的详细记录。
- 多份同类资料重复传相应参数。`--elements` 登记专家要素表。`--hold out1@1/slide:2` 隔离第一份历史交付的第二页及其内嵌图片。隔离 Excel 单元格时，所在表上的嵌图也不送读。隔离位置只支持历史交付和参考资料。
- 分块学习后可运行 `python3 -m kowiki.agent.authoring --dir .kowiki-study/demo notes --ref ref1@1` 查看指定资料的原始笔记。`ref1@1` 指第一份参考资料。例外、分歧和待核项优先展示，若返回 `next` 则传 `--start` 加对应数字继续。小批一次完整读取时没有单独的分块笔记。
- `--once` 每次推进一个阶段。`status` 可看进度和待访谈问题。按[独立学习与访谈](portable-agent.md#从源码独立学习与访谈)登记真实答复后继续。旧入口 `python3 -m kowiki.adaptive` 也接受 `learn --allow-dsh --allow-images`。
- 入口只向 dsh 发起学习推理，读图还需要随代码提供的图片附件组件。Studio 需为当前团队设置 `KOWIKI_BUILDER_MODEL_TEAMS`。无法调用时会提示失败，不切换到本机模型。文件解析、图像裁剪、证据校验及保存由宿主完成。
- `KOWIKI_STUDY_WORKERS` 接受 1 到 8，默认 4。设为 1 可串行运行。上限在同一个宿主进程内共享，多个服务进程或独立命令需分别规划额度。
- `KOWIKI_STUDY_VISION_CALLS` 可限制一次读图任务中新发出的请求数，默认 0 表示不另限次数。局部放大和格式重试都计数。批量「新增知识」每份资料是一次独立任务。达到限制时保留合格回执，再次授权可继续。

## 哪些内容会进入模型

| 资料 | 处理方式 | 需要复核的情况 |
| --- | --- | --- |
| TXT、Markdown、CSV、XLSX | 按行、表头、非空单元格读取，保留地址。XLSX 还可送读可定位的内嵌图片 | 公式依赖文件中的缓存值。空白与未计算值不能当零 |
| DOCX、PPTX | 逐段、逐页读取原生内容和可定位的嵌图。简单原生 PPT 连接线可生成带图元编号的布局示意 | 示意图与原页有差别，不能只靠距离认定连接。复杂旋转、图表和 SmartArt 可补充导出的 PDF 或截图 |
| PDF | 用随依赖安装的 PDFium 解析文字。授权后检查有图片、矢量绘图或正文很少的页面 | 每份最多 600 页、正文共 10 MiB。`KOWIKI_BUILDER_PDF=0` 可关闭。复杂图层请对照原件 |
| PNG、JPEG | 学习时可作为独立材料。发送整理过的图片，Agent 可指定局部，再同时看全图与局部 | 单图最多 2400 万像素。细小标注、方向和无图例关系需要人工确认 |

不跟随外链，不运行宏。发送给 dsh 的图片最长边为 1600 像素，一次放大复核可把同一图的多个目标合在一个区域。视觉观察保留独立的 `visual:` 位置和回执，只能作为待复核的推断。独立试做仅能查输入侧的文字、表格和输入图像观察，不带入历史答案或手册的通读笔记。学习授权不扩大正式出稿和独立评测的材料范围。

## 完整读取、汇总和恢复

- 小批资料能放进一次请求时完整发送。大批资料按文件和连续位置分块，超长单行记录字符偏移。每个获准、可解析、非空的文字位置都进入模型。重复页按相似度分组，较大组继续拆成多批逐页对照。
- 各块引用需在本块找到，汇总按用途分开，须覆盖每一份子笔记。例外、冲突和疑点在需要压缩时另行汇总。可按原址或关键词回查原件。`coverage` 记录送读范围，`vision` 记录图像、疑点和未读原因。通读能核对送入模型的范围，不能保证模型理解或记住每个细节。
- 文件、读图、分块和重复页组等独立任务可以并发。依赖先前结论的阶段依次推进。首次识别、独立试做、对照、提炼、逐组比较、修订和准备访谈完成后，有待解分歧时会暂停，答复后才形成新版本。
- 失败后在原学习目录重试同一命令。已通过校验的相同请求可复用，失败的分块不会令整个阶段显示完成。首次成功学习后，读图范围与材料版本固定。改变材料或由纯文字切换到读图时，在新目录或新一轮学习中登记。
- 原件、分块请求与回执、图像和局部保存在受控学习目录。`calls/`、`turns/`、`points/`、`vision/`、`working-knowledge/`、`working-notes/`、`checkpoints/` 与 `reference-reads/` 都可能含敏感信息，须按原件权限保管。已确认的版本、发布审批和独立验收沿用原有流程。
