# module/geometry_target.py
"""Xác thực hình học cho vật thể YOLO đã nhận diện + tính tâm/độ lệch.

Vật thể cần nhận diện chỉ có MỘT hình dạng cố định: một ô chữ nhật màu trắng hoặc
trắng xám, bên trong có một thanh ngang màu đen. Điểm cần báo trúng tâm là TRUNG ĐIỂM
của thanh đen này, không phải tâm khung chữ nhật YOLO trả về (khung YOLO chỉ xấp xỉ,
không chính xác tới từng điểm ảnh).

YOLO đã xác nhận "đây là vật thể cần ngắm, và điểm ngắm nằm trong khung của nó" (xem
utils/processing.py: check_object_center). Module này làm bước kế tiếp: xác thực lại
BẰNG HÌNH HỌC rằng khung đó đúng là ô trắng/xám + thanh đen (không phải khung YOLO bị
lệch/nhầm do ảnh mờ, thiếu sáng...), rồi tính tâm chính xác và độ lệch của điểm ngắm so
với tâm đó theo hai trục ngang/dọc.

Thiết kế để ổn định khi ảnh thu được to/nhỏ/mờ khác với ảnh mẫu lúc huấn luyện:
- Ngưỡng tách thanh đen dùng Otsu (tự thích nghi theo độ sáng của từng ảnh, không hard
  code một mức sáng cố định) trên chính vùng ảnh quanh khung YOLO.
- Trước khi tách màu, có một bước đóng hình thái học nhỏ để nối lại các mảnh thanh đen
  bị ảnh mờ làm đứt đoạn.
- Hướng thanh được xác định bằng PCA (trục chính của khối điểm tối) nên không phụ thuộc
  ảnh có bị nghiêng nhẹ hay không.
- Mọi ngưỡng kích thước đều tính theo TỶ LỆ so với vùng ảnh hoặc so với chính bề dày
  thanh đen tìm được, không dùng số điểm ảnh cố định, nên không phụ thuộc khoảng cách
  chụp hay độ phân giải camera.
- Nếu không xác thực được hình học (ảnh quá mờ, thiếu sáng, bị che...), `analyze_target`
  trả về None để nơi gọi (core/worker.py) GIỮ NGUYÊN kết quả TRÚNG thô từ YOLO, không
  biến một phát trúng thật thành trượt chỉ vì bước làm rõ chi tiết bị lỗi — xem thêm ghi
  chú trong docstring của hàm.
"""

import logging

import cv2
import numpy as np

logger = logging.getLogger(__name__)

DEFAULT_PARAMS = {
    # Nới rộng khung YOLO ra mỗi phía theo tỷ lệ kích thước khung, vì khung AI hay bó sát
    # hoặc lệch nhẹ so với vật thể thật.
    "roi_pad_ratio": 0.30,
    # Thanh đen: bề ngang tối thiểu theo tỷ lệ bề ngang vùng ảnh (ROI), và tỷ lệ dài/dày
    # tối thiểu để không nhầm với bóng tay/tóc/vật nhỏ khác.
    "bar_min_width_ratio": 0.22,
    "bar_min_aspect": 1.8,
    # Thanh đen không được chiếm gần hết chiều cao ROI (tránh nhầm cả nền tối là thanh).
    "bar_max_height_ratio": 0.60,
    # Thanh đen quá mỏng theo điểm ảnh thì coi là không đủ chi tiết để chấm (ảnh quá nhỏ).
    "min_bar_thickness_px": 3,
    # Vành quanh thanh (để xác nhận là giấy trắng/xám): độ sáng so với NGƯỠNG OTSU đã
    # tách thanh đen (tương đối, không phải một mức sáng tuyệt đối — ảnh thiếu sáng vẫn
    # nhận ra giấy trắng miễn còn sáng hơn thanh đen theo đúng tỷ lệ này), và độ bão hòa
    # màu tối đa (0-255, bất biến khi ảnh sáng/tối đều — giấy trắng/xám gần như không
    # màu dù ảnh có tối hơn).
    "ring_value_margin": 1.08,
    "ring_max_saturation": 70,
    # Tỷ lệ điểm ảnh trong vành phải đạt tiêu chuẩn trên mới coi là xác thực được mặt bia.
    "ring_min_ratio": 0.55,
    # Ngưỡng "trúng tâm" theo tỷ lệ bề dày thanh (giống nguyên lý nhánh bia-chi-do).
    "tolerance_ratio": 0.30,
    "min_tolerance_px": 1.5,
}

VERDICT_CENTER = "TRUNG_TAM"
VERDICT_OFF = "LECH"

CENTER_LABEL = "Trúng tâm"


def merge_params(user: dict | None) -> dict:
    params = dict(DEFAULT_PARAMS)
    if isinstance(user, dict):
        for key, value in user.items():
            if key in params and isinstance(value, (int, float)) and not isinstance(value, bool):
                params[key] = value
    return params


def _odd(n: int) -> int:
    n = max(3, int(round(n)))
    return n if n % 2 else n + 1


def _principal_axis(points: np.ndarray):
    """Trục chính (PCA) của một khối điểm. Trả về (tâm, trục dọc theo thanh, trục vuông góc)."""
    pts = points.astype(np.float32)
    if len(pts) < 5:
        return None
    mean = pts.mean(axis=0)
    cov = np.cov((pts - mean).T)
    vals, vecs = np.linalg.eigh(cov)
    axis = vecs[:, int(np.argmax(vals))].astype(np.float32)
    axis /= max(float(np.linalg.norm(axis)), 1e-6)
    if axis[0] < 0:
        axis = -axis
    normal = np.array([-axis[1], axis[0]], dtype=np.float32)
    return mean, axis, normal


def _find_dark_bar(roi_bgr: np.ndarray, p: dict):
    """Tìm thanh ngang màu đen trong vùng ảnh ROI.

    Dùng ngưỡng Otsu (không phải một mức sáng cố định) vì ảnh thu được có thể sáng/tối
    khác nhau nhiều tùy điều kiện chụp; Otsu tự chọn ngưỡng tách hai lớp sáng/tối theo
    chính nội dung của ROI đó.
    """
    h_roi, w_roi = roi_bgr.shape[:2]
    # Dùng kênh V (HSV) thay vì grayscale thường, để cùng thang đo với bước kiểm tra
    # vành trắng quanh thanh (cũng đọc trên kênh V) — tránh lệch nhỏ giữa hai cách tính
    # độ sáng làm ngưỡng tương đối giữa hai bước không khớp nhau.
    val_channel = cv2.cvtColor(roi_bgr, cv2.COLOR_BGR2HSV)[:, :, 2]
    otsu_t, dark = cv2.threshold(val_channel, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)

    # Đóng các khe nhỏ do ảnh mờ làm thanh đen bị đứt đoạn; kernel nhỏ để không dính
    # nhầm các vật tối khác ở gần.
    k = _odd(min(h_roi, w_roi) * 0.02)
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k))
    dark = cv2.morphologyEx(dark, cv2.MORPH_CLOSE, kernel)

    n, labels, stats, centroids = cv2.connectedComponentsWithStats(dark, 8)
    min_width = max(6.0, float(w_roi) * float(p["bar_min_width_ratio"]))
    max_height = max(4.0, float(h_roi) * float(p["bar_max_height_ratio"]))

    candidates = []
    for i in range(1, n):
        x, y, w, h, area = map(int, stats[i])
        if w < min_width or h < 2 or h > max_height:
            continue
        aspect = w / max(float(h), 1.0)
        if aspect < float(p["bar_min_aspect"]):
            continue
        fill = area / max(float(w * h), 1.0)
        if fill < 0.35:  # thanh đặc; loại các khối rời rạc/viền mỏng
            continue
        # Không chấp nhận khối chạm cả 4 biên ROI (nền tối tràn hết khung, không phải
        # một thanh riêng biệt).
        touches_all = x <= 0 and y <= 0 and x + w >= w_roi - 1 and y + h >= h_roi - 1
        if touches_all:
            continue
        score = (w / w_roi) * min(aspect / 4.0, 1.5) * (0.4 + fill)
        candidates.append((score, i, (x, y, w, h), area))

    if not candidates:
        return None

    _, label, bbox, area = max(candidates, key=lambda item: item[0])
    mask = (labels == label).astype(np.uint8) * 255
    return {"bbox": bbox, "area": int(area), "mask": mask, "gray_threshold": float(otsu_t)}


def _verify_white_ring(
    roi_bgr: np.ndarray, bar_mask: np.ndarray, thickness: float, gray_threshold: float, p: dict
) -> float:
    """Tỷ lệ điểm ảnh sáng/ít màu trong vành ngay quanh thanh đen (xác nhận giấy trắng/xám).

    Độ sáng được so TƯƠNG ĐỐI với ngưỡng Otsu đã tách thanh đen (`gray_threshold`), không
    phải một mức sáng tuyệt đối — nhờ vậy ảnh thiếu sáng/dư sáng vẫn nhận ra giấy trắng
    miễn nó còn sáng hơn thanh đen theo đúng tỷ lệ kỳ vọng. Độ bão hòa màu giữ nguyên
    ngưỡng tuyệt đối vì không đổi khi ảnh sáng/tối đều (scale cả 3 kênh màu).

    Trả về tỷ lệ đạt chuẩn (0..1); nơi gọi so với `ring_min_ratio` để quyết định có xác
    thực được mặt bia hay không.
    """
    ring_w = _odd(max(2.0, thickness * 0.8))
    k_out = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * ring_w + 1, 2 * ring_w + 1))
    k_in = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
    ring = cv2.dilate(bar_mask, k_out) & ~cv2.dilate(bar_mask, k_in)
    if int(np.count_nonzero(ring)) < 20:
        return 0.0

    hsv = cv2.cvtColor(roi_bgr, cv2.COLOR_BGR2HSV)
    sat = hsv[:, :, 1]
    val = hsv[:, :, 2]
    value_floor = gray_threshold * float(p["ring_value_margin"])
    ok = (val[ring > 0] >= value_floor) & (sat[ring > 0] <= int(p["ring_max_saturation"]))
    return float(np.count_nonzero(ok)) / float(ok.size)


def analyze_target(img_bgr: np.ndarray, box, params: dict | None = None):
    """Xác thực hình học + định vị tâm chính xác trong khung YOLO đã xác nhận trúng.

    Tham số:
        img_bgr: ảnh gốc đầy đủ (không phải ảnh đã cắt).
        box: khung YOLO (x1, y1, x2, y2) theo tọa độ ảnh gốc, điểm ngắm đã được xác
             nhận nằm trong khung này (xem utils/processing.py: check_object_center).
        params: override một phần DEFAULT_PARAMS, thường lấy từ config.json.

    Trả về:
        dict với "center" (tọa độ TUYỆT ĐỐI, trung điểm thanh đen), "unit_px" (bề dày
        thanh, dùng để chuẩn hóa độ lệch), "bbox" (khung thanh đen, tọa độ tuyệt đối),
        "quality" (0..1, mức tin cậy xác thực) — hoặc None nếu KHÔNG xác thực được hình
        học (ảnh mờ/thiếu sáng/bị che...).

        Khi trả về None, nơi gọi KHÔNG được coi đây là trượt: điểm ngắm đã được YOLO +
        check_object_center xác nhận nằm trong khung vật thể rồi, bước này chỉ làm rõ
        thêm chi tiết. Không có chi tiết thì giữ nguyên kết quả TRÚNG ở mức thô (không có
        số liệu độ lệch), thay vì hạ xuống trượt — một kết quả trúng đã xác nhận không
        nên biến mất chỉ vì ảnh mờ khiến bước đo chi tiết thất bại.
    """
    if img_bgr is None or img_bgr.size == 0 or not box:
        return None
    p = merge_params(params)

    h_img, w_img = img_bgr.shape[:2]
    x1, y1, x2, y2 = (int(v) for v in box)
    bw, bh = max(1, x2 - x1), max(1, y2 - y1)
    pad_x, pad_y = int(bw * p["roi_pad_ratio"]), int(bh * p["roi_pad_ratio"])
    rx1 = max(0, x1 - pad_x)
    ry1 = max(0, y1 - pad_y)
    rx2 = min(w_img, x2 + pad_x)
    ry2 = min(h_img, y2 + pad_y)
    if rx2 - rx1 < 8 or ry2 - ry1 < 8:
        logger.debug("Vùng ROI quanh khung YOLO quá nhỏ để xác thực hình học.")
        return None

    roi = img_bgr[ry1:ry2, rx1:rx2]

    bar = _find_dark_bar(roi, p)
    if bar is None:
        logger.debug("Không tìm thấy thanh ngang màu đen trong vùng vật thể.")
        return None

    bx, by, bbw, bbh = bar["bbox"]
    ys, xs = np.nonzero(bar["mask"])
    pts = np.column_stack((xs, ys)).astype(np.float32)
    basis = _principal_axis(pts)
    if basis is None:
        return None
    center_roi, axis, normal = basis

    rel = pts - center_roi
    thickness = float(np.percentile(np.abs(rel @ normal), 98) * 2.0 + 1.0)
    length = float(np.percentile(np.abs(rel @ axis), 98) * 2.0 + 1.0)
    if thickness < float(p["min_bar_thickness_px"]):
        logger.debug("Thanh đen quá mỏng (%.1fpx) để tin cậy.", thickness)
        return None

    ring_ratio = _verify_white_ring(roi, bar["mask"], thickness, bar["gray_threshold"], p)
    if ring_ratio < float(p["ring_min_ratio"]):
        logger.debug(
            "Không xác thực được mặt bia trắng/xám quanh thanh đen (tỷ lệ đạt %.2f).",
            ring_ratio,
        )
        return None

    center_abs = (float(center_roi[0] + rx1), float(center_roi[1] + ry1))
    fill = bar["area"] / max(float(bbw * bbh), 1.0)
    quality = float(min(1.0, 0.5 * ring_ratio + 0.3 * min(fill / 0.6, 1.0) + 0.2 * min(length / max(thickness, 1.0) / 3.0, 1.0)))

    return {
        "center": center_abs,
        "unit_px": thickness,
        "length_px": length,
        "bbox": (bx + rx1, by + ry1, bbw, bbh),
        "axis": axis,
        "down": normal,
        "ring_ratio": ring_ratio,
        "quality": quality,
    }


def evaluate_offset(analysis: dict, aim_point, params: dict | None = None) -> dict:
    """So điểm ngắm với tâm (trung điểm thanh đen) đã xác thực, trả về độ lệch 2 trục.

    Chỉ gọi hàm này khi `analyze_target` đã trả về khác None. Theo cùng nguyên lý với
    nhánh `bia-chi-do`: trục ngang dương = lệch phải, trục dọc dương = lệch thấp; đơn vị
    là bội số bề dày thanh đen nên không phụ thuộc khoảng cách/kích thước trong khung
    hình.
    """
    p = merge_params(params)
    cx, cy = analysis["center"]
    unit = max(analysis["unit_px"], 1e-6)
    ax, ay = float(aim_point[0]), float(aim_point[1])

    dx = (ax - cx) / unit
    dy = (ay - cy) / unit
    tol = max(float(p["tolerance_ratio"]), float(p["min_tolerance_px"]) / unit)

    horizontal = None
    if dx < -tol:
        horizontal = "trai"
    elif dx > tol:
        horizontal = "phai"
    vertical = None
    if dy < -tol:
        vertical = "cao"
    elif dy > tol:
        vertical = "thap"

    if horizontal is None and vertical is None:
        verdict, label = VERDICT_CENTER, CENTER_LABEL
    else:
        names = {"trai": "trái", "phai": "phải", "cao": "cao", "thap": "thấp"}
        parts = [names[x] for x in (horizontal, vertical) if x]
        verdict, label = VERDICT_OFF, "Lệch " + ", ".join(parts)

    return {
        "verdict": verdict,
        "label": label,
        "horizontal": horizontal,
        "vertical": vertical,
        "dx": float(dx),
        "dy": float(dy),
        "tolerance": float(tol),
        "unit_px": float(unit),
    }


def offset_text(result: dict) -> str:
    """Mô tả độ lệch theo phần trăm bề dày thanh đen, dùng để hiển thị trên giao diện."""
    dx, dy = result.get("dx"), result.get("dy")
    if dx is None or dy is None:
        return "--"
    fx, fy = dx * 100, dy * 100
    horiz = "phải" if fx > 0 else "trái"
    vert = "thấp" if fy > 0 else "cao"
    return f"{horiz} {abs(fx):.0f}% · {vert} {abs(fy):.0f}%"


def draw_analysis(img_bgr: np.ndarray, analysis: dict | None, aim_point=None) -> np.ndarray:
    """Vẽ nhẹ kết quả xác thực hình học lên ảnh để debug/hiển thị: khung thanh đen + tâm."""
    out = img_bgr.copy()
    if analysis is not None:
        x, y, w, h = (int(v) for v in analysis["bbox"])
        cv2.rectangle(out, (x, y), (x + w, y + h), (210, 205, 90), 1, cv2.LINE_AA)
        cx, cy = analysis["center"]
        cv2.drawMarker(
            out, (int(round(cx)), int(round(cy))), (255, 200, 0),
            markerType=cv2.MARKER_CROSS, markerSize=10, thickness=1, line_type=cv2.LINE_AA,
        )
    if aim_point is not None:
        ax, ay = int(round(aim_point[0])), int(round(aim_point[1]))
        cv2.circle(out, (ax, ay), 4, (0, 255, 0), -1, cv2.LINE_AA)
    return out
