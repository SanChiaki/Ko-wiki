from ...ontology import require

FORMATS = ("pptx", "docx", "xlsx")


def formats(values):
    require(
        isinstance(values, (tuple, list)) and all(v in FORMATS for v in values),
        "交付格式无效",
    )
    return list(dict.fromkeys(values))
