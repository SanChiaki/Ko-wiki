# 讨论串：研究 auto-ontology 对我们的用处

- 线程 ID：cmsg_01XCPEa27dUWP1jvZZKR1MGcVXjjwGTYboKbu6cKGnCJs3
- 时间：2026-12-18（UTC）
- 说明：原样保留消息正文；进度清单等自动状态省略。研究对象是 https://github.com/NVIDIA/auto-ontology。

---

**oamoam · 2026-12-18 01:27**

深入研究一下，看看对我们有什么用

**Claude · 01:27**

我先读它的代码和文档，再对照我们的本体设计和范式。

> 协调者转述（01:27）：The project in question is https://github.com/NVIDIA/auto-ontology. My attached answer came from one read of its README only (nothing run, benchmark claims unverified), so treat it as a starting point to check, not as established. "我们" means this project's work: the in-company knowledge-engineering paradigm and the single two-layer ontology (object/link/action/function below, decision nodes above) in SanChiaki/Ko-wiki; project memory has the details. The person prefers Chinese, plain language with examples.

**Claude · 01:28**

**结论：** 它的**做法**值得借，**工具本身**眼下用不上。我把代码拉下来读了（2026-12-17 的最新版），没有部署运行。

**先纠正前面的两点说法**
- 它的“本体”其实很窄，基本是**一张表对应一个概念**，再加上字段、表与表怎么关联、指标的 SQL 公式。代码里明确写了“描述性文字不是可执行的流程，也不是动作的许可”，所以它连我们下层的“动作”“函数（规则）”都没有，只覆盖了“对象、链接”这一块。
- README 里说的“用后学回去”大多还没做。现在的情况是：人改了以后，下一次回答马上就用上；“认证”只是挂一个“已审核”标记，不影响 Agent 怎么查。让 Agent 从历史对话里学的那部分，文档里自己写着“计划中，还没实现”。

**值得直接借的 6 个做法**（都不用装它）
1. **用“有本体 vs 没本体”的差距来评价本体。** 同一个 Agent、同一批题目，各跑一遍再比。我们有现成的已验收方案当标准答案，可以直接照这个办法衡量本体到底帮了多少，比单纯打分更有说服力。
2. **先查“能不能答”，再动手。** 它有一步 check_answerable：问题里有个词在本体里找不到，就直说缺什么，不硬猜。换到我们这里：判断“机柜利旧要不要加热交换器”之前，先查需要的对象、属性、规则是不是都有，缺了就报“本体缺口”，交给业务人员去补。
3. **逐字段认证，底下变了就提示重审。** 已认证的公式会记一个“指纹”，底层表结构一变就标出来。换到我们这里：决策节点引用了“设备.功耗”，一旦这个属性的定义改了，所有引用它的决策都标成“待专家重新确认”。这和我们“治理人管下层、专家管决策”的两条审批线正好对得上。
4. **自动起草只补空白，不覆盖人改过的。** 重跑时只处理还没有概念的表，人工修改一律保留。我们的 dora merge 也应该守这条。
5. **AI 推出来的关系要拿数据验证过才保留。** 它推断出“这两张表能关联”之后，会真去关联一次，有结果才存下来。换到我们这里：AI 从文档里起草的规则或链接，先拿历史验收方案核对一遍，不矛盾才进入待审。
6. **访谈记录里分清“改口”和“矛盾”。** 它从对话里抽知识时有个很实用的区分：专家先说 3000、后来说 4800，是“后者取代前者”；同时坚持两种说法、一直没定下来，是“矛盾”，要标出来问人。DORA 访谈整理时可以直接用。

另外，它给“关系”和“指标”列的检查清单也可以借来当我们链接、函数节点的填写模板：关系要写方向、一对一还是一对多、反例；指标要写单位、口径、分母。

**当工具用：有条件**
只有一种情况值得试：公司的站点、设备台账已经放在 SQL 数据库里。那它可以从表结构自动起草下层的对象和链接，导出成 YAML 再转进我们的本体。不过它要部署一整套服务（Docker、Postgres、网页端，外加 4 个模型角色），本体存在数据库里，不像我们用文件，任何 Agent 都能直接读。另外这个项目很新，昨天还在更新。动作、决策，以及从专家和文档里提知识这几块，它都帮不上。

所以想问你一个问题：**站点、设备这些数据，现在是在数据库里，还是主要在 Excel 和文档里？** 这决定了第二部分值不值得试。上面 6 条里你觉得哪条最该先落地，我可以先把它写进范式里。

来源：[auto-ontology](https://github.com/NVIDIA/auto-ontology)、[architecture.md](https://github.com/NVIDIA/auto-ontology/blob/main/docs/architecture.md)、[Apache Ossie](https://ossie.apache.org/)（它导入导出用的开放格式，原名 Open Semantic Interchange）
