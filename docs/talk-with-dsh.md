# 在 Studio 里和 DSH 谈着改

业务专家在网页里直接和 DeepSeek Harness（DSH）对话，说清楚哪里不对。DSH 自己读定义、查原文、追问口径、提出修改、按修改重跑历史案例，再把变好和变差的地方讲给专家听。合入仍由专家本人在页面上决定。

功能默认关闭，按团队开启。没有开启时，页面和原来一样。

## 从哪里开始

| 入口 | 适合什么 | DSH 能做什么 |
| --- | --- | --- |
| 评测差异里的「和 DSH 谈这条差异」 | 试答和历史结果不一致 | 读这项判断和差异，改判断的文字，或改本体，再重跑 |
| 「知识 → 本体演进」里的「和 DSH 谈本体」 | 对象、属性或关系划分得不对 | 提出新增、修改、删除、合并、拆分，迁移引用处，再重跑 |
| 工作台里的「和 DSH 一起学」 | 从历史项目学出一个新 Agent | 检查资料、推进学习、请教访谈问题、整理纪要 |
| 「知识 → 追加的历史项目」里的「和 DSH 一起看」 | 学完以后又找到历史项目 | 用现有定义[对照新项目](draft-updates.md)，讲清哪里不一样。点某条差异可以接着谈怎么改 |

对话在页面右侧。可以刷新、关掉页面，回来接着谈。每次对话只有发起人能看。

1. 说一句哪里不对，勾选授权后开始。授权范围是本次用到的定义、评测差异和学习资料，模型请求发给 DeepSeek。
2. DSH 拿不准口径时会出一张选择题。可以选，也可以自己写。
3. DSH 提出修改后，点「看重跑结果并决定」。先看修改前后的文字、依据和重跑对比，再合入或退回。
4. 重跑有变差项时，要逐项核对，单独勾选并写明理由才能合入。原来相符，现在有条件相符、待核或不符；原来有条件相符，现在待核或不符；原来写待核，现在答错，都算变差。
5. 数值没变，只改了成立条件或待核原因，也会列出前后两句。程序看不出意思是否相反，要由人逐条核对。
6. 学习中的访谈由 DSH 请教并整理成纪要。专家核对、改好并确认之后才会记录。重新学习或问题改过以后，旧纪要作废，要按新问题重新整理。只能确认最新的一份，别的标签页里留着的旧纪要会被拒绝。
7. 不满意就继续说，新的修改会取代同一次对话里的上一版。新的没有通过检查时，上一版和它的重跑结果都保留。也可以停止，或放弃这次对话。放弃会撤回没有合入的修改，记录保留。
8. 对话依据的评测失效后不能再谈下去，例如重新学习过，或别处改了定义。正在进行的一轮也会停下，不再提出修改。页面会说明原因，记录仍可查看。请重新回放，再从新的评测开始。

## DSH 做不到的事

- 不能合入、确认访谈、签认、定稿或发布。没有这样的工具，服务端也会拒绝。
- 不能填写追加项目和换知识版本的处理结论。
- 不能改[共用本体](shared-ontology.md)。涉及共用定义的提案不能在草稿里重跑或合入，由专家在页面提给维护人。
- 读不到独立验收的资料和答案。查找或猜编号都会得到“不在本次授权范围”。
- 不能读写电脑上的文件、运行命令、上网或装插件。启动前逐项核对组件，多出一项就停下，不发送任何内容。
- 依据必须逐字对得上。原文、评测里的原句和专家说过的话都由程序核对。一条引文只能出自同一条消息、同一个选项或同一处原文，不能把两句拼成一句。
- 账号停用、换团队、改密码或点停止之后，后续的模型请求和写入都会被拒绝。

程序只能检查引文和重跑结果，判断不了修改在业务上是否正确。历史项目少的时候，重跑没有变差不等于改对了。独立验收照旧。

## 开启

先按[独立 Agent](empty-agent.md)接通本机 dsh，再安装可选依赖。它自带约 100 MB 的运行时，不用另装 Node。

```sh
python3 -m pip install -r kowiki/requirements-dsh.txt
export KOWIKI_MODEL_PROVIDER=dsh
export KOWIKI_BUILDER_MODEL_TEAMS=team-example
export KOWIKI_EMBEDDED_DSH_TEAMS=team-example
```

三个变量缺一个，或 SDK 版本与[核对过的组件清单](../kowiki/agent/dsh-session.json)不一致，入口都不会出现。移除 `KOWIKI_EMBEDDED_DSH_TEAMS` 后重启即可关闭，已合入的修改和对话记录不受影响。

离线运行包不含这项依赖。在能联网、系统和 Python 版本相同的机器上执行 `python3.12 -m pip download -r kowiki/requirements-dsh.txt -d dsh-wheels`，核对后带进内网，再用 `pip install --no-index --find-links dsh-wheels -r kowiki/requirements-dsh.txt` 安装。

- 每个进行中的对话占约 500 MB 内存，全服务最多同时 3 个。DSH 说完就退出进程，等待专家回答最多保留 30 分钟。超时后回答照样能接上。
- 5 分钟没有任何响应会停止并说明原因。服务重启后，对话显示为已中断，可以接着谈，已完成的学习步骤不会重做。
- 对话记录存在工作区数据库。DSH 自己的会话文件在工作区的 `talks/` 目录，只用于续聊，放弃对话时删除。两处都有业务内容，按工作区的权限保管和备份。

## 不经 Studio 使用

核心能力都在 `kowiki.builder`，移除 `kowiki/studio` 后照常工作。

- [session_tools](../kowiki/builder/session_tools.py) 是工具本身。宿主用 `Grant` 绑定一个人、一个 Agent 和一个主题，再调用 `grant.call(工具名, 参数)`。[session_mcp](../kowiki/builder/session_mcp.py) 把同一组工具开放为本机 MCP 接口，只在对话进行时监听回环地址。
- [change_replay](../kowiki/builder/change_replay.py) 按待复核的修改重跑，草稿不变。任何文字修改都能用，不限于对话。

```python
from kowiki.builder import service

rev = service.write(store, {"id": agent, "op": "replayChange", "rev": rev, "key": change, "authorized": True},
                    actor, False, reauthorize)["rev"]
result = service.get(store, {"id": agent, "op": "changeReplay", "key": change}, actor, False)["replay"]
# 人看过 result 之后再合入。有变差项时另加 acceptRegressions 和 regressionWhy。
service.write(store, {"id": agent, "op": "review", "rev": rev, "key": change, "outcome": "merge", "why": why,
                      "replay": result["id"]}, actor, False, reauthorize)
```

来自对话的修改必须先重跑才能合入。人自己提的文字修改仍可在页面直接合入，也可以用这个接口先重跑。重跑之后草稿、案例或修改有变化，结果作废，需要重来。合入后，这次重跑成为该决策的当前评测。

## 已验证与未验证

自动检查使用合成资料、真实的 DSH 进程和脚本模型，覆盖追问、提修改、重跑、合入、停止、进程被杀、长时间无响应、两人同时使用和越权请求。真实模型谈得准不准、用登录账号代替 API Key，都要在开启前单独验证。升级 DSH 时先更新组件清单并重跑这些检查，不要只改版本号。
