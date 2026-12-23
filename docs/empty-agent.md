# 从目标和历史交付开始构建

适用于获准使用本机 dsh Flash 的团队。新建任务没有业务对象、属性、关系、判断、函数、动作或模板。宿主只提供文件读取、可复算的表格查询、历史对照、模型调用、版本保存、通用图表和审核机制。启用专业应用的团队仍可显式选择已有组件。

## 本地桌面操作

在源码目录安装本仓依赖，先确保 dsh 可运行 `deepseek-flash`。模型服务会收到经选择的业务数据和访谈答复。只使用获准传输的材料。工作区的提示、回答、来源、SQL 结果和回执均有业务内容，应放在仓外并限制访问。

```sh
umask 077
export KOWIKI_MODEL_PROVIDER=dsh
export KOWIKI_BUILDER_MODEL_TEAMS=team-example
BASE="$HOME/ko-local-build"
mkdir -p "$BASE"
python -m kowiki studio grant --dir "$BASE/work" --project team-example --role expert --user editor --out "$BASE/editor.key"
python -m kowiki studio serve --dir "$BASE/work" --port 8870
```

用个人凭证打开 [构建向导](http://127.0.0.1:8870/builder.html)。其他专家领取同一团队下的独立凭证。授权读写、独立验收和发布应使用不同的身份。

1. **定义任务**。选择「从零学习 · dsh Flash」，写清交付目的和边界。独立验收项目另存，不进入学习目录。
2. **学习与试做**。为同一历史项目配对输入表和交付件。可补充带适用范围的通用文档。系统先提出交付要求，再用输入试写，对照成品找差异、重复案例和反例。候选带历史引用，DORA 只询问影响结果的未决判断。可在图谱核对依据和修改候选。用历史输入试做时，可以查看模型选了哪些字段、漏选哪些实例。若尚未人工修改，可选「复盘并补访」，保留首稿并重做。已进入人工协作的候选使用图谱访谈和问题回流。
3. **验证能力**。检查试做稿和来源。错项登记预期，改动须由他人复核。独立验收人使用未参与学习和试做的输入、参考稿、要素表和本体验收用例。历史回放、隔离同一文件的某页和合成题分别提供诊断，均不能替代独立项目。
4. **发布版本**。核对证据、适用范围、变更与独立验收结果，按角色送审和锁版。模拟访谈只能形成试做稿。通过的新版本对新建项目生效，历史版本不自动改写。

[交付依据、工具、变更和验收操作](project-runtime.md)介绍从历史项目配对到使用工作台复核的路径，以及如何在企业仓接入只读能力。

## 可复现的单项目实验

```sh
export KOWIKI_MODEL_PROVIDER=dsh
learn_delivery() { python -m kowiki.studio.growth --dir "$HOME/ko-experiment/session" "$@"; }
learn_delivery init --goal '给评审人一份带变更依据的交付稿' --input input.xlsx --history accepted.pptx
learn_delivery learn --allow-dsh
learn_delivery status
```

多份输入重复传 `--input`。参考资料用 `--reference`。如需对照，在单独的新目录初始化时传 `--hold out1@1/slide:2`。该项屏蔽指定原件的文字位置，其余页面仍可能描述同类案例。批量调用应分别使用不同工作目录。访谈暂停时逐条写入答复，再执行 `learn`，已完成步骤的回执会复用。

```sh
learn_delivery reply --decision "$DECISION" --field D --file answer-D.txt --by "$EXPERT" --simulated
# 按实际问题继续答复 O、R、A，模拟答复都加 --simulated
learn_delivery learn --allow-dsh
learn_delivery replay --allow-dsh --out "$HOME/ko-experiment/first"
learn_delivery reflect --allow-dsh
# 新问题使用 reply --follow-up，答完再执行 reflect
learn_delivery reflect --allow-dsh
learn_delivery replay --candidate reviewed --allow-dsh --out "$HOME/ko-experiment/second"
learn_delivery case --candidate reviewed --entity "$ENTITY" --allow-dsh --out "$HOME/ko-experiment/case"
```

`replay` 在只登记本次输入的独立目录出稿，输出可编辑 PPT、血缘、工程数据和选例记录。`case` 按指定实例独立试算，使用与整稿相同的依赖、原始单元格和算术复核。只允许引用本次已执行的判断。`judgments.json` 保存这些判断，`lineage.json` 可从展示项追到判断及原始证据。单例试算不覆盖整稿的判断记录，验收时应与自主选例分开。对照选项 `--direct` 跳过逐项试算，不提供这层判断血缘。算术校验不能判断业务前提是否成立。判断和动作的描述供模型使用，不能直接执行文件中的代码。

## 当前范围

- 学习输入支持 CSV、XLSX，命令行历史输出和参考资料可用 PPTX、TXT、Markdown。初次范围以单一输入结构、同一业务的材料为宜。原生演示文稿以文字为主，不保证识别线条几何、图中隐含连接或扫描图。输出使用通用演示布局，未学习的工程工具和品牌模板不会凭空生成。
- 输入表在本地进入只读内存查询。模型接收表头、分布、查询结果及选中实例的有限行。每张表的明细、样本池和上下文均有限，稀有组合可能遗漏。查看入池、已选和未选，勿把样本数当站点总数。
- 条件试算、引文命中、可追溯路径和版式相似度分别提供不同证据。事实上的批准、适用范围和跨项目迁移仍由独立验收决定。CLI 不替代团队审核。
