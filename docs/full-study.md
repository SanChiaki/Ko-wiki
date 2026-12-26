# 用 dsh 学习几百份混合资料

## 在 DeepSeek Harness 里使用

在有终端权限的会话中打开含 `.agents/skills/kowiki-learn/SKILL.md` 和 `kowiki/` 的源码仓根目录。dsh 按最近的 Git 仓库查找技能，打开外层工作区时不会递归加载子仓库的技能。使用已登录的 dsh 及安装了仓库依赖的 Python。无需启动 Studio。

> /kowiki-learn 学习「资料」文件夹。我同意把这批合成资料的全部文字和图片（含局部放大）发给 dsh Flash。

单个文件、手册目录、书籍、扫描件和混合资料都可以直接登记。先将独立验收件移出目录。文件名、扩展名、目录结构和用户的目标都不能单独证明一份文档是历史成品。以下流程适用于 dsh 中的统一 Skill，工作台和旧项目的显式配对入口仍可用。

| 实际内容和约束 | 自动判断与结果 |
| --- | --- |
| 只有教材、规范、案例说明或无配对的成品 | `knowledge`，写来源页、主题页和总览，保留出处和疑点 |
| 可交叉核对的同一项目原始输入、实际成品，可另有手册 | `ability`，先整理知识再继续试做、原件对照和归纳，缺少明示目标时从成品中推断 |
| 同类交付分散在多个项目，每个项目的输入和成品都有明确的对应标识 | 按原文标识分开核对，每组都通过且目标一致才学共同能力。查询按项目隔离 |
| 输入和成品只在不同项目间凑得齐、对象不符或一个文件混入两种角色 | 保留知识，说明配对缺口。请按实际项目分开，不跨项目拼接 |
| 明确要求只建库 | `--mode knowledge`，即使材料齐全也不试做 |
| 明确要求学会交付、材料却不足 | 指定 `--goal` 或 `--mode ability`，只创建有依据的知识，状态 `needs_examples` 提示缺口 |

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
- 原件、分块请求与回执、图像和局部保存在受控学习目录。`calls/`、`turns/`、`points/`、`vision/` 与 `reference-reads/` 都可能含敏感信息，须按原件权限保管。已确认的版本、发布审批和独立验收沿用原有流程。
