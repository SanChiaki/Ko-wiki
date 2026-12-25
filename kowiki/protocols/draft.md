# 候选格式

draft.yaml 可以用 JSON 表达。以下是空白结构，具体名称、数量和顺序由学习者决定。

```json
{"ontology":{"module":"business","objects":{},"links":[],"functions":[],"actions":[]},"questions":{},"mappings":{},"guidance":"","findings":[]}
```

- questions 是按稳定问题 id 索引的映射。每条有 question 和 acceptance 两个非空字符串，可用 object 指向一个本模块对象名。问题 id 和模块名用小写英文、数字和连字符。
- guidance 是可复用的自然语言经验字符串。这里和其他可复用内容中不要复制项目原答、具体数字、来源坐标、客户信息或样例名单。
- findings 只在原项目留存。每条含 question（问题 id）、answer（历史结论或发现的文字）、basis（observed、hypothesis、open 三选一）、evidence（非空原文依据列表）、limits（局限或反证的文字，可选 counterevidence 另列反证依据）。每个问题至少有一条发现。每条依据含 ref（资料代号@版本）、location 和 quote 或 value。PPT 用 slide:页码 和连续短引文 quote，忽略空白。文本用 line:行号。表格用 工作表名!列号行号 和原值 value，空值用 null。有必要时另写 header 核对表头。假设和未决项也要引用引发疑问的原始证据。
- ontology.objects 为以类型名作键的映射，类型名无需模块前缀。每种对象可以有 description、identity、properties。properties 为属性名到属性说明的映射，支持 type 为 string、integer、number、boolean、array 或 object，可写 unit。只有需要复核或引用的取舍才标 role 为 decision。links 条目含 name、from、to，端点是已有类型。可将影响交付的关系标 role 为 output。规则和动作可以留空。可复算规则含 id、kind（calculation 或 check）、reads（对象名.属性名列表）、statement。动作含 id、does、outputs（输出名称列表）。只提议定义，不生成可执行代码。
- mappings 是可选的可复算查询，按稳定 id 索引。每条含 input（逻辑输入代号，不带版本）、sheet（表名）、op（count 数行，distinct 去重计数，sum 求和，histogram 分布或 single 单值）。除 count 外附 field（精确表头）。可选 where 为列名到具体原值的等值筛选映射。禁止把列字母当表头。只保留验证过的映射。

如果需要保留取舍，role: decision 放在对应对象上。不要放在单个属性上。工作簿转成文本后可能丢失单元格类型，回到原表核对数字、文字、布尔值和空白。以 learn check 的 mapping_checks 核对测得的范围。有未决事项时只冻结候选供试用。
