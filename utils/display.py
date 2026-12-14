"""Hàm dùng chung để hiển thị tên mục tiêu."""

# Tên lớp của model (theo file ONNX) -> tên hiển thị
CLASS_DISPLAY_NAMES = {
    "drone": "UAV / Drone",
    "aircraft": "Máy bay",
    "bird": "Chim",
}


def display_target_name(raw) -> str:
    """Đổi tên lớp của model (ví dụ 'drone') thành tên hiển thị ('UAV / Drone')."""
    if raw == "Chưa nhận diện":
        return "Chưa nhận diện"
    if not raw or raw in ("Trượt", "Ngoài mục tiêu", "Ngoài bia"):
        return "Ngoài mục tiêu"
    key = str(raw).strip().lower()
    if key in CLASS_DISPLAY_NAMES:
        return CLASS_DISPLAY_NAMES[key]
    text = str(raw).replace("_", " ").strip()
    return text[:1].upper() + text[1:]
