"""Scoring parameters and the explanation saved with each report."""

from ..agent.artifacts import fidelity
from ..ontology import require

THRESHOLD = 85
WEIGHTS = {"elements": 65, "fidelity": 25, "evidence": 10}
IMAGE_WEIGHT = 0.3
_READINGS = {100: "完全满足", 50: "部分满足", 0: "未满足"}


def review_percent(value):
    """One explicit human choice for project, document and builder reviews."""
    require(type(value) is int and value in _READINGS, "请选择有效的判读结论")
    return value


# Fixed family weights keep a long list of type checks from swamping decision behaviour.
GROUPS = [
    ("定义", 20, ("field", "object")),
    ("依赖与接口", 25, ("link", "action", "method", "function")),
    ("交付反查", 20, ("discover", "mapping", "question")),
    ("独立回放", 35, ("behavior", "mapping_case", "record_case")),
]


def describe(threshold=THRESHOLD):
    names = ("验收要素", "页面或文件对照", "数据依据")
    portions = "、".join(
        f"{name} {WEIGHTS[k]}%"
        for name, k in zip(names, ("elements", "fidelity", "evidence"), strict=True)
    )
    groups = "、".join(f"{name} {w}%" for name, w, _ in GROUPS)
    text, layout, appearance = fidelity.STRUCTURE_WEIGHTS
    rendering = (
        f"匹配的页面按结构 {1 - IMAGE_WEIGHT:.0%} 和渲染 {IMAGE_WEIGHT:.0%} 计分。"
    )
    return {
        "threshold": threshold,
        "reviewChoices": [[value, text] for value, text in _READINGS.items()],
        "delivery": f"交付稿按{portions}计分。",
        "ontology": f"本体按{groups}计分。每项决策需要只改变一个输入的对照用例。",
        "gates": f"两类验收分别判断，分项通过线为 {threshold:g} 分。关键项失败、缺少必测覆盖或组件拦截时不能发布。",
        "alignment": f"按内容对照时优先使用唯一稳定页标。其他页一对一匹配，结构相似度至少 {fidelity.MIN_STRUCTURE:.0%}，有文字时还需文字相似度至少 {fidelity.MIN_TEXT:g}%。缺页和额外页计零。",
        "structure": f"原生结构的文字与数字占 {text:.0%}，位置尺寸占 {layout:.0%}，形状、颜色和图像占 {appearance:.0%}。缺少的比较维度不计权重。",
        "rendering": rendering,
    }
