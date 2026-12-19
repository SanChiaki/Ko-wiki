# 项目讨论归档（截至 2026-12-19）

这个文件夹是 Ko-wiki 项目在 Claude 项目里所有讨论的备份：项目聊天、每个讨论串、Artifacts 页面、Claude Docs 文档、项目文件。目的是即使产品功能变化或 Artifacts 打不开，这些内容也不会丢。

归档是**快照**，不随讨论更新。最新的规则和代码以仓库里的 `kowiki/` 为准。

## 先看哪个

1. **[决策与结论清单.md](决策与结论清单.md)**：所有讨论的结论汇总。每条都标了状态：
   - **已定**：用户明确确认过（写了用户原话和时间）
   - **试行**：用户说"先按这个搞一版"，不是最终决定
   - **提议**：Claude 提出的，用户还没确认
   - **已被取代**：后来的决定推翻了它
   - **待定**：还在等用户回答的问题
2. 想看某个话题的来龙去脉，再看下面对应的讨论串全文。

## 目录

```
archive/
  README.md                本文件
  决策与结论清单.md          结论汇总（已定 / 试行 / 提议 / 已被取代 / 待定）
  chat/
    项目聊天全文.md          项目聊天（用户和协调者）的全部 307 条消息
    widgets/                聊天里的图（SVG 小部件）
  threads/                  每个讨论串一份全文
  artifacts/                Artifacts 页面的 HTML 快照，可直接用浏览器打开
  docs/                     Claude Docs 文档，各有 markdown 和 PDF 两份
  project-files/            项目文件夹里的文件（书籍原文除外，见下）
```

## 讨论串

| 文件 | 讨论串 | 线程 ID |
|---|---|---|
| [2026-11-28-搭建通用agent知识库骨架](threads/2026-11-28-搭建通用agent知识库骨架.md) | 搭建通用 agent 知识库骨架 | cmsg_01XCPEa27dUWP1jvZZKR1MGcJLgHzvkukD8DjzieBp4nCH |
| [2026-12-01-搭建DORA智能访谈skill](threads/2026-12-01-搭建DORA智能访谈skill.md) | 搭建 DORA 智能访谈 skill | cmsg_01XCPEa27dUWP1jvZZKR1MGcFxFBpAjtkncoZmLxkjLwEb |
| [2026-12-01-搭建知识库与本体增长观测页](threads/2026-12-01-搭建知识库与本体增长观测页.md) | 搭建知识库与本体增长观测页 | cmsg_01XCPEa27dUWP1jvZZKR1MGc3hEEcxBebHV1ut92S8HTGF |
| [2026-12-01-梳理方案智能体端到端流程](threads/2026-12-01-梳理方案智能体端到端流程.md) | 梳理方案智能体端到端流程 | cmsg_01XCPEa27dUWP1jvZZKR1MGcEZmn3zRdAMfNxqrAXpLtAg |
| [2026-12-01-系统学习本体](threads/2026-12-01-系统学习本体.md) | 系统学习本体 | cmsg_01XCPEa27dUWP1jvZZKR1MGcYWePpxhdL2mNfs9vLhE99T |
| [2026-12-06-演示知识本体与决策本体价值](threads/2026-12-06-演示知识本体与决策本体价值.md) | 演示知识本体与决策本体价值 | cmsg_01XCPEa27dUWP1jvZZKR1MGcP43GBav1rVyfAp8ExZx6wa |
| [2026-12-06-盘点wiki已沉淀内容](threads/2026-12-06-盘点wiki已沉淀内容.md) | 盘点 wiki 已沉淀内容 | cmsg_01XCPEa27dUWP1jvZZKR1MGcBAWV2pDrPXjrgETzU3sSFk |
| [2026-12-07-规划方案智能体完整生命周期](threads/2026-12-07-规划方案智能体完整生命周期.md) | 规划方案智能体完整生命周期 | cmsg_01XCPEa27dUWP1jvZZKR1MGcW9ciczeNrp4hY6FPszHKwn |
| [2026-12-16-研究Palantir知识工程并画泳道图](threads/2026-12-16-研究Palantir知识工程并画泳道图.md) | 研究 Palantir 知识工程并画泳道图 | cmsg_01XCPEa27dUWP1jvZZKR1MGcXygDArGYNgyS83xQ9hZWk2 |
| [2026-12-16-统一资源本体与决策本体](threads/2026-12-16-统一资源本体与决策本体.md) | 统一资源本体与决策本体 | cmsg_01XCPEa27dUWP1jvZZKR1MGcJJcD5bapeoNY4gTjGSJ8fA |
| [2026-12-18-对齐Palantir迁移本体底座](threads/2026-12-18-对齐Palantir迁移本体底座.md) | 对齐 Palantir 迁移本体底座（原名：整理决策的定义与记录） | cmsg_01XCPEa27dUWP1jvZZKR1MGcGNHifhB8x71WQjwZ1NcG3f |
| [2026-12-18-研究auto-ontology对我们的用处](threads/2026-12-18-研究auto-ontology对我们的用处.md) | 研究 auto-ontology 对我们的用处 | cmsg_01XCPEa27dUWP1jvZZKR1MGcVXjjwGTYboKbu6cKGnCJs3 |
| [2026-12-misc-短讨论串合集](threads/2026-12-misc-短讨论串合集.md) | 四个短讨论串：探究个人 LLM Wiki 全局知识库思路、补充图片录入规则、撰写知识底座与 Agent 构建方法论、修复 iOS 18 打不开 artifact | 见文件内各节 |

本归档讨论串本身（归档项目讨论到 GitHub 仓库）只做了这次整理，没有收录。

## Artifacts 页面

| 文件 | 原页面 | 说明 |
|---|---|---|
| [企业知识工程范式.html](artifacts/企业知识工程范式.html) | https://claude.ai/artifact/LNPyh83ATwjeU9fFTaTmmx （slug 9cda6a00-03e0-41d7-ae5f-cfee9d35e63f） | Palantir 怎么做、范式图、我们的范式（四层：数据底座 / 本体 / 作业层 / Agent）、方案智能体示例 |
| [本体可视化.html](artifacts/本体可视化.html) | https://claude.ai/artifact/Ctqz9nkm8E5sEfqS3nMVjC （slug 6051a555-9b73-4e96-a9c6-38a8c1a6ffef） | v5：作业层在上，本体对象图在下 |
| [知识本体与决策本体演示.html](artifacts/知识本体与决策本体演示.html) | slug 7a969f5b | 早期演示，用的是已被取代的"两套本体"说法 |
| [产品思维30讲知识图谱.html](artifacts/产品思维30讲知识图谱.html) | slug 9493b359 | 梁宁例子知识库的图谱 |

## Claude Docs 文档

| 文件 | 原文档 | 状态 |
|---|---|---|
| 个人LLM-Wiki×本体-研究报告（[md](docs/个人LLM-Wiki×本体-研究报告.md) / [pdf](docs/个人LLM-Wiki×本体-研究报告.pdf)） | slug abed4554 | 早期研究 |
| 方案智能体全生命周期规划（[md](docs/方案智能体全生命周期规划.md) / [pdf](docs/方案智能体全生命周期规划.pdf)） | slug ce75f89b | 提议稿，部分说法未同步到 12-19 的新设计 |
| 知识底座与Agent构建方法论-初稿（[md](docs/知识底座与Agent构建方法论-初稿.md) / [pdf](docs/知识底座与Agent构建方法论-初稿.pdf)） | https://claude.ai/artifact/JJ9b7BsaveV4rFWccdSDQk （slug 8c104b3b） | 用户说过太早，只当原材料 |
| 决策的定义与记录-讨论稿（[md](docs/决策的定义与记录-讨论稿.md) / [pdf](docs/决策的定义与记录-讨论稿.pdf)） | slug d80e836c | 讨论稿，后来被"五问"简化 |
| 本体底座迁移方案-对齐Palantir（[md](docs/本体底座迁移方案-对齐Palantir.md) / [pdf](docs/本体底座迁移方案-对齐Palantir.pdf)） | https://claude.ai/artifact/DzYt7TJfHtahas8Z3JHtkc （slug 6936b4d1-1223-42a5-8070-898a9346c95d） | 用户已批准，第 1 步已合入（PR #16） |

markdown 导出版会丢掉文档里的交互小部件（图表、示意图），这些在 PDF 版里保留着。

## 项目文件

`project-files/` 按项目文件夹原样复制：

- `dashboard/`：观测页演示和截图
- `ko-wiki-example/`：梁宁例子知识库的两个压缩包（已删掉里面的 `raw/` 书籍原文）
- `methodology/`、`solution-agent/`：方法论 PDF、生命周期规划 PDF、`本体改造方案.md`（这份还是 12-17 的旧说法）
- `uploads/`：用户上传的两份会议记录和一张 iOS 截图

## 没有收录的内容

- **书籍原文**：用户上传的《梁宁·产品思维 30 讲》文本、《穷查理宝典》文本、悉达多 EPUB，以及例子压缩包里的 `raw/` 原文。这些有版权，仓库是公开的，所以不放。讨论里对它们的整理（摘要、图谱）都在。
- **状态类消息**：讨论串里的进度清单更新、记忆写入、"讨论串已结束"这类系统记录没有转录，只保留了人和 Claude 说的话、卡片和决策卡。
- **项目记忆**：Claude 的项目记忆笔记是工作笔记，没有逐份复制。里面记下的决定和用户原话都已经整理进 `决策与结论清单.md`，原始讨论都在聊天和讨论串全文里。
