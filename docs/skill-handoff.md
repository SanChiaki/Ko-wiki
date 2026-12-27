# 在当前 Harness 中学习、出稿和评测

在 Ko-wiki 源码仓根目录使用当前 Agent 会话。学习和出稿均可由当前宿主[逐轮作答](full-study.md#当前会话如何逐轮作答)。下方 `python3` 使用已安装仓库依赖的 Python，已有项目环境时优先使用 `.venv/bin/python`。用 `/kowiki-learn` 学习后，先看 `status --summary` 中的 `route.mode`。只有知识库时，可直接查看 `knowledge/wiki/overview.md` 或用 `kowiki wiki --root` 查询。要试做新任务，需要对应的能力候选或已发布的 Agent。

若要在网页上继续构建、访谈或验证，请[从原学习目录打开 Studio 草稿](full-study.md#在-studio-接着构建-agent)。以下导出步骤适用于把 Agent 交给独立宿主试做。

## 1　从能力学习导出试做目录

> /kowiki-learn 从 .kowiki-study/盘点 导出盘点助手试做目录到 ./试做包，标识 stock。请返回定义摘要，不要发布。

```sh
python3 -m kowiki.agent.authoring --dir .kowiki-study/盘点 status --summary
python3 -m kowiki.agent.authoring --dir .kowiki-study/盘点 export --id stock --name 盘点助手 --out-dir ./试做包
```

完成访谈后可导出。明确要在访谈前试评的候选，需先完成对照修订，再加 `--preview`。记录本次导出返回的 `digest`。拿到他人提供的目录时，另行取得可信版本摘要。不把自带清单当作审批凭证。只试用获准的定义和输入。

## 2　用新输入出稿

在单独的交付会话中给出 Agent 路径、可信摘要、业务范围、新输入和交付要求。不要把验收答案、历史交付件或整份学习目录交给出稿模型。

> /kowiki-apply 用 ./试做包 和我确认的试做摘要 <摘要>，按 ./本期.csv 核对本期盘点，输出一页可编辑 PPT，列出待核事项。允许当前会话使用本次定义和本期输入。结果另存 ./本期结果。

用实际摘要替换下方占位符。以下命令使用试做定义，已发布版本去掉所有 `--trial`。

```sh
PIN='<试做时记录的完整摘要>'
python3 -m kowiki.agent inspect --agent ./试做包/agent.json
python3 -m kowiki.agent run --agent ./试做包/agent.json --pin "$PIN" --trial --host \
  --scope 本期 --input ./本期.csv --request "核对盘点，列出待核事项" --format pptx --out ./本期结果
python3 -m kowiki.agent verify --agent ./试做包/agent.json --pin "$PIN" --trial --dir ./本期结果
```

也可以直接指定目录，例如 `--input ./本期输入`，或多次传入文件与目录。把学习目录、历史成品、参考答案和输出放在输入目录外。Agent 由清单开始，按需打开、查找和回查原文。需要读图时另行授权 `--allow-images`。在 `run.json` 的 `inputCoverage` 核对实际查阅范围、无法读取的文件和未查阅数量。

核对 `delivery.pptx`、`run.json`、`scene.json`、`lineage.json`、`evaluation.json`。若有 `instance-values.json`，按原输入同等保护，续问时保留。运行到上限、缺少文件或含未解决的判断时，说明缺口。技术复核不代表业务验收。

## 3　独立评测

`/kowiki-learn` 的历史输入是学习资料。`/kowiki-apply` 的本期输入只供本次作业和追溯，普通运行不会改写知识、定义或发布版本。Studio 中「试做输入」和「独立输入」也不计入已学习资料。已学过的同项目可用于回放。若要检验泛化能力，选未参与学习、访谈与调参的完整项目，先锁定定义摘要和输入清单。已经用于修改定义的验收项目应转作回归案例。

在另一个验收会话中提供冻结的结果目录、同一版本和单独保管的验收依据。评测命令需要完整源码仓。

> /kowiki-evaluate 使用 ./试做包 和同一试做摘要 <摘要>，对照 ./验收/参考稿.pptx 评测 ./本期结果，列出漏项、数值差异和证据缺口。报告另存 ./对照报告.json，不重新出稿。

```sh
python3 -m kowiki quality run --agent ./试做包/agent.json --pin "$PIN" --trial \
  --dir ./本期结果 --gold ./验收/参考稿.pptx --out ./对照报告.json
```

先确认是否要求复刻。默认按自主出稿检查，`--gold` 只补充原稿对照。若任务要求指定模板还原，加 `--delivery-mode template`，原稿缺页会阻断。可另存一份 `--alignment index` 诊断报告并保留原报告，手动更换对齐方式不能放行。

用 `--rubric ./验收/要素表.xlsx` 核对每个对象、数值和单位，可与原稿一起提供。不得拿本次成品作参考稿。检查 `technical`、`incomplete`、`delivery.state` 和五项结论，特别核对有引用但上游待核的证据。单独检查视觉质量可用 `python3 -m kowiki quality visual --pptx ./成品.pptx --actual-images ./页图 --out ./视觉.json`。没有实际页图时只报告原生检查，缺少独立验收材料时不能宣称业务通过。单项决策、行为用例及视觉模型授权见[独立评测](portable-agent.md#不启动-studio-也能评测)。

## 其他已有项目

- 有外部作业目录和 `observations.jsonl` 时，可执行 `python3 -m kowiki quality trace-directory --dir ./作业 --pptx 成品/交付.pptx` [核对原表和位置](directory-trace.md)。只按实际记录查找。不要从同值猜测依据，或将目录追溯算成独立评测。
- 有 `case.yaml` 和旧式候选或锁定版本时，出稿用 `python3 -m kowiki apply`，评测用 `python3 -m kowiki evaluate`。参数和独立预期值格式见[原项目工作流](workflow.md)。
