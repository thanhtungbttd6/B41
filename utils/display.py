"""Hàm dùng chung để hiển thị kết quả."""

from module.red_target import CENTER_LABEL, MISS_LABEL


def display_target_name(raw) -> str:
    """Nhãn kết quả lưu trong cơ sở dữ liệu (Trúng tâm / Lệch trái, cao / Trượt)."""
    if not raw:
        return MISS_LABEL
    return str(raw)


def result_tone(label) -> str:
    """Màu hiển thị: success (trúng tâm), warning (lệch), danger (trượt)."""
    if label == CENTER_LABEL:
        return "success"
    if not label or label == MISS_LABEL:
        return "danger"
    return "warning"


def format_offset(dx, dy, bar_thickness_cm=0) -> str:
    """Độ lệch so với tâm bia: theo cm nếu biết kích thước thực của thanh đỏ, nếu không theo % bề dày thanh."""
    if dx is None or dy is None:
        return "--"
    if bar_thickness_cm and bar_thickness_cm > 0:
        fx, fy, suffix = dx * bar_thickness_cm, dy * bar_thickness_cm, " cm"
        value = lambda v: f"{abs(v):.1f}"
    else:
        fx, fy, suffix = dx * 100, dy * 100, "%"
        value = lambda v: f"{abs(v):.0f}"
    horiz = "phải" if fx > 0 else "trái"
    vert = "thấp" if fy > 0 else "cao"
    return f"{horiz} {value(fx)}{suffix} · {vert} {value(fy)}{suffix}"
