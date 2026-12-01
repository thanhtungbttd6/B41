"""Danh mục các loại súng luyện tập (dùng chung cho giao diện, model AI và cơ sở dữ liệu)."""

WEAPON_B41 = "b41"
WEAPON_TRUNG_LIEN = "trung_lien"

# Khóa trong config.json lưu tên file model của từng loại súng
MODEL_KEYS = {
    WEAPON_B41: "yolo_model_name_b41",
    WEAPON_TRUNG_LIEN: "yolo_model_name_trung_lien",
}

WEAPON_LABELS = {
    WEAPON_B41: "B41",
    WEAPON_TRUNG_LIEN: "Trung liên",
}


def weapon_label(weapon) -> str:
    """Tên hiển thị của loại súng (phiên cũ chưa ghi loại súng trả về chuỗi rỗng)."""
    return WEAPON_LABELS.get(weapon, "")
