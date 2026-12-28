"""Turn a selected, structured specification table into unapproved shared facts."""

from openpyxl.utils import get_column_letter

from ...ontology import require
from ...registry import digest
from .. import attributes, definition
from ..artifacts.scene import short
from ..catalog import FORMAT, LIMIT, normalize
from ..evidence import Inputs


def extract(bundle, name, raw, mapping, *, reserved=()):
    """Require explicit column and unit choices. Never infer an identity from the row position."""
    require(isinstance(name, str) and name.lower().endswith((".xlsx", ".csv")) and len(raw) <= LIMIT,
            "请选择不超过 8 MiB 的 CSV 或 XLSX 规格表")
    source = digest(raw)
    blocked = [g for g in bundle["guards"] if g.get("purpose") == "sealed"]
    inputs = Inputs(definition.Files([(name, raw)], [*blocked, *reserved]))
    sheet = mapping.get("sheet")
    tables = [t for t, meta in inputs.profile.items() if not sheet or meta["sheet"] == sheet]
    require(len(tables) == 1, "请指定一张有产品规格的工作表")
    table = tables[0]
    rows = inputs.tables[table]
    require(1 < len(rows) <= 20001, "请核对表头及产品行数")
    headers = rows[0]

    def position(header):
        require(isinstance(header, str) and header.strip() and headers.count(header) == 1,
                "表内须有唯一列 " + str(header)[:80])
        return headers.index(header)

    identity = position(mapping["identity"])
    keys = mapping["keys"]
    require(isinstance(keys, list) and 1 <= len(keys) <= 12, "请选择匹配列")
    columns = [position(key) for key in keys]
    schema = attributes.catalog(bundle["graph"])
    specs = mapping["fields"]
    require(isinstance(specs, dict) and 1 <= len(specs) <= 64 and specs.keys() <= schema.keys(),
            "请选择当前本体的属性")
    fields = {}
    bindings = {}
    for path, spec in specs.items():
        col = position(spec["column"])
        require(col not in columns and col != identity and col not in bindings.values(), "规格列不能重复或用作匹配键")
        bindings[path] = col
        require(isinstance(spec.get("unit"), str), "请指定来源单位")
        fields[path] = dict(type=schema[path]["type"], unit=schema[path]["unit"],
                            basis=short(spec["basis"], 180), required=spec["required"])
    edition = short(mapping["edition"], 80)
    entries = []
    for number, row in enumerate(rows[1:], 2):
        if all(attributes._blank(value) for value in row):
            continue
        values = list(row) + [None] * max(0, len(headers) - len(row))
        facts = {}
        for path, col in bindings.items():
            if attributes._blank(values[col]):
                continue
            ev = inputs.origin(table, number, get_column_letter(col + 1))
            original = attributes._typed(schema[path], ev["value"])
            unit, target = specs[path]["unit"], fields[path]["unit"]
            facts[path] = {"value": normalize(original, unit, target), "source": source,
                           "edition": edition, "location": ev["location"]}
            if unit != target:
                facts[path].update(rawValue=original, rawUnit=unit)
        entries.append({"id": values[identity], "key": [values[c] for c in columns], "facts": facts})
    return {"format": FORMAT, "id": mapping["id"], "version": mapping["version"],
            "keys": keys, "fields": fields, "entries": entries}
