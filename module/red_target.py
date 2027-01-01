# module/red_target.py
"""Nhận diện bia chỉ đỏ (thanh chữ nhật + tam giác phía dưới) trên mặt bia trắng.

Không dùng AI/YOLO: bia là hình học đơn giản, một màu nên dùng xử lý ảnh cổ điển,
không phụ thuộc kích thước hay tỷ lệ các khối hình:

1. Lọc màu đỏ -> các cụm đỏ.
2. Với mỗi cụm, tìm hướng sao cho hình có dạng "khối thanh có bề rộng không đổi" rồi
   "đuôi tam giác có bề rộng tăng đều từ 0" (mặt cắt bề rộng theo từng hàng điểm ảnh).
   Cách này không cần biết thanh dài/ngắn bao nhiêu hay tam giác to/nhỏ ra sao và vẫn đúng
   khi bia bị xoay/nghiêng.
3. TÂM = đỉnh tam giác chạm cạnh dưới của thanh:
   hoành độ lấy theo trục tam giác, tung độ lấy theo cạnh dưới của thanh.
4. Mặt bia trắng: vùng liền kề quanh khối đỏ có cùng màu với giấy bia (so sánh trong
   không gian Lab, tự thích nghi với ánh sáng).
5. Mọi độ lệch được chuẩn hóa theo BỀ DÀY THANH (đơn vị u) nên không phụ thuộc bia
   to/nhỏ trong ảnh hay khoảng cách bắn.
"""

import logging
import math

import cv2
import numpy as np

logger = logging.getLogger(__name__)

DEFAULT_PARAMS = {
    # Lọc màu đỏ (HSV, OpenCV: H 0-179)
    "hue_low": 25,
    "hue_high": 170,
    "sat_min": 28,
    "val_min": 45,
    # Ngưỡng "trúng tâm" theo tỷ lệ bề dày thanh (0.25 = 1/4 bề dày thanh mỗi trục)
    "tolerance_ratio": 0.30,
    # Ngưỡng tối thiểu theo điểm ảnh để tránh quá nhạy khi bia quá nhỏ trong ảnh
    "min_tolerance_px": 1.5,
    # Bề dày thanh nhỏ hơn mức này (điểm ảnh) thì coi là không đủ chi tiết để chấm
    "min_bar_thickness_px": 5,
    # (Tùy chọn) kích thước thực để hiển thị độ lệch theo cm: bề dày thanh đỏ (cm)
    "bar_thickness_cm": 0,
    # Mặt bia trắng: độ lệch màu Lab tối đa so với màu giấy bia, và dự phòng khi không tách được
    "board_color_delta": 30,
    "board_fallback_margin": 0.35,
    # Ngưỡng hình học tương đối, không phụ thuộc độ phân giải.
    "bar_min_width_ratio": 0.25,
    "bar_min_aspect": 3.5,
    "triangle_center_tolerance": 0.18,

}


def merge_params(user: dict | None) -> dict:
    params = dict(DEFAULT_PARAMS)
    if isinstance(user, dict):
        for key, value in user.items():
            if key in params and isinstance(value, (int, float)) and not isinstance(value, bool):
                params[key] = value
    return params


# ----------------------------------------------------------------------
# 1. PHÂN ĐOẠN MÀU ĐỎ VÀ NHẬN DIỆN HAI THÀNH PHẦN ĐỘC LẬP
# ----------------------------------------------------------------------
def _odd(n: int) -> int:
    n = max(3, int(n))
    return n if n % 2 else n + 1


def red_mask(img_bgr: np.ndarray, p: dict) -> np.ndarray:
    """Tách màu đỏ/hồng nhạt của bản in qua webcam.

    Dùng dải Hue rộng hơn bản cũ vì webcam làm đỏ chuyển sang hồng và lệch Hue.
    Không yêu cầu thanh ngang và tam giác phải liên thông.
    """
    hsv = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2HSV)
    h, s, v = cv2.split(hsv)
    mask = (
        ((h <= int(p["hue_low"])) | (h >= int(p["hue_high"])))
        & (s >= int(p["sat_min"]))
        & (v >= int(p["val_min"]))
    ).astype(np.uint8) * 255

    # Chỉ đóng các khe nhiễu rất nhỏ; không dùng dilation lớn làm dính tay/áo.
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
    return cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel)


def _component_records(mask: np.ndarray, min_area: int = 25):
    n, labels, stats, centroids = cv2.connectedComponentsWithStats(mask, 8)
    out = []
    for i in range(1, n):
        x, y, w, h, area = map(int, stats[i])
        if area < min_area or w < 2 or h < 2:
            continue
        out.append({
            "label": i, "bbox": (x, y, w, h), "area": area,
            "centroid": centroids[i].astype(np.float32),
            "mask": (labels == i).astype(np.uint8) * 255,
        })
    return out


def _principal_axis(points: np.ndarray):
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


def _find_bar(components, image_shape, p):
    h_img, w_img = image_shape[:2]
    candidates = []
    min_width = max(18.0, float(w_img) * float(p["bar_min_width_ratio"]))
    for comp in components:
        x, y, w, h = comp["bbox"]
        aspect = w / max(float(h), 1.0)
        if w < min_width or aspect < float(p["bar_min_aspect"]):
            continue
        if h < max(4, int(p["min_bar_thickness_px"])) or h > 0.16 * w:
            continue
        if comp["area"] < 0.10 * w * h:
            continue
        if y < 0.05 * h_img or y > 0.88 * h_img:
            continue
        # Thanh đỏ thường là thành phần dài nhất có tỷ lệ hình chữ nhật cao.
        fill = comp["area"] / max(float(w * h), 1.0)
        score = (w / w_img) * min(aspect / 8.0, 1.5) * (0.5 + fill)
        candidates.append((score, comp))
    return max(candidates, key=lambda item: item[0])[1] if candidates else None


def _find_triangle(components, bar, axis, normal, p):
    bx, by, bw, bh = bar["bbox"]
    bar_center = bar["centroid"]
    bar_len = float(bw)
    tol_u = float(p["triangle_center_tolerance"]) * bar_len
    candidates = []

    for comp in components:
        if comp is bar:
            continue
        x, y, w, h = comp["bbox"]
        if w > 0.42 * bar_len or h > 0.35 * bar_len:
            continue
        if w < max(5, 0.035 * bar_len) or h < max(4, 0.025 * bar_len):
            continue
        ratio = w / max(float(h), 1.0)
        if not 0.42 <= ratio <= 2.2:
            continue

        delta = comp["centroid"] - bar_center
        along = float(np.dot(delta, axis))
        down = float(np.dot(delta, normal))
        if abs(along) > tol_u:
            continue
        # Tam giác nằm dưới thanh; cho phép một khe trắng nhỏ giữa hai hình.
        if down < -0.02 * bar_len or down > 0.30 * bar_len:
            continue

        fill = comp["area"] / max(float(w * h), 1.0)
        center_score = abs(along) / max(tol_u, 1.0)
        vertical_score = abs(down - (0.5 * bh + 0.08 * bar_len)) / max(0.20 * bar_len, 1.0)
        score = 2.0 * center_score + vertical_score + abs(0.65 - fill)
        candidates.append((score, comp))

    return min(candidates, key=lambda item: item[0])[1] if candidates else None


def _triangle_apex(triangle_mask: np.ndarray, axis: np.ndarray, down: np.ndarray):
    """Ước lượng đỉnh hình học của tam giác, kể cả khi pixel ở chóp bị nhạt/mất.

    Webcam thường làm các pixel sát đầu chóp hòa với nền trắng. Vì vậy không lấy
    pixel đỏ cao nhất làm tâm ngay. Ta fit hai cạnh xiên của tam giác rồi lấy giao
    điểm của hai đường thẳng; nếu fit không đủ tin cậy thì dùng đỉnh mask làm dự phòng.
    """
    ys, xs = np.nonzero(triangle_mask)
    if len(xs) < 12:
        return None

    pts = np.column_stack((xs, ys)).astype(np.float64)
    origin = pts.mean(axis=0)
    u = (pts - origin) @ axis.astype(np.float64)
    v = (pts - origin) @ down.astype(np.float64)

    v_min, v_max = np.percentile(v, [1.0, 99.0])
    height = float(v_max - v_min)
    if height < 5.0:
        return None

    # Fallback: cực trị trên mask. Luôn có nếu component đủ lớn.
    top_band = max(1.0, 0.06 * height)
    top_sel = v <= (v_min + top_band)
    fallback_u = float(np.median(u[top_sel])) if np.any(top_sel) else float(u[np.argmin(v)])
    fallback = origin + axis * fallback_u + down * v_min

    # Lấy biên trái/phải theo từng lát ngang trong phần thân tam giác.
    # Bỏ 12% đầu và 12% đáy để tránh chóp cụt, chân tam giác và nhiễu.
    step = max(1.0, height / 40.0)
    bins = np.arange(v_min + 0.12 * height, v_max - 0.12 * height, step)
    left_edge, right_edge = [], []

    for lo in bins:
        sel = (v >= lo) & (v < lo + step)
        if int(np.count_nonzero(sel)) < 3:
            continue
        vv = float(np.mean(v[sel]))
        left_edge.append((vv, float(np.percentile(u[sel], 10))))
        right_edge.append((vv, float(np.percentile(u[sel], 90))))

    if len(left_edge) < 8:
        return fallback.astype(np.float32)

    left = np.asarray(left_edge, dtype=np.float64)
    right = np.asarray(right_edge, dtype=np.float64)

    try:
        m_left, b_left = np.polyfit(left[:, 0], left[:, 1], 1)
        m_right, b_right = np.polyfit(right[:, 0], right[:, 1], 1)
    except (ValueError, np.linalg.LinAlgError):
        return fallback.astype(np.float32)

    # Hai cạnh phải chụm về phía đỉnh; đường song song hoặc phân kỳ là không hợp lệ.
    denom = m_left - m_right
    if denom >= -0.12 or abs(denom) < 1e-6:
        return fallback.astype(np.float32)

    v_apex = (b_right - b_left) / denom
    u_apex = m_left * v_apex + b_left

    # Chỉ chấp nhận giao điểm ở gần đầu trên của tam giác, không cho phép ngoại suy xa.
    if not (v_min - 0.38 * height <= v_apex <= v_min + 0.12 * height):
        return fallback.astype(np.float32)

    # Đỉnh phải nằm gần trục giữa của tam giác.
    if abs(u_apex) > 0.28 * max(float(np.ptp(u)), 1.0):
        return fallback.astype(np.float32)

    apex = origin + axis * u_apex + down * v_apex
    return apex.astype(np.float32)


def _triangle_outline(triangle_mask: np.ndarray):
    """Đường bao đa giác gọn của tam giác để hiển thị debug nhẹ."""
    contours, _ = cv2.findContours(triangle_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return None
    contour = max(contours, key=cv2.contourArea)
    perimeter = cv2.arcLength(contour, True)
    approx = cv2.approxPolyDP(contour, max(1.0, 0.018 * perimeter), True)
    if len(approx) < 3:
        approx = cv2.approxPolyDP(contour, max(0.5, 0.008 * perimeter), True)
    return approx.reshape(-1, 2).astype(np.int32)



def _refine_triangle_mask(img_bgr: np.ndarray, bar: dict, tri: dict,
                          axis: np.ndarray, down: np.ndarray) -> np.ndarray:
    """Phục hồi toàn bộ vùng mực tam giác bằng màu tham chiếu lấy từ thanh đỏ.

    Mask HSV ban đầu thường chỉ giữ lõi hồng của tam giác và bỏ mất viền/đầu chóp
    do màu nhạt, nén webcam hoặc bóng. Hàm này chỉ tìm trong ROI hình học hẹp
    ngay dưới thanh, nên màu nền/da tay ít có cơ hội lọt vào.
    """
    h_img, w_img = img_bgr.shape[:2]
    bx, by, bw, bh = bar["bbox"]
    bar_points_y, bar_points_x = np.nonzero(bar["mask"])
    if len(bar_points_x) < 20:
        return tri["mask"]

    bar_points = np.column_stack((bar_points_x, bar_points_y)).astype(np.float32)
    bar_center = bar["centroid"].astype(np.float32)
    bar_v = (bar_points - bar_center) @ down
    v_bar_bottom = float(np.percentile(bar_v, 99.0))
    bar_len = float(bw)

    # Mẫu màu lấy ở lõi thanh ngang, tránh viền in đậm.
    eroded = cv2.erode(
        bar["mask"],
        cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3)),
        iterations=1,
    )
    sample_y, sample_x = np.nonzero(eroded)
    if len(sample_x) < 12:
        sample_y, sample_x = np.nonzero(bar["mask"])
    if len(sample_x) < 12:
        return tri["mask"]

    lab = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2LAB)
    samples = lab[sample_y, sample_x].astype(np.float32)
    ref = np.median(samples, axis=0)
    ref_a = float(ref[1])

    # Tạo ROI xoay theo trục thanh, bao trùm vùng tam giác kể cả khi có khe trắng.
    u_limit = 0.24 * bar_len
    v_min = v_bar_bottom + 0.030 * bar_len
    v_max = v_bar_bottom + 0.34 * bar_len
    corners = np.array([
        bar_center + axis * u + down * v
        for u, v in [(-u_limit, v_min), (u_limit, v_min),
                     (u_limit, v_max), (-u_limit, v_max)]
    ], dtype=np.float32)
    x0 = max(0, int(np.floor(corners[:, 0].min())) - 2)
    y0 = max(0, int(np.floor(corners[:, 1].min())) - 2)
    x1 = min(w_img, int(np.ceil(corners[:, 0].max())) + 3)
    y1 = min(h_img, int(np.ceil(corners[:, 1].max())) + 3)
    if x1 <= x0 or y1 <= y0:
        return tri["mask"]

    yy, xx = np.mgrid[y0:y1, x0:x1]
    coords = np.stack((xx, yy), axis=-1).astype(np.float32)
    rel = coords - bar_center
    u = rel @ axis
    v = rel @ down
    roi = (
        (np.abs(u) <= u_limit)
        & (v >= v_min)
        & (v <= v_max)
    )

    crop_lab = lab[y0:y1, x0:x1].astype(np.float32)
    delta = np.linalg.norm(crop_lab - ref.reshape(1, 1, 3), axis=2)
    # Lab b channel is retained as a weak guard against grey/white background.
    a_channel = crop_lab[:, :, 1]
    color_match = (delta <= 52.0) & (a_channel >= max(132.0, ref_a - 30.0))

    # Hue path is a fallback for saturated red pixels whose brightness differs
    # from the bar's median; the ROI keeps this local to the expected triangle.
    hsv = cv2.cvtColor(img_bgr[y0:y1, x0:x1], cv2.COLOR_BGR2HSV)
    hh, ss, vv = cv2.split(hsv)
    red_hue = ((hh <= 25) | (hh >= 170)) & (ss >= 18) & (vv >= 35)
    local = ((color_match | red_hue) & roi).astype(np.uint8) * 255

    # Close small holes/gaps in the printed ink; keep kernel modest to avoid
    # moving the apex or merging the triangle with unrelated objects.
    k = max(3, int(round(bar_len * 0.018)))
    if k % 2 == 0:
        k += 1
    k = min(k, 9)
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k))
    local = cv2.morphologyEx(local, cv2.MORPH_CLOSE, kernel, iterations=1)

    contours, _ = cv2.findContours(local, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    candidates = []
    expected_u = 0.0
    for contour in contours:
        area = float(cv2.contourArea(contour))
        if area < max(18.0, 0.00025 * bar_len * bar_len):
            continue
        rx, ry, rw, rh = cv2.boundingRect(contour)
        if rw < 0.035 * bar_len or rh < 0.025 * bar_len:
            continue
        if rw > 0.42 * bar_len or rh > 0.35 * bar_len:
            continue
        if rw / max(float(rh), 1.0) < 0.42 or rw / max(float(rh), 1.0) > 2.2:
            continue
        moments = cv2.moments(contour)
        if abs(moments["m00"]) < 1e-6:
            continue
        cx = x0 + moments["m10"] / moments["m00"]
        cy = y0 + moments["m01"] / moments["m00"]
        du = float(np.dot(np.array([cx, cy]) - bar_center, axis))
        dv = float(np.dot(np.array([cx, cy]) - bar_center, down))
        if abs(du) > 0.18 * bar_len:
            continue
        if not (v_bar_bottom - 0.02 * bar_len <= dv <= v_bar_bottom + 0.30 * bar_len):
            continue
        # Prefer a substantial, centered triangular component, not isolated speckles.
        score = area - abs(du) * bar_len * 0.015
        candidates.append((score, contour))

    if not candidates:
        return tri["mask"]

    contour = max(candidates, key=lambda item: item[0])[1]
    filled = np.zeros((h_img, w_img), dtype=np.uint8)
    shifted = contour.copy()
    shifted[:, 0, 0] += x0
    shifted[:, 0, 1] += y0
    cv2.drawContours(filled, [shifted], -1, 255, thickness=cv2.FILLED)

    # Keep the refined mask only when it meaningfully expands the original
    # detected component and remains spatially close to it.
    old_area = max(int(np.count_nonzero(tri["mask"])), 1)
    new_area = int(np.count_nonzero(filled))
    if new_area < old_area * 1.10 or new_area > old_area * 8.0:
        return tri["mask"]
    return filled



def _triangle_outline_geometry(triangle_mask: np.ndarray, axis: np.ndarray,
                               down: np.ndarray, apex: np.ndarray):
    """Tạo viền tam giác hình học: đỉnh fit + hai đầu đáy, không bám contour răng cưa."""
    ys, xs = np.nonzero(triangle_mask)
    if len(xs) < 8:
        return None
    pts = np.column_stack((xs, ys)).astype(np.float32)
    rel = pts - apex.reshape(1, 2)
    u = rel @ axis
    v = rel @ down
    v_base = float(np.percentile(v, 97))
    height = max(float(np.percentile(v, 97) - np.percentile(v, 3)), 1.0)
    band = max(1.0, 0.07 * height)
    base = u[v >= v_base - band]
    if len(base) < 3:
        base = u[v >= np.percentile(v, 85)]
    if len(base) < 2:
        return None
    left_u, right_u = np.percentile(base, [5, 95])
    left = apex + axis * float(left_u) + down * v_base
    right = apex + axis * float(right_u) + down * v_base
    poly = np.vstack([apex, right, left])
    return np.round(poly).astype(np.int32)




def _find_fragmented_bar_target(img_bgr: np.ndarray, p: dict):
    """Fallback bổ sung cho bia tròn khi vòng tròn nối liền với thanh ngang.

    Giữ nguyên bộ nhận diện chính. Fallback dùng phép mở hình thái theo phương
    ngang để tách thanh khỏi vòng tròn, sau đó xác nhận mảng tam giác ở một
    trong hai phía của thanh. Tâm được neo tại giữa thanh và mép thanh hướng
    về tam giác, tránh lấy tâm vòng tròn hoặc tâm vùng đỏ tổng thể.
    """
    h_img, w_img = img_bgr.shape[:2]
    hsv = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2HSV)
    hh, ss, vv = cv2.split(hsv)

    # Ngưỡng mềm cho mực đỏ nâu/đỏ nhạt trong ánh sáng yếu. Điều kiện hue
    # vẫn bắt buộc để tránh gom nền xanh/xám vào vùng đỏ.
    red = (((hh <= 24) | (hh >= 165)) & (ss >= 14) & (vv >= 28)).astype(np.uint8) * 255
    red = cv2.morphologyEx(red, cv2.MORPH_CLOSE,
                           cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3)))

    # Thử nhiều chiều dài kernel vì zoom/khoảng cách làm kích thước bia đổi.
    line_candidates = []
    base = max(15, int(round(min(h_img, w_img) * 0.075)))
    for factor in (1.0, 1.35, 1.7):
        kx = max(11, int(round(base * factor)))
        if kx % 2 == 0:
            kx += 1
        kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (kx, 3))
        opened = cv2.morphologyEx(red, cv2.MORPH_OPEN, kernel)
        # Ghép các đoạn thanh bị mất pixel, nhưng không nối theo chiều dọc.
        close_w = max(5, int(round(kx * 0.45)))
        if close_w % 2 == 0:
            close_w += 1
        opened = cv2.morphologyEx(
            opened, cv2.MORPH_CLOSE,
            cv2.getStructuringElement(cv2.MORPH_RECT, (close_w, 3)))
        n, labels, stats, centers = cv2.connectedComponentsWithStats(opened, 8)
        for i in range(1, n):
            x, y, bw, bh, area = map(int, stats[i])
            if bw < max(24, int(w_img * 0.12)) or bh < 2:
                continue
            aspect = bw / max(float(bh), 1.0)
            if aspect < 5.0 or bh > 0.18 * bw:
                continue
            if area < max(12, 0.18 * bw * bh):
                continue
            line_candidates.append((bw * min(aspect, 20.0), labels == i, (x, y, bw, bh)))

    if not line_candidates:
        return None

    # Dùng ứng viên thanh dài, mảnh nhất; vòng tròn thường không vượt qua
    # điều kiện aspect ratio sau phép mở ngang.
    for _, line_component, bbox in sorted(line_candidates, key=lambda z: z[0], reverse=True):
        ys, xs = np.nonzero(line_component)
        if len(xs) < 10:
            continue
        pts = np.column_stack((xs, ys)).astype(np.float32)
        mean = pts.mean(axis=0)
        cov = np.cov((pts - mean).T)
        vals, vecs = np.linalg.eigh(cov)
        axis = vecs[:, int(np.argmax(vals))].astype(np.float32)
        axis /= max(float(np.linalg.norm(axis)), 1e-6)
        if axis[0] < 0:
            axis = -axis
        normal = np.array([-axis[1], axis[0]], dtype=np.float32)
        u_line = (pts - mean) @ axis
        v_line = (pts - mean) @ normal
        length = float(np.percentile(u_line, 98) - np.percentile(u_line, 2))
        thickness = float(np.percentile(v_line, 98) - np.percentile(v_line, 2) + 1.0)
        if length < max(25.0, 0.12 * w_img) or thickness < 2.0:
            continue
        if not (0.08 * h_img <= float(mean[1]) <= 0.90 * h_img):
            continue

        # Xác nhận tam giác ở một trong hai phía của thanh. Chỉ xét vùng
        # giữa thanh, tránh viền tròn ở hai đầu và các vật thể ngoài bia.
        best = None
        for down in (normal, -normal):
            rel = np.stack(np.meshgrid(np.arange(w_img), np.arange(h_img)), axis=-1).astype(np.float32) - mean
            u = rel @ axis
            v = rel @ down
            edge = float(np.percentile((pts - mean) @ down, 98))
            roi = (np.abs(u) <= 0.23 * length) & (v >= edge + 0.015 * length) & (v <= edge + 0.34 * length)
            local = ((red > 0) & roi).astype(np.uint8) * 255
            # Nối các khe mực nhỏ bên trong tam giác; kernel tỷ lệ theo bia.
            kk = max(3, min(9, int(round(length * 0.018))))
            if kk % 2 == 0:
                kk += 1
            local = cv2.morphologyEx(local, cv2.MORPH_CLOSE,
                                     cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (kk, kk)))
            n2, lab2, st2, cen2 = cv2.connectedComponentsWithStats(local, 8)
            for j in range(1, n2):
                tx, ty, tw, th, area = map(int, st2[j])
                if area < max(10, 0.00012 * length * length):
                    continue
                if tw < 0.035 * length or th < 0.025 * length:
                    continue
                if tw > 0.48 * length or th > 0.34 * length:
                    continue
                fill = area / max(float(tw * th), 1.0)
                if fill < 0.18:
                    continue
                # Xác nhận hình tam giác: càng xa thanh, bề rộng vùng đỏ
                # phải tăng dần. Điều này loại các đốm đỏ/viền giấy ở nền.
                tri_ys, tri_xs = np.nonzero(lab2 == j)
                tri_pts_check = np.column_stack((tri_xs, tri_ys)).astype(np.float32)
                rel_check = tri_pts_check - mean
                vv_check = rel_check @ down
                uu_check = rel_check @ axis
                edges = np.linspace(edge + 0.025 * length, edge + 0.30 * length, 7)
                widths, levels = [], []
                for lo, hi in zip(edges[:-1], edges[1:]):
                    sel = (vv_check >= lo) & (vv_check < hi)
                    if np.count_nonzero(sel) >= 3:
                        widths.append(float(np.percentile(uu_check[sel], 90) - np.percentile(uu_check[sel], 10)))
                        levels.append((lo + hi) * 0.5)
                if len(widths) < 4:
                    continue
                corr = float(np.corrcoef(np.asarray(levels), np.asarray(widths))[0, 1])
                if not np.isfinite(corr) or corr < 0.45:
                    continue
                if widths[-1] < max(3.0, widths[0] * 1.35):
                    continue
                tc = cen2[j].astype(np.float32)
                du = float(np.dot(tc - mean, axis))
                dv = float(np.dot(tc - mean, down))
                if abs(du) > 0.13 * length:
                    continue
                # Tam giác phải mở rộng ra xa thanh: tâm khối nằm cách thanh
                # một khoảng vừa phải, không phải đốm đỏ sát mép.
                if not (edge + 0.035 * length <= dv <= edge + 0.28 * length):
                    continue
                score = (area / max(length * length, 1.0)) + fill * 0.08 - abs(du) / length
                if best is None or score > best[0]:
                    best = (score, down.copy(), (lab2 == j).astype(np.uint8) * 255, edge, thickness, length)

        if best is None:
            continue
        _, down, tri_mask, edge, thickness, length = best
        # Tâm hình học là điểm giữa của mép thanh tiếp giáp tam giác.
        center = (mean + down * edge).astype(np.float32)
        tri_y, tri_x = np.nonzero(tri_mask)
        tri_bbox = (int(tri_x.min()), int(tri_y.min()),
                    int(tri_x.max() - tri_x.min() + 1), int(tri_y.max() - tri_y.min() + 1))
        bar_bbox = tuple(map(int, bbox))
        group_mask = cv2.bitwise_or((line_component.astype(np.uint8) * 255), tri_mask) > 0
        outline = _triangle_outline_geometry(tri_mask, axis, down, center)
        quality = float(min(1.0, 0.45 + 0.30 * np.count_nonzero(tri_mask) / max(tri_bbox[2] * tri_bbox[3], 1)
                            + 0.25 * min(1.0, thickness / max(0.06 * length, 1.0))))
        return {
            "center": center, "thickness": max(thickness, 2.5),
            "bar_length": length,
            "tail_height": float(max(1.0, np.percentile((np.column_stack((tri_x, tri_y)).astype(np.float32) - center) @ down, 98))),
            "tail_base": float(tri_bbox[2]), "down": down.astype(np.float32),
            "axis": axis.astype(np.float32), "quality": quality, "r2": 0.0,
            "group_mask": group_mask, "area": int(np.count_nonzero(group_mask)),
            "bar_bbox": bar_bbox, "triangle_bbox": tri_bbox,
            "triangle_outline": outline,
            "apex": (float(center[0]), float(center[1])),
            "detector": "horizontal_opening_fallback",
        }
    return None

def find_red_target(img_bgr: np.ndarray, params: dict | None = None):
    """Nhận diện thanh ngang và tam giác riêng biệt; tâm là đỉnh tam giác."""
    if img_bgr is None or img_bgr.size == 0:
        return None
    p = merge_params(params)
    mask = red_mask(img_bgr, p)
    components = _component_records(mask, min_area=25)

    bar = _find_bar(components, img_bgr.shape, p)
    if bar is None:
        logger.debug("V8 không tìm thấy thanh ngang liền; thử ghép các đoạn thanh bị đứt.")
        return _find_fragmented_bar_target(img_bgr, p)

    bx, by, bw, bh = bar["bbox"]
    bar_points_y, bar_points_x = np.nonzero(bar["mask"])
    bar_points = np.column_stack((bar_points_x, bar_points_y)).astype(np.float32)
    basis = _principal_axis(bar_points)
    if basis is None:
        return None
    bar_center, axis, normal = basis

    # Xác định phía tam giác bằng cách thử hai pháp tuyến, không giả định ảnh luôn thẳng.
    tri_pos = _find_triangle(components, bar, axis, normal, p)
    tri_neg = _find_triangle(components, bar, axis, -normal, p)
    if tri_pos is None and tri_neg is None:
        logger.debug("V8 không tìm thấy tam giác; thử nhận diện cấu trúc thanh bị phân mảnh.")
        return _find_fragmented_bar_target(img_bgr, p)
    if tri_pos is not None and tri_neg is not None:
        tri = tri_pos if tri_pos["area"] >= tri_neg["area"] else tri_neg
        down = normal if tri is tri_pos else -normal
    elif tri_pos is not None:
        tri, down = tri_pos, normal
    else:
        tri, down = tri_neg, -normal

    refined_mask = _refine_triangle_mask(img_bgr, bar, tri, axis, down)
    if refined_mask is not tri["mask"]:
        tri = dict(tri)
        tri["mask"] = refined_mask
        ys_ref, xs_ref = np.nonzero(refined_mask)
        if len(xs_ref):
            tri["bbox"] = (
                int(xs_ref.min()), int(ys_ref.min()),
                int(xs_ref.max() - xs_ref.min() + 1),
                int(ys_ref.max() - ys_ref.min() + 1),
            )
            tri["area"] = int(len(xs_ref))

    apex_fit = _triangle_apex(tri["mask"], axis, down)
    if apex_fit is None:
        return None

    # Điểm chuẩn hình học: tâm cạnh dưới của thanh ngang.
    # Đỉnh tam giác phải nằm ngay dưới tâm này; cho phép khe trắng nhỏ do in/nhòe.
    rel_bar_for_anchor = bar_points - bar_center
    bar_v_bottom = float(np.percentile(rel_bar_for_anchor @ down, 99.0))
    apex_anchor = bar_center + down * bar_v_bottom
    fit_delta = apex_fit - apex_anchor
    fit_u = float(np.dot(fit_delta, axis))
    fit_v = float(np.dot(fit_delta, down))

    # Chỉ nhận giao điểm hai cạnh nếu nằm gần đúng vùng nối hình học.
    # Nếu mask thiếu cạnh/chóp khiến phép ngoại suy đi quá xa, dùng anchor của thanh.
    max_u = 0.055 * float(bw)
    min_v = -0.004 * float(bw)
    max_v = 0.045 * float(bw)
    if abs(fit_u) <= max_u and min_v <= fit_v <= max_v:
        apex = apex_fit.astype(np.float32)
    else:
        # Chóp thật nằm trên trục giữa thanh; chỉ cho phép khe trắng nhỏ phía dưới.
        safe_v = float(np.clip(fit_v, 0.0, 0.025 * float(bw)))
        apex = (apex_anchor + down * safe_v).astype(np.float32)

    # Bề dày thanh lấy theo hình chiếu vuông góc với trục thanh.
    rel_bar = bar_points - bar_center
    thickness = float(np.percentile(np.abs(rel_bar @ down), 98) * 2.0 + 1.0)
    if thickness < float(p["min_bar_thickness_px"]):
        return None

    group_mask = cv2.bitwise_or(bar["mask"], tri["mask"]) > 0
    area = int(np.count_nonzero(group_mask))
    tri_points_y, tri_points_x = np.nonzero(tri["mask"])
    tri_points = np.column_stack((tri_points_x, tri_points_y)).astype(np.float32)
    tri_proj = (tri_points - apex) @ down
    tail_height = float(max(1.0, np.percentile(tri_proj, 98)))

    # Trả các khóa tương thích với find_board/evaluate_shot/draw_result.
    return {
        "center": apex.astype(np.float32),  # TÂM = đỉnh tam giác thực tế
        "thickness": thickness,
        "bar_length": float(bw),
        "tail_height": tail_height,
        "tail_base": float(tri["bbox"][2]),
        "down": down.astype(np.float32),
        "axis": axis.astype(np.float32),
        "quality": float(min(1.0, (bar["area"] / max(bw * bh, 1)) * 0.55
                              + (tri["area"] / max(tri["bbox"][2] * tri["bbox"][3], 1)) * 0.45)),
        "r2": 0.0,
        "group_mask": group_mask,
        "area": area,
        "bar_bbox": bar["bbox"],
        "triangle_bbox": tri["bbox"],
        "triangle_outline": _triangle_outline_geometry(tri["mask"], axis, down, apex),
        "apex": (float(apex[0]), float(apex[1])),
    }


# ----------------------------------------------------------------------
# 3. MẶT BIA TRẮNG
# ----------------------------------------------------------------------
def find_board(img_bgr: np.ndarray, target: dict, params: dict | None = None):
    """Vùng mặt bia trắng chứa khối đỏ. Trả về (polygon_hull, nguồn, bị_cắt_bởi_khung).

    nguồn: "detected" (tách được theo màu) hoặc "estimated" (ước lượng quanh khối đỏ
    khi mặt bia hòa lẫn với nền).
    """
    p = merge_params(params)
    h, w = img_bgr.shape[:2]
    red = target["group_mask"].astype(np.uint8) * 255
    T = target["thickness"]

    # Màu giấy bia: lấy ở vành quanh khối đỏ
    ring_w = _odd(max(3, int(T * 0.6)))
    k_out = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * ring_w + 1, 2 * ring_w + 1))
    k_in = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    ring = cv2.dilate(red, k_out) & ~cv2.dilate(red, k_in)
    lab = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2Lab).astype(np.float32)
    ring_pix = lab[ring > 0]
    board = None
    reason = "no_ring"
    if len(ring_pix) >= 30:
        ref = np.median(ring_pix, axis=0)
        # vành phải thực sự "đồng màu" (giấy bia); nếu lẫn nhiều màu thì không tin
        spread = np.median(np.linalg.norm(ring_pix - ref, axis=1))
        if spread <= p["board_color_delta"]:
            dist = np.linalg.norm(lab - ref, axis=2)
            same = (dist <= p["board_color_delta"]).astype(np.uint8) * 255
            region = cv2.bitwise_or(same, red)
            region = cv2.morphologyEx(region, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
            n, labels, stats, _ = cv2.connectedComponentsWithStats(region, connectivity=4)
            ys, xs = np.nonzero(ring)
            ids = labels[ys, xs]
            ids = ids[ids > 0]
            if len(ids):
                comp = int(np.bincount(ids).argmax())
                board_mask = (labels == comp).astype(np.uint8) * 255
                contours, _ = cv2.findContours(board_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
                if contours:
                    cnt = max(contours, key=cv2.contourArea)
                    hull = cv2.convexHull(cnt)
                    area = cv2.contourArea(cnt)
                    hull_area = cv2.contourArea(hull)
                    frame_area = float(h * w)
                    red_area = float(target["area"])
                    solidity = area / hull_area if hull_area > 0 else 0
                    if area >= 1.5 * red_area and area < 0.92 * frame_area and solidity >= 0.9:
                        touches = bool(
                            stats[comp, cv2.CC_STAT_LEFT] <= 0
                            or stats[comp, cv2.CC_STAT_TOP] <= 0
                            or stats[comp, cv2.CC_STAT_LEFT] + stats[comp, cv2.CC_STAT_WIDTH] >= w
                            or stats[comp, cv2.CC_STAT_TOP] + stats[comp, cv2.CC_STAT_HEIGHT] >= h
                        )
                        return hull.reshape(-1, 2).astype(np.float32), "detected", touches
                    reason = "board_merged_with_background"
                else:
                    reason = "no_contour"
        else:
            reason = "ring_not_uniform"

    # Dự phòng: hình chữ nhật ước lượng quanh khối đỏ, cùng trục với thanh
    logger.info(f"Không tách được mặt bia trắng ({reason}); dùng vùng ước lượng quanh khối đỏ.")
    u_dir, n_dir = target["axis"], target["down"]
    L, th, tail = target["bar_length"], target["thickness"], target["tail_height"]
    m = p["board_fallback_margin"] * L
    c = target["center"]
    # Tâm là đỉnh tam giác; vùng ước lượng kéo lên qua thanh và xuống qua tam giác.
    u0, u1 = -L / 2 - m, L / 2 + m
    v0, v1 = -th - m, tail + m
    corners = [c + u_dir * a + n_dir * b for a, b in ((u0, v0), (u1, v0), (u1, v1), (u0, v1))]
    return np.array(corners, dtype=np.float32), "estimated", False


# ----------------------------------------------------------------------
# 4. CHẤM KẾT QUẢ
# ----------------------------------------------------------------------
VERDICT_CENTER = "TRUNG_TAM"
VERDICT_OFF = "LECH"
VERDICT_MISS = "TRUOT"

MISS_LABEL = "Trượt"
CENTER_LABEL = "Trúng tâm"


def evaluate_shot(img_bgr: np.ndarray, aim_point, params: dict | None = None) -> dict:
    """Chấm một phát: trả về dict kết quả (không vẽ lên ảnh).

    Quy tắc:
    - Điểm ngắm nằm ngoài mặt bia trắng (hoặc không thấy bia): TRƯỢT.
    - Trong mặt bia: tính độ lệch so với tâm theo hướng của camera
      (trái/phải theo trục ngang, cao/thấp theo trục dọc của ảnh),
      mỗi trục vượt ngưỡng thì báo lệch; không trục nào vượt: TRÚNG TÂM.
    """
    p = merge_params(params)
    h, w = img_bgr.shape[:2]
    ax, ay = (aim_point if aim_point else (w / 2.0, h / 2.0))
    aim = np.array([float(ax), float(ay)])

    result = {
        "verdict": VERDICT_MISS,
        "label": MISS_LABEL,
        "horizontal": None,   # "trai" | "phai" | None
        "vertical": None,     # "cao" | "thap" | None
        "dx": None,
        "dy": None,
        "unit_px": None,
        "tolerance": p["tolerance_ratio"],
        "aim": (float(aim[0]), float(aim[1])),
        "center": None,
        "target_found": False,
        "board_source": None,
        "board": None,
        "target": None,
        "reason": "",
    }

    target = find_red_target(img_bgr, p)
    if target is None:
        result["reason"] = "Không thấy bia đỏ"
        return result

    board, source, cut = find_board(img_bgr, target, p)
    center = target["center"]
    unit = target["thickness"]
    result.update(
        target_found=True,
        board_source=source,
        board=board,
        target=target,
        center=(float(center[0]), float(center[1])),
        unit_px=float(unit),
    )

    inside = cv2.pointPolygonTest(board.reshape(-1, 1, 2), (float(aim[0]), float(aim[1])), False) >= 0
    if not inside:
        result["reason"] = "Điểm ngắm ngoài mặt bia"
        return result

    dx = (aim[0] - center[0]) / unit
    dy = (aim[1] - center[1]) / unit
    tol = max(p["tolerance_ratio"], p["min_tolerance_px"] / unit)
    result.update(dx=float(dx), dy=float(dy), tolerance=float(tol))

    if dx < -tol:
        result["horizontal"] = "trai"
    elif dx > tol:
        result["horizontal"] = "phai"
    if dy < -tol:
        result["vertical"] = "cao"
    elif dy > tol:
        result["vertical"] = "thap"

    if result["horizontal"] is None and result["vertical"] is None:
        result["verdict"] = VERDICT_CENTER
        result["label"] = CENTER_LABEL
    else:
        result["verdict"] = VERDICT_OFF
        names = {"trai": "trái", "phai": "phải", "cao": "cao", "thap": "thấp"}
        parts = [names[x] for x in (result["horizontal"], result["vertical"]) if x]
        result["label"] = "Lệch " + ", ".join(parts)
    return result


def offset_text(result: dict, bar_thickness_cm: float = 0) -> str:
    """Mô tả độ lệch để hiển thị (cm nếu biết kích thước thực của thanh đỏ)."""
    dx, dy = result.get("dx"), result.get("dy")
    if dx is None or dy is None:
        return "--"
    if bar_thickness_cm and bar_thickness_cm > 0:
        fx, fy, suffix, fmt = dx * bar_thickness_cm, dy * bar_thickness_cm, " cm", "{:.1f}"
    else:
        fx, fy, suffix, fmt = dx * 100, dy * 100, "%", "{:.0f}"
    horiz = "phải" if fx > 0 else "trái"
    vert = "thấp" if fy > 0 else "cao"
    return f"{horiz} {fmt.format(abs(fx))}{suffix} · {vert} {fmt.format(abs(fy))}{suffix}"


# ----------------------------------------------------------------------
# 5. VẼ ẢNH KẾT QUẢ
# ----------------------------------------------------------------------
def draw_result(img_bgr: np.ndarray, result: dict) -> np.ndarray:
    """Ảnh kết quả tối giản: viền tam giác nhận diện và một điểm xanh tại tọa độ phát."""
    out = img_bgr.copy()
    h, w = out.shape[:2]
    scale = max(1.0, max(h, w) / 640.0)

    target = result.get("target") or {}
    triangle_outline = target.get("triangle_outline")
    if triangle_outline is not None:
        poly = np.asarray(triangle_outline, dtype=np.int32).reshape(-1, 1, 2)
        if len(poly) >= 3:
            # Viền mảnh, màu cyan nhạt để phân biệt với điểm phát màu xanh lá.
            cv2.polylines(out, [poly], True, (210, 205, 90), max(1, int(round(scale))), cv2.LINE_AA)

    # Chỉ đánh dấu tọa độ tâm ngắm tại thời điểm chụp (điểm phát giả lập).
    aim = result.get("aim")
    if aim is not None:
        ax, ay = int(round(aim[0])), int(round(aim[1]))
        radius = max(2, int(round(3.0 * scale)))
        cv2.circle(out, (ax, ay), radius, (0, 255, 0), -1, cv2.LINE_AA)

    return out

