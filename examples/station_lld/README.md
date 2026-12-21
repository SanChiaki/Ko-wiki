# 站点 LLD 工具与出稿示例

该目录是与 `ko-runtime` 分开的可选实验包，仅含可读源码和针对合成数据的示范定义。不得将其用作正式批量学习语料、企业工程规范或投产版本。没有企业模型、真实接口和审批授权，不使用网络服务。`check_batch.py` 会在 127.0.0.1 临时启动一个返回固定内容的兼容接口。整个实验请在独立目录运行。

仓库内可直接在根目录运行这些命令。输出目录请放在源码目录以外。

```sh
python3 -I -B examples/check_batch.py
python3 -I -B examples/station_lld/check_host.py
python3 -I -B examples/station_lld/pilot.py --example --out "$HOME/ko-example-run"
```

在内网先解压运行包和示例包，安装离线环境。以下命令从两个目录的共同父目录执行。

```sh
R="$PWD/ko-runtime"
X="$PWD/ko-example"
V="$HOME/ko-venv"
LAB="$HOME/ko-example-run"
PY="$V/bin/python"
"$PY" -I -B "$X/check_batch.py" --runtime "$R"
"$PY" -I -B "$X/check_host.py" --runtime "$R"
"$PY" -I -B "$X/pilot.py" --runtime "$R" --out "$LAB" --example
(cd "$R/source" && "$PY" -B -m kowiki studio serve --dir "$LAB/studio" --port 8787)
```

打开 [本机示例](http://127.0.0.1:8787/) 后选择 `$LAB/keys/reviewer.key`。如要试验专家权限，请另开独立浏览器会话并选择 `expert.key`。只在本机使用。`project/` 和 `inputs/` 可按需交给同一测试的成员，勿分发 `keys/` 和工作区。重复执行需更换 `LAB`，以免覆盖上一轮。

## 阅读次序

1. `contracts/engineering.yaml` 定义对象、链接、函数与采用动作，`contracts/usage.md` 解释适用口径。仅在隔离的示例注册表中使用。
2. `lab/adapter.py` 演示宿主绑定、输入范围、版本、调用、校验和回执。`lab/worker.py` 是固定的本地可执行文件，用标准输入输出交换 JSON。换为内部 SDK、HTTP 或 CAD 服务时，更换受信调用代码并保留校验。运行子进程不提供第三方不可信代码沙箱。
3. `check_host.py` 在临时目录验证 `Host.calculate`、`Host.validate` 和 `Host.dispatch`，示范确认、版本失效、权限拒绝和重复写入保护。测试身份只是哑元，生产审批必须连接真实的身份与审批系统。
4. `pilot.py` 只接受 `--example`。它不读用户文件。`lab/studies.py` 用固定合成输入校验三本工作簿四张表，按站点运行自带模板与工具。`lab/portfolio.py` 把预览图变为可编辑的 PowerPoint 形状和连线，生成同页规则，并在副本里删除第二根端口连线作反例。演练不会自动执行采用动作。`simulation-only/` 只存本次合成工具契约的本地试验版本。
5. `check_batch.py` 在临时目录演示一个不同业务的批量入口、验证错误、跨项目归纳、版本发布、新项目锁定、模拟确认和交付。只用两个合成存量项目，回环响应由程序预先给定。通过只说明协议与隔离检查可运行。

## 预期输出

- `project/delivery.pptx` 为 5 页项目演练稿。4 个站点按本例输入相同与否组成 2 组及 1 个待核组。只画 S1 扇区，示例画布支持一根杆、一面天线、至多两台设备、两组端口。缺少一段路径时仍可显示有依据的图。
- `project/lineage.html` 查看原文位置，`project/verified-paths.json` 核对三条示例链，完整工具请求摘要与图元放在 `receipts/`。完整回执文件名为换行符前规范 JSON 的 SHA-256。正式分发应把回执、合同和输入摘要按权限另行归档。
- `project/synthetic-rubric.xlsx`、`project/synthetic-check.html`、`project/missing-connection.html` 展示同页业务核对与反例。缺少独立原稿，完整交付预期为 `incomplete`。删线后为 `blocked`。未进行真实站点验收。
- `standard.zip` 为 T01 的内置单站模板，`simulation.json` 是该项目的访谈演练。Studio 切到标准模板演练看访谈，切到项目级合成预览看多站稿。访谈为 `rehearsed`，没有专家签字。标准模板里的本体回归只测程序已知条件。
- 项目稿经业务宿主生成后导入通用工作台作快照。可看血缘、审稿及编辑形状，页面编辑不会反向改变外部工具。要换工程数据需由宿主重新计算并建立新修订。请勿对自定义版式执行通用模板重置。

## 怎么让模型按需调用

`kowiki/runtime.py` 的 `Host.tools(...)` 返回通用只读接口，实现在 `kowiki/tools.py`。服务端从已选版本中列出已登记且当前用户对指定对象有权读取的计算函数。模型只接收 `describe` 返回的能力卡片。可以先问专家、只请求某个函数，或暂时不用工具。无需把所有工具排成固定流程。

例如让模型从列表里选一个请求，只返回以下对象。

```json
{"capability":"engineering.path-length@1.0.0","target":"item-01"}
```

`target` 是当前会话签发的对象引用。调用 `request(actor, model_request)` 时，身份、模块目录、授权、当前输入、活动版本和审计回调由宿主提供。工具执行前后都检查版本和权限。只有通过复核并留回执的结果才可以作为预览返回。下面这些都不能由模型随请求提供。

- 凭据、服务地址、任意命令或实际输入值。
- 其他站点、项目或版本的底层对象指针。
- 审批身份、批准状态和业务写入动作。

`check_host.py` 以构造的模型请求测试上述接口。它验证单独计算距离、越权拦截和执行中途换版。`pilot.py` 为覆盖三种输出会显式演练全部能力。两者都没有请求真实 LLM。真实集成还需在企业 Agent 的工具回调中挂接 `describe / request`，限制会话时长、请求预算和可返回字段，并将审计写入受控存储。工程工具本身和最终采用动作分别授权。
