# lint：体检和清理

**输入**：无。建议每次 ingest 之后、或每周做一次。
**输出**：修好的笔记，一份留给人处理的问题清单，`log.md` 里的一条记录。

## 步骤

1. 运行 `python3 -m kowiki validate`。有错误先全部修掉。
2. 运行 `python3 -m kowiki lint`，逐条处理：

   | 代码 | 含义 | 怎么办 |
   | --- | --- | --- |
   | `orphan` | 笔记没有任何关系 | 按 `link.md` 给它找关系。确实没用就列入清单请人决定是否删除 |
   | `no-source` | 没有出处 | 找到出处补上 `from_source`。找不到就列入清单 |
   | `duplicate-name` | 两篇笔记同名或别名相同 | 合并成一篇，保留内容更全的 id，其余 id 的引用全部改过来 |
   | `link-untyped` | 正文提到某笔记但没标关系 | 想清楚关系并补上。只是顺带一提就不管 |
   | `no-summary` | 缺一句话摘要 | 补上 |
   | `derived-stale` `index-stale` | 生成文件过期 | 运行 `infer` 和 `index` |
   | `type-underused` | 子类型实例太少 | 不要自己动本体。列入清单，建议人把它并回父类型 |
   | `proposal-*` | 类型提案不合格 | 按 `propose-type.md` 补全，或把提案的 status 改为 `withdrawn` |

3. 做工具查不出来的检查。抽查最近改动的笔记：
   - 类型选得对不对（对照 `ontology.yaml` 的判定标准）。
   - 有没有互相矛盾的说法。有就给双方加 `contradicts`，不要擅自删掉其中一方。
   - 有没有一篇讲了好几件事的笔记，有就拆开。
4. 再跑一次 `validate`、`infer`、`index`。
5. 在 `log.md` 追加一条记录，把需要人决定的事项写清楚。

## 不要做

- 不要删除笔记。删除由人决定。
- 不要为了消掉警告而乱加关系。
