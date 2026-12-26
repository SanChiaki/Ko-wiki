"""Scoring parameters and the explanation saved with each report."""

from ..agent.artifacts import fidelity
from ..ontology import require

THRESHOLD = 85
WEIGHTS = {"elements": 65, "fidelity": 25, "evidence": 10}
IMAGE_WEIGHT = 0.3
_READINGS = {100: "完全满足", 50: "部分满足", 0: "未满足"}
DELIVERY_MODES = {"autonomous": "自主出稿", "template": "指定模板还原"}
PROFILES = {
    "general": ("通用演示", "面向普通读者，核对信息层次、阅读顺序和图文关系。", 14),
    "briefing": ("投屏汇报", "面向现场听众，关注远距离可读性、关键结论与重点突出程度。", 18),
    "technical": ("技术详读", "面向可放大查阅的专业读者，允许较高密度，关注标注、连线和对应关系。", 12),
}


def weights(mode):
    return {("visual" if k == "fidelity" and mode == "autonomous" else k): weight
            for k, weight in WEIGHTS.items()}


def mode_for(delivery_mode, alignment, document=False):
    if document or alignment == "definition":
        require(delivery_mode is None, "文件对照或按交付定义核对时，请勿同时指定 PPT 验收模式")
        return "document" if document else "definition"
    if delivery_mode is None:
        return "autonomous"
    require(isinstance(delivery_mode, str) and delivery_mode in DELIVERY_MODES, "请选择自主出稿或指定模板还原")
    return delivery_mode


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


def describe(threshold=THRESHOLD, mode="autonomous"):
    names = {"elements": "验收要素", "fidelity": {"document": "文件对照", "definition": "编排与样式"}.get(
        mode, "原稿还原度"), "visual": "视觉质量（人工判读）", "evidence": "数据依据"}
    portions = "、".join(f"{names[k]} {w}%" for k, w in weights(mode).items())
    groups = "、".join(f"{name} {w}%" for name, w, _ in GROUPS)
    text, layout, appearance = fidelity.STRUCTURE_WEIGHTS
    rendering = (
        f"匹配的页面按结构 {1 - IMAGE_WEIGHT:.0%} 和渲染 {IMAGE_WEIGHT:.0%} 计分。"
    )
    return {
        "threshold": threshold,
        "reviewChoices": [[value, text] for value, text in _READINGS.items()],
        "deliveryModes": [list(pair) for pair in DELIVERY_MODES.items()],
        "visualProfiles": [[k, v[0]] for k, v in PROFILES.items()],
        "mode": mode,
        "visual": "原生检查与模型意见仅供核对。自主出稿按实际页图人工判读视觉质量，缺图或未判读保留缺口。",
        "delivery": f"交付稿按{portions}计分。",
        "ontology": f"本体按{groups}计分。每项决策需要只改变一个输入的对照用例。",
        "gates": f"两类验收分别判断，分项通过线为 {threshold:g} 分。关键项失败、缺少必测覆盖或组件拦截时不能发布。",
        "alignment": f"优先使用唯一稳定页标。其他页一对一匹配，结构相似度至少 {fidelity.MIN_STRUCTURE:.0%}，有文字时还需文字相似度至少 {fidelity.MIN_TEXT:g}%。未配对页的还原分为零。自主出稿只展示差异，模板还原缺页会阻断。按页码只供诊断。",
        "structure": f"原生结构的文字与数字占 {text:.0%}，位置尺寸占 {layout:.0%}，形状、颜色和图像占 {appearance:.0%}。缺少的比较维度不计权重。",
        "rendering": rendering,
    }
