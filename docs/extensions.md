# 四个扩展接口 · Studio SDK v1

底座提供注册、身份与项目隔离、版本检查、证据和评测引擎。业务团队在单独的代码仓中实现 Agent，通过 `kowiki.sdk` 注册。只有启动网页服务时才需要导入 `kowiki.studio.sdk.run`。一个进程可装入多个应用。每台 Studio 服务使用启动时的注册表，各项目只选择其中一个应用版本。

| 业务团队要做的事 | 接口 | 底座负责什么 |
| --- | --- | --- |
| 定义 Agent、业务问题与本体、字段、推导和解释 | `Application` | 建项目，锁定应用版本，按范围绑定资料，呈现定义、本体和运行结果 |
| 提供计算与绘图 | `Tool` | 匹配当前模块的计算规则，限制项目和身份，校验版本并留回执 |
| 改造工作台 | `UI` | 装入受信任的界面模块和样式，切换应用时注销按钮与样式 |
| 定义输出和验收要求 | `Delivery`、`Export`、`Check` | 生成可编辑稿和血缘，提供额外下载入口，对两条评测结论分别施加约束 |

`sdk.ROLE_IDS` 只读列出本版可用的角色标识。`developer` 可构建、审核、发布和使用，`user` 可使用获授权的项目。扩展依然要核对 `actor.allows(pid)` 和业务范围。升级时请为已有账号明确设置密码和角色，不得把旧权限静默升级为开发者。

## 最小可运行的企业入口

复制下面程序到企业仓的 `run.py`。示例取一个批次的份数，估算一式两份的印量。目标是把四处扩展都跑一次。程序从明确指定的底座源码目录加载 SDK。正式启动另需在执行前核验受信的提交、发行包摘要和文件清单。

```python
import sys
from pathlib import Path

source = Path(sys.argv[1]).resolve(strict=True)
sys.path.insert(0, str(source))
from kowiki import sdk


def init(store, pid, name, demo=False):
    s = sdk.empty(pid, name, "orders", demo)
    s["selection"] = {"template": "orders@1.0.0"}
    s["modules"]["order"] = {
        "module": "order", "version": "1.0.0",
        "objects": {"Lot": {"properties": {
            "count": {"type": "integer"}, "total": {"type": "integer"}
        }}},
        "functions": [{"id": "copies", "kind": "calculation",
                       "reads": ["Lot.count"], "returns": "Lot.total"}]
    }
    s["fields"]["count"] = {
        "label": "份数", "value": None, "type": "integer",
        "unit": "份", "min": 0, "object": "order.Lot"
    }
    return s


def copies(values):
    sdk.require(type(values["count"]) is int, "请先核实份数")
    return values["count"] * 2


def derive(facts):
    count = facts["count"]
    value = count["value"]
    facts["total"] = {
        "label": "印量", "value": copies({"count": value}) if value is not None else None,
        "object": "order.Lot", "parents": ["count"], "unit": "张",
        "scope": count["scope"], "kind": "calculation", "logic": "每份打印两张",
        "verified": count["verified"], "pending": value is None, "evidence": []
    }


def build(s):
    page = sdk.page("order", "印量核对")
    sdk.add(page, "total", "印量", "{{total}} 张", 64, 96, 560, 80)
    return [page]


def review(context):
    facts = context["facts"]
    if not context["trusted"] or facts["total"]["pending"]:
        return [sdk.Check("核对印量", None, "需要已绑定的工作稿和输入。")]
    ok = facts["total"]["value"] == 2 * facts["count"]["value"]
    return [sdk.Check("核对印量", ok, "按每份两张核对。")]


app = sdk.Application(
    "orders", "印量核对", "1.0.0", init, derive,
    sdk.Delivery(build, evaluate=review, exports=(
        sdk.Export("print", "印量文本", "当前输入的计算结果", "copies.txt",
                   lambda work: sdk.display(work["facts"]["total"]["value"]).encode()),
    )),
    tools=(sdk.Tool("order.copies@1.0.0", "复算印量",
                    lambda f: {"count": f["count"]["value"]}, copies),),
    ui=sdk.UI(assistant="印量助手", panel="核对", diagrams=(),
              module=b"""export function mount(api) {
                return {panel: () => '<article class="card">Total ' +
                  api.esc(api.display(api.state().facts.total.value)) + '</article>'};
              }"""),
)
from kowiki.studio.sdk import run

raise SystemExit(run(sdk.Registry(app, examples=False), sys.argv[2:]))
```

```sh
# 用已装好底座依赖的解释器。CORE 指向含 kowiki 的目录。
W="$(mktemp -d)"
"$PY" -I -B run.py "$CORE" studio create --dir "$W" --id batch --name 批次 --type orders
"$PY" -I -B run.py "$CORE" studio account --dir "$W" --project batch --user editor --role developer
"$PY" -I -B run.py "$CORE" studio serve --dir "$W"
```

按提示设置密码，用 `editor` 登录工作台。在参数表里输入 7 份并保存，点「复算印量」，在「工作台 → 核对」查看结果，在「导出」取文本。在生产项目中还应为印量单位、来源、反例及交付物单独建立验收用例。

## 接口约定

### 1　应用与版本

- 构造 `Registry(*apps, examples=False)` 只装入指定应用和通用工作台。默认额外装入盘点示例。项目文件、模型回复和 HTTP 请求只能提交已登记标识。应用代码和界面资源与宿主具有同等信任级别，需经过代码评审。这里没有第三方插件沙箱。
- SDK v1 的初始化签名为 `init(store, pid, name, demo=False)`。用 `sdk.empty` 起步，`modules` 放模块，`methods` 放选定方法，`questions` 放交付问题和验收条件，`fields` 放输入，`selection` 记录业务选版。旧入口若向 `sdk.Application` 或 `sdk.create_project` 传过 `demo` 参数，升级时请移除该参数，保留初始化函数的签名。新项目从空业务事实起步，显式导入输入和验收材料。真实学习请先走候选及发布流程。
- `derive(facts)` 在本次推导的副本里追加带依赖和依据的结果。缺失量用 `None` 与待核标记表示。保存或出稿前通过 `validate(store, s)` 检查业务范围，`profile(s, template)` 提供跨表取数配置，`scope` 指定范围字段。可选 `reply(s, text, page)` 提供本地推演，返回答复和待确认提案，或交由底座继续处理。
- 软件提交、SDK 主版本、应用版本以及本体和规则定义选版分别固定。变更会影响用户结果的规则、工具或模板时提升相应版本并回放。更换应用版本需先在备份上迁移和验证，或让旧工作区继续使用原入口。`legacy=("orders@1.0.0",)` 仅接受该模板明确声明的早期无应用锁快照。首次修改在新修订写入锁，不重写旧修订。
- 编程接口通过 `with apps.activate():` 限定有效范围，使用 `sdk.create_project`、`sdk.project_state`、`sdk.update_project`、`sdk.resolve` 等调用。命令行和服务用 `sdk.run`。切勿依赖某个请求设置的全局变量。

### 2　工具与动作

- `Tool(binding, label, load, calculate, allowed=None)` 对应完整的 `模块.规则@模块版本`。只有当前本体中带返回属性的 `calculation` 可预览。用户和开发者都需要项目权限，并通过可选的 `allowed(actor, project_id)`。底层使用 `Host.tools`，规则输入、输出仍按本体检查。
- 工作台只提交 `rev`、`capability` 和当前项目的 `target`。`load(facts)` 从本次已保存的项目读取可信参数，`calculate(operands)` 返回值或图元。模型只能建议，用户选择后才运行。并发换版或权限变化时丢弃结果，回执登记输入、结果摘要和版本。回执仅执行人和获该项目授权的开发者可查看。身份判断使用 `actor.role` 的 `user` 或 `developer`。
- 连接外部系统时，适配器还须负责真实对象授权、单位、远端版本与超时。若远端数据会独立换版，在适配器内复核远端快照。预览不得产生业务写入。采用或写入由审批后的 `Host.dispatch` 单独负责，保留幂等与审计记录。

#### 接入绘图工具或 Skill

普通示意图可以直接用 `sdk.add` 和 `sdk.wire`。有专业画法或校验要求的图，优先由企业应用调用已登记的绘图工具，或由受信的 Skill 适配器交付同样的结构化结果。应用负责把项目范围、资料版本、调用回执和校验结果写入项目记录。把图放到交付物时，统一调用 `sdk.add_diagram`。该接口不运行脚本、不读取工具地址，也不替模型选择工具。

例如一张发货路线图，同一个库房对象可以作为多条线的起点。企业宿主已在 `route_preview` 记录中保存本次核实的结果和来源。示例省略了调用外部服务的部分。

```python
graph = {
    "nodes": [
        {"id": "hub", "label": "库房", "x": 0, "y": 50, "w": 100, "h": 50},
        {"id": "a", "label": "甲站", "x": 220, "y": 0, "w": 100, "h": 50},
        {"id": "b", "label": "乙站", "x": 220, "y": 100, "w": 100, "h": 50},
    ],
    "edges": [["hub", "a"], ["hub", "b"]],
}
nodes, wires = sdk.add_diagram(
    page, "route", graph, frame=(80, 210, 320, 150),
    deps=["route_preview"], fact_map=sdk.facts(s),
)
nodes["hub"]["bold"] = True
wires[0]["label"] = "甲站运输路线"
```

- `frame` 为页面上的左、上、宽、高，使用 1280 × 720 画布单位。节点坐标相对图框左上角，`kind` 可选，供宿主选样式。标签只接受文本。每条线按起止 ID 绑定，名称相同的节点仍有独立身份。
- 先由宿主核对授权、输入摘要、设备或物料清单、应有的连线和布局。缺证据或工具失败时标记待核，不能把示意图当成核实过的工程图。底座检查图框、节点标识、端点、名称和绑定的依据，整张图通过后一起写入。缺线是否违反业务要求需由宿主或验收用例判断。
- 返回原生节点和连线，可在交付定义中设置外观。通过 `deps` 追溯到项目事实和工具回执。需要细到单个节点时，宿主可为相应图元设置更具体的 `deps`。导出后应核对真实文件中的起止点与工具结果。

### 3　工作台

- `UI` 可配置助手名、提示、指标、画布类型、初始页、默认血缘、扩展页签与讲解。静态 JS/CSS 以审过的字节在启动时登记，每个文件最多 1 MiB。依据应用与内容摘要生成可寻址的路径。这些文件如同网页静态代码，请勿嵌入凭证或项目数据。
- ES 模块导出 `mount(api)`，返回 `panel()`、`tour()`、`actions`、`keydown(event, view)` 和 `dispose()` 中需要的成员。声明面板或讲解时对应渲染规则必需。用 `api.state()` 读取当前身份可见的工作数据，`api.esc` 转义动态文本，`api.btn` 绑定受控动作，`api.navigate` 导航。新增事件名不得覆盖已有命令。切换项目时释放自行创建的事件监听器。
- 没有扩展面板的应用，仍可从「参数表」使用已授权的工具。通用页面编辑、对话、血缘、知识、图谱、DORA、确认记录与评测继续由底座维护。

### 4　输出和验收

可选的 `Delivery.presentation` 让专家配置多种受众版本，试做和项目运行复用同一套原生交付组件。目录结构、参考样本隔离、版式与血缘约定见[交付定义与模板学习](delivery.md)。

- `Delivery.build(s)` 返回原生可编辑页面。用 `sdk.page / add / wire` 定义图元、绑定占位符和 `deps`。`Export` 回调收到经过选择的工作稿数据，返回字节。`area="inputs"` 放到资料入口。`area="export"` 放到导出入口。使用 `ext.<key>` 命名，单件上限 64 MiB。
- `Delivery.evaluate(context)` 返回 `Check` 列表。每条指定 `delivery` 或 `ontology`，提供结论与理由。失败项阻断对应轨道，待核项令通过状态降为未完成。不能篡改基础分或覆盖已有阻断。没有确认关联的外部稿不可引用项目事实冒充稿面内容。`samples` 只为隔离示例生成回归对照。
- 用 `sdk.score` 和 `sdk.report_html` 验证结果。报告记录 SDK 应用锁与评测口径，口径变化后应建立新基线。不要把模拟数据、自评分、缺少独立原稿的结果视为验收签字。

## 合并与回滚

底座镜像只接收上游代码。企业代码、发行锁、Agent 回归和工具适配在另一仓管理。每次升级先核对移交包与镜像 SHA，再用只读运行目录跑企业用例。失败时保留旧锁、旧部署和原工作区。升级需要迁移数据时，在副本上迁移并留存回滚快照。身份凭据、工作区、原件、评测集和业务发布库均不进入源码仓。

## 在开发工作台中提供交付组件

在现有 `Delivery` 上注册可选的 `workshop`。原有应用不声明时继续保留原有入口。宿主可继续使用 SDK v1，新增能力需要含 `Workshop` 的底座发行版。参见[协作流程与发布范围](builder.md)和[盘点复核示例](../kowiki/samples/stock.py)。

```python
from kowiki.sdk import Delivery, Workshop

delivery = Delivery(
    build=build_pages,
    workshop=Workshop(
        version="1.0.0",
        description="按批次导入盘点表，生成复核意见。",
        options=(
            ("timing", "比较口径", "选择适用的截止时点。", (
                ("day", "当日截止"),
                ("month", "月末截止"),
            )),
        ),
        configure=configure_project,
        checks=regression_checks,
    ),
)
```

- `Application.init(store, pid, name, demo=False)` 返回可重复构建的空白业务项目，仅含初始定义和结构，不能装入案例、验收件或历史输入。注册 `profile` 生成可按工作表名称和范围标识匹配的取数规格。
- `options` 每项给出稳定标识、显示名、说明和可选值对。首项为默认值。服务端只接收登记过的值。`configure(project, choices)` 在业务定义合入后检查属性和单位，绑定已有取数或计算能力。未满足条件时抛出面向专家的具体错误。
- `checks(facts, choices)` 在试做时接收独立副本，返回 `list[Check]`。将可复现的反例和明确的失败原因交给专家。独立验收另走已有评测引擎和 `Delivery.evaluate`。组件自带样例不参与独立验收。
- 宿主应让试做、验收和正式使用遵循相同的生成入口。稳定的页面和要素代号用来定位问题及重放原始输入。发布内容保存应用和组件版本、初始结构摘要、业务定义和选项。交付实现改变时更新组件版本并保留已发布版本的相应环境。不要运行资料、模型或网页中提交的代码。
