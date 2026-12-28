"""Read an independently authorized, immutable set of shared ontology instances."""

from __future__ import annotations

import ast
import re
from copy import deepcopy
from decimal import Decimal

from ..ontology import require
from ..registry import identifier, version
from ..sources import fingerprint
from . import attributes, instances
from .artifacts.scene import ancestors, short
from .definition import encode
from .tools import arithmetic

FORMAT = "ko-catalog/1"
CONFIGURED = "ko-catalog/2"
VERSIONED = "ko-catalog/3"
LIMIT = 8 * 1024 * 1024
GUIDE = """
job.catalog 是共享实例目录，与输入文件清单 job.inputs.catalog 分开。匹配键是表头，不能用它拼出本体属性名。
只需把同一数据行的每个 keys 列登记为普通 cell 记录，省略 field、scope 和 targets。按 keys 顺序逐个引用它们做 match，
refs 不加入其他列、数量或站点，不能跨行。每行单独匹配一次，换用新的记录 id。读取每个属性时只引用本行的匹配记录。
例如仅有一个键且对应 B 列时，同一批可提交
{"tool":"record","items":[{"id":"key2","cell":"T1!B2"},{"id":"product2","catalog":"match","refs":["key2"]},
{"id":"spec2","catalog":"read","refs":["product2"],"field":"job.catalog.fields 中的实际完整属性路径","targets":[]}]}
多键时必须提供全部键的单元格记录。请先核对当前表、行号、列和属性路径。失败的批次不会写入任何记录。
若某行条件不符，去掉该行未命中的 read 和依赖它的计算，再提交本批其余记录。不要重复试读同一项。
保留该行 match 及能读取的其他属性。若 required 项缺失，首次 finish 就要传 incomplete:true。
若 job.catalog 有 selectionColumns，同一实例同一属性可以有多套配置。每行独立 match、read 同一个 field，
宿主按该行的原始条件列自动选取唯一适用规格。不要传配置参数、when、variant、值或其他行的匹配记录。
成功的 read 已通过本行全部适用条件。catalogSelection 为 exact 时，checks 的每个 value 都与授权原值精确相符，
包括精确版本。该行可正常取值并计入汇总。只说明限所列原值，不外推后续版本，不能因没有下限或系列名而标为待核。
仅当 catalogSelection 为 versionFloor 时，含 minimum 的核对项按范围匹配，其他条件仍精确匹配。
该项的 value 是本行实际版本，minimum 是同产品、同制式、同 V 系列的含边界下限。
表内写清实际版本。说明范围时照录 versionSeries 作为系列名，R、C 是系列内依次比较的版本号，不能拼入系列名。
写明限同一系列及含边界的起始版本，不能笼统写“及以上”或推及其他系列。
不同记录可以分别精确命中、按范围命中或缺失。改稿时依 records 和 catalogGaps 逐项核对，条件未展开时用 inspect 回看原记录。
未命中只代表锁定目录未授权，不要猜测缺口的版本下限或声称设备不支持。
即使型号相同也不得跨行复用取值。未命中配置时保留该行待核，不能按型号或配置名称猜数。
匹配和取值不可手填。先核对 basis 及清单中本行的适用条件，只读取确实适用的属性，不能试读不符合条件的其他配置。
若 read 返回单条 basis，请按它核实适用范围，可用 inspect record 复查。条件不符或缺少对应属性时保留缺口，
其他可用属性可单独取证。交付中引用所用属性记录。
表格单元格用 {{记录id}} 单独绑定取值，不要给整表附上所有记录的 refs。译文用各自的 statement 记录绑定，
每条只引用对应的属性，不遗漏限制条件。目录缺项只能说明本次尚未取得依据，不能推断原件没有该项。
用量须从同一配置行用 cell 读取，先逐行计算，跨行只能用加法或 sum 汇总各行的计算记录。
缺键、无匹配或规格缺失时明确说明缺口和影响。缺少 required 属性须用 incomplete:true 保留待核稿。
"""


def normalize(value, unit, target):
    if unit == target:
        return value
    require(type(value) in (int, float) and {unit, target} == {"kg", "g"},
            "来源与本体单位不一致，目前仅支持 g 和 kg 互换")
    return float(Decimal(str(value)).scaleb(-3 if unit == "g" else 3))


def _shape(obj, keys):
    require(type(obj) is dict and set(obj) == set(keys.split()), "共享目录字段不完整或含有未知项")


def _key(values, size):
    require(type(values) is list and len(values) == size and
            all(type(v) in (str, int) and instances._key(v) and len(str(v)) <= 180 for v in values),
            "匹配键须完整，使用原始文本或整数，不能包含空值或表格错误")
    return tuple(values)


def _sum_only(node):
    """Only add independently computed lines. No embedded products or constants."""
    if isinstance(node, ast.Name):
        return True
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        return _sum_only(node.left) and _sum_only(node.right)
    return (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "sum"
            and all(_sum_only(arg) for arg in node.args))


def _validate_conditions(when):
    require(type(when) is dict and 1 <= len(when) <= 8, "请指定 1 至 8 个核对列")
    for header, value in when.items():
        require(short(header, 80) == header and short(value, 180) == value and instances._key(value)
                and not any(c in header + value for c in "\r\n\t"), "核对列和条件须为完整文本")


_RELEASE = re.compile(r"([A-Z][A-Z0-9_-]*[0-9][A-Z0-9_-]*(?: [A-Z][A-Z0-9_-]*){0,2} V[0-9]{3})R([0-9]{3})C([0-9]{2})")


def release_parts(text):
    """Only compare fixed-format releases within one full product, technology and V series."""
    match = _RELEASE.fullmatch(text) if len(text) <= 180 else None
    return (match[1], int(match[2]), int(match[3])) if match else None


def _validate_floors(group, keys, versioned):
    choices = assertions(group)
    columns = set()
    for fact in choices:
        if "versionFloor" not in fact:
            continue
        require(versioned, "版本范围须使用支持该条件的新版目录")
        rule = fact["versionFloor"]
        _shape(rule, "column quote")
        column = rule["column"]
        require(isinstance(column, str) and column in fact.get("when", {}) and column not in keys,
                "版本范围须对应项目行核对列，不能使用实例匹配键")
        minimum = fact["when"][column]
        require(release_parts(minimum) and rule["quote"] == minimum + " and later versions",
                "版本下限或后续版本依据不完整")
        columns.add(column)
    if not columns:
        return
    require(len(columns) == 1, "同一属性下的版本范围须使用同一核对列")
    column = columns.pop()
    # Within one exact selector and series, two lower-bounded intervals always intersect.
    # An exact release is safe alongside one interval only when it precedes the floor.
    floors, latest = {}, {}
    for fact in choices:
        when = fact["when"]
        parsed = release_parts(when[column])
        if not parsed:
            continue
        series, r, c = parsed
        key = (series, tuple(sorted((k, v) for k, v in when.items() if k != column)))
        if "versionFloor" in fact:
            require(key not in floors, "同一配置的两个版本范围重叠，请核对适用条件")
            floors[key] = (r, c)
        else:
            latest[key] = max(latest.get(key, (-1, -1)), (r, c))
    require(all(key not in latest or latest[key] < floor for key, floor in floors.items()),
            "精确版本与同一配置的版本范围重叠，请核对适用条件")


def _matches(fact, actual):
    when = fact.get("when", {})
    if "versionFloor" not in fact:
        return when == actual
    column = fact["versionFloor"]["column"]
    selected, minimum = release_parts(actual[column]), release_parts(when[column])
    return (selected is not None and selected[0] == minimum[0] and selected[1:] >= minimum[1:]
            and all(k == column or actual[k] == v for k, v in when.items()))


def _row_checks(ledger, table, row, headers):
    """Read the pinned input row once. No model-supplied labels, values or addresses."""
    from openpyxl.utils import get_column_letter

    checks = []
    columns = ledger.inputs.tables[table][0]
    for header in sorted(headers):
        require(columns.count(header) == 1, "缺少或重复的适用条件列 " + header)
        address = get_column_letter(columns.index(header) + 1) + str(row)
        evidence = ledger.cell(table + "!" + address)
        value = evidence["value"]
        require(evidence["header"] == header and isinstance(value, str) and value.strip(),
                f"本行适用条件缺失或非文本，请核对 {table}!{address}（{header}）并保留缺口")
        checks.append({"header": header, "address": address, "value": value})
    return checks


def assertions(group):
    """Expand one validated property into its independent source assertions."""
    return group["variants"] if "variants" in group else [group]


def _validate_group(group, configured, keys):
    require(type(group) is dict, "请核对共享规格格式")
    if "variants" not in group:
        return
    require(configured, "多配置规格须使用新版目录")
    _shape(group, "variants")
    variants = group["variants"]
    require(type(variants) is list and 2 <= len(variants) <= 2000, "多配置属性需要 2 至 2000 条规格")
    columns, seen = None, set()
    for fact in variants:
        require(type(fact) is dict and "when" in fact and "basis" in fact,
                "同一实例的同一属性有多条规格，每条都须填写项目行核对条件和适用说明")
        when = fact["when"]
        _validate_conditions(when)
        if columns is None:
            columns = set(when)
            require(columns.isdisjoint(keys), "配置核对列不能重复使用实例匹配键")
        require(when.keys() == columns, "同一实例的同一属性须使用相同的配置核对列，不能混入兜底值")
        selector = tuple(sorted(when.items()))
        require(selector not in seen, "同一实例的同一属性配置条件重复，请核对或只采纳一条")
        seen.add(selector)


def _select(group, ledger, table, row):
    choices = assertions(group)
    checks = _row_checks(ledger, table, row, choices[0].get("when", {}))
    actual = {c["header"]: c["value"] for c in checks}
    found = [fact for fact in choices if _matches(fact, actual)]
    if len(found) != 1:
        cells = "、".join(f"{table}!{c['address']}（{c['header']}）" for c in checks)
        raise ValueError(
            "本行不符合共享规格的适用条件。锁定的清单与目录下重复读取结果相同。"
            "请移除此项 read 及依赖它的计算，重新提交本批其余记录。本行此项待核，"
            "缺少必填项时用 incomplete:true 提交。核对位置 " + cells
        )
    fact = found[0]
    if "versionFloor" in fact:
        rule = fact["versionFloor"]
        for check in checks:
            if check["header"] == rule["column"]:
                check.update(minimum=fact["when"][rule["column"]], quote=rule["quote"])
    return fact, checks


def _validate_fact(fact, path, unit, bundle, sealed, configured):
    shape = "value source edition location"
    if "when" in fact:
        _validate_conditions(fact["when"])
        shape += " when"
    if "versionFloor" in fact:
        shape += " versionFloor"
    if configured and "basis" in fact:
        short(fact["basis"], 180)
        shape += " basis"
    if "rawValue" in fact:
        _shape(fact, shape + " rawValue rawUnit")
        require(isinstance(fact["rawUnit"], str) and fact["rawUnit"] != unit and
                normalize(fact["rawValue"], fact["rawUnit"], unit) == fact["value"],
                "规格换算与原值或单位不符")
    else:
        _shape(fact, shape)
    require(fact["value"] is not None and instances._key(fact["value"]), "未知值请省略该项规格")
    instances.bind_field(bundle["graph"], path, {"value": fact["value"], "unit": unit})
    require(isinstance(fact["source"], str) and re.fullmatch("[a-f0-9]{64}", fact["source"]),
            "规格缺少来源文件摘要")
    require(fact["source"] not in sealed, "独立验收材料禁止作为目录来源")
    short(fact["edition"], 80)
    short(fact["location"], 160)


class Catalog:
    """Only the host supplies the data and independent pin. The prompt sees the contract."""

    def __init__(self, data, pin, bundle):
        require(type(data) is dict and pin and fingerprint(data) == pin, "共享目录与授权摘要不符")
        require(len(encode(data).encode()) <= LIMIT, "共享目录超过 8 MiB")
        data = deepcopy(data)
        _shape(data, "format id version keys fields entries")
        require(data["format"] in (FORMAT, CONFIGURED, VERSIONED), "未知的共享目录格式")
        configured = data["format"] != FORMAT
        selectors = {}
        self.lock = {"format": data["format"], "id": identifier(data["id"]), "version": version(data["version"]),
                     "digest": pin, "agent": bundle["digest"], "ontology": bundle["ontology"]}
        self.keys = data["keys"]
        require(isinstance(self.keys, list) and 1 <= len(self.keys) <= 12 and
                all(short(k, 80) == k for k in self.keys) and len(set(self.keys)) == len(self.keys),
                "请给出不重复的匹配表头")
        self.fields = data["fields"]
        require(type(self.fields) is dict and 1 <= len(self.fields) <= 64, "请提供 1 至 64 个目录属性")
        schema = attributes.catalog(bundle["graph"])
        for path, spec in self.fields.items():
            _shape(spec, "type unit basis required")
            field = schema.get(path)
            require(field and spec["type"] and field["type"] == spec["type"] and field["unit"] == spec["unit"],
                    "共享属性与 Agent 的本体路径、类型或单位不符 " + str(path)[:100])
            short(spec["basis"], 180)
            require(type(spec["required"]) is bool, "请明确属性是否必填")
        require(len({p.rpartition(".")[0] for p in self.fields}) == 1, "同一目录只能包含一种对象")
        entries = data["entries"]
        require(type(entries) is list and 1 <= len(entries) <= 20000, "目录应有 1 至 20000 个实例")
        self.index = {}
        subjects = set()
        sealed = {g["sha"] for g in bundle["guards"] if g.get("purpose") == "sealed" and "sha" in g}
        for entry in entries:
            _shape(entry, "id key facts")
            subject = short(entry["id"], 180)
            match = _key(entry["key"], len(self.keys))
            require(subject == entry["id"] and subject not in subjects and match not in self.index,
                    "实例 ID 或匹配键重复，请核对冲突或补充区分条件")
            subjects.add(subject)
            self.index[match] = entry
            facts = entry["facts"]
            require(type(facts) is dict and facts and facts.keys() <= self.fields.keys(), "实例含未声明属性或没有规格")
            for path, group in facts.items():
                _validate_group(group, configured, self.keys)
                for fact in assertions(group):
                    _validate_fact(fact, path, self.fields[path]["unit"], bundle, sealed, configured)
                _validate_floors(group, self.keys, data["format"] == VERSIONED)
                if "variants" in group:
                    columns = sorted(group["variants"][0]["when"])
                    require(selectors.setdefault(path, columns) == columns,
                            "同一多配置属性须使用相同的配置核对列")
        self.profile = {**self.lock, "keys": self.keys, "fields": self.fields}
        # Only diagnostic state for this run. Never expose unselected facts or failed record IDs.
        self.gaps = {}
        if selectors:
            self.profile["selectionColumns"] = selectors

    def input_graph(self, graph):
        """Keep catalogue-only properties out of every automatic and manual input binding."""
        result = deepcopy(graph)
        for path in self.fields:
            owner, _, key = path.rpartition(".")
            for group in ("fields", "properties"):
                result["objects"][owner].get(group, {}).pop(key, None)
        return result

    def _match(self, ledger, refs, records):
        require(len(refs) == len(self.keys), "请按目录所需匹配键的顺序逐项引用输入单元格")
        origin = None
        values = []
        for header, ref in zip(self.keys, refs):
            cell = records[ref]
            require(cell["kind"] == "input" and cell["verified"] and not cell["pending"]
                    and not cell.get("staleBy") and not cell.get("supersededBy")
                    and len(cell["evidence"]) == 1, "匹配键必须来自有效的项目输入单元格")
            ev = cell["evidence"][0]
            address = re.fullmatch(r"[A-Z]+([1-9]\d*)", ev["address"])
            require(address and int(address[1]) > 1 and ev["header"] == header,
                    "需要数据行的原始列 " + header)
            here = (ev["ref"], ev["sheet"], int(address[1]))
            require(origin is None or here == origin, "所有匹配键必须来自同一输入表的同一行")
            origin = here
            table = next((k for k, v in ledger.inputs.profile.items()
                          if (v["ref"], v["sheet"]) == here[:2]), None)
            require(table and ledger.inputs.tables[table][0].count(header) == 1
                    and ledger.cell(table + "!" + ev["address"]) == ev
                    and fingerprint(cell["value"]) == fingerprint(ev["value"]),
                    "匹配表头不唯一或输入值已改变")
            values.append(ev["value"])
        entry = self.index.get(_key(values, len(self.keys)))
        require(entry, "锁定目录中没有完整匹配的实例，请核对版本与条件")
        return entry, {"ref": origin[0], "sheet": origin[1], "row": origin[2]}, table

    def resolve(self, ledger, records, key, action, refs, path):
        if action == "match":
            require(path is None, "匹配记录不能冒充属性")
            entry, origin, _ = self._match(ledger, refs, records)
            value = entry["id"]
            detail = {"relation": "usesProductVersion"}
        else:
            require(action == "read" and len(refs) == 1 and path in self.fields,
                    "读取规格须引用一个匹配记录并指定已批准的完整属性路径")
            parent = records[refs[0]]
            require(parent.get("catalog", {}).get("action") == "match" and not parent.get("pending")
                    and not parent.get("supersededBy") and not parent.get("staleBy"),
                    "必须先匹配本行实例，不接受手填的实例 ID")
            entry, origin, table = self._match(ledger, parent["parents"], records)
            require(parent["value"] == entry["id"] and parent["catalog"]["lock"] == self.lock,
                    "匹配记录与当前目录不一致")
            group = entry["facts"].get(path)
            try:
                require(group, "该实例缺少所需属性，请保留待核项")
                fact, checks = _select(group, ledger, table, origin["row"])
            except ValueError:
                # Only after rechecking the matched row and pinned catalog. A malformed request
                # or a bad parent must never mark a valid selector as uncovered.
                row = origin["row"]
                self.gaps[table, row, path] = dict(table=table, row=row, field=path,
                                                   required=self.fields[path]["required"])
                if len(self.gaps) > 64:
                    self.gaps.pop(next(iter(self.gaps)))
                raise
            value = fact["value"]
            detail = {"field": path, "basis": fact.get("basis", self.fields[path]["basis"]),
                      **({"checks": checks} if checks else {}),
                      "assertion": fingerprint([entry["id"], path, self.fields[path], fact]),
                      "source": fact["source"], "edition": fact["edition"], "location": fact["location"],
                      **{k: fact[k] for k in ("rawValue", "rawUnit") if k in fact}}
            if "variants" in group:
                selector = [entry["id"], path, fact["when"]]
                if "versionFloor" in fact:
                    selector.append(fact["versionFloor"])
                detail["variant"] = fingerprint(selector)
        receipt = {"action": action, "lock": self.lock, "subject": entry["id"], "input": origin,
                   "record": key, "parents": refs, **detail}
        receipt["resultHash"] = fingerprint([receipt, value, [records[k].get("resultHash")
                                                            or records[k]["evidence"] for k in refs]])
        return {"value": value, "parents": refs, "verified": True, "catalog": receipt,
                "resultHash": receipt["resultHash"], "logic": self.lock["id"] + " @" + self.lock["version"],
                "scope": f"{origin['ref']} / {origin['sheet']} / {origin['row']}"}

    def applicability(self, receipt):
        """Return only the selected assertion's applicability, including singleton overrides."""
        # A v1 singleton can carry exact row conditions without a variants array.
        if receipt.get("action") != "read" or (self.lock["format"] == FORMAT and not receipt.get("checks")):
            return {}
        detail = {k: deepcopy(receipt[k]) for k in ("basis", "checks") if k in receipt}
        if detail.get("checks"):
            detail["catalogSelection"] = "exact"
        for check in detail.get("checks", []):
            if "minimum" in check:
                detail["catalogSelection"] = "versionFloor"
                detail["versionSeries"] = release_parts(check["minimum"])[0]
        return detail

    def verify_records(self, ledger):
        tables = {(v["ref"], v["sheet"]): k for k, v in ledger.inputs.profile.items()}
        for key, row in ledger.facts.items():
            # A recomputed formula alone cannot detect a simultaneous edit to a quantity
            # and its total. Reopen direct cell inputs as well as the catalog matches.
            if row.get("kind") == "input" and not row.get("queryId"):
                for ev in row["evidence"]:
                    if "address" in ev:
                        table = tables.get((ev["ref"], ev.get("sheet")))
                        require(table and ledger.cell(table + "!" + ev["address"]) == ev
                                and fingerprint(row["value"]) == fingerprint(ev["value"]),
                                "工作稿的输入单元格或取值已变化")
            path = f"{row.get('object')}.{row.get('field')}" if row.get("field") else None
            proof = row.get("catalog")
            if proof or path in self.fields:
                require(proof and proof.get("action") in ("match", "read"), "目录属性缺少匹配或取值回执")
                expected = self.resolve(ledger, ledger.facts, key, proof["action"], row["parents"], path)
                require(all(row[k] == v for k, v in expected.items())
                        and row["unit"] == (self.fields[path]["unit"] if path else ""),
                        "共享目录取值、依据或关联已变化")

            if row.get("formula"):
                value, refs = arithmetic(row["formula"], ledger.facts, catalog=self)
                require(refs == row["parents"] and value == row["value"], "原工作稿的算式与记录不符")

    @staticmethod
    def check_formula(records, refs, expression):
        # Keep the row provenance of every input, including mixed intermediate expressions.
        branches = {key: [records[k] for k in ancestors(records, [key])] for key in refs}
        points = (r["catalog"]["input"] for branch in branches.values() for r in branch if r.get("catalog"))
        origins = {(p["ref"], p["sheet"], p["row"]) for p in points}
        if not origins:
            return
        if len(origins) > 1:
            require(_sum_only(expression) and all(
                records[key].get("formula") and any(r.get("catalog") for r in branch)
                for key, branch in branches.items()
            ), "跨行只能用加法或 sum 汇总各配置行已计算的记录")
            return
        ref, sheet, row = origins.pop()
        for branch in branches.values():
            for record in branch:
                require(not record.get("queryId"), "请用 cell 登记与规格同一配置行的用量")
                if record["kind"] == "input":
                    ev = record["evidence"][0]
                    require((ev["ref"], ev.get("sheet")) == (ref, sheet)
                            and re.fullmatch(r"[A-Z]+" + str(row), ev.get("address", "")),
                            "规格和用量应来自同一配置行，逐行计算后再汇总")

    def require_complete(self, project, view):
        required = {k for k, f in self.fields.items() if f["required"]}
        if not required:
            return
        records = project["records"]
        used = {ref for item in view["trace"].values() for ref in item["path"]}
        matched = {k for k, r in records.items() if r.get("catalog", {}).get("action") == "match"}
        reads = {(r["parents"][0], r["catalog"]["field"]) for k, r in records.items()
                 if k in used and r.get("catalog", {}).get("action") == "read"}
        require(matched and all((k, path) in reads for k in matched for path in required),
                "共享目录必填规格尚未匹配、读取或引用，请补齐依据或以 incomplete:true 提交待核稿")
