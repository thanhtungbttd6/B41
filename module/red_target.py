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
    "hue_low": 10,
    "hue_high": 170,
    "sat_min": 60,
    "val_min": 50,
    # Ngưỡng "trúng tâm" theo tỷ lệ bề dày thanh (0.25 = 1/4 bề dày thanh mỗi trục)
    "tolerance_ratio": 0.25,
    # Ngưỡng tối thiểu theo điểm ảnh để tránh quá nhạy khi bia quá nhỏ trong ảnh
    "min_tolerance_px": 1.5,
    # Bề dày thanh nhỏ hơn mức này (điểm ảnh) thì coi là không đủ chi tiết để chấm
    "min_bar_thickness_px": 4,
    # (Tùy chọn) kích thước thực để hiển thị độ lệch theo cm: bề dày thanh đỏ (cm)
    "bar_thickness_cm": 0,
    # Mặt bia trắng: độ lệch màu Lab tối đa so với màu giấy bia, và dự phòng khi không tách được
    "board_color_delta": 30,
    "board_fallback_margin": 0.35,
}


def merge_params(user: dict | None) -> dict:
    params = dict(DEFAULT_PARAMS)
    if isinstance(user, dict):
        for key, value in user.items():
            if key in params and isinstance(value, (int, float)) and not isinstance(value, bool):
                params[key] = value
    return params


# ----------------------------------------------------------------------
# 1. KHỐI ĐỎ
# ----------------------------------------------------------------------
def _odd(n: int) -> int:
    n = max(3, int(n))
    return n if n % 2 else n + 1


def red_mask(img_bgr: np.ndarray, p: dict) -> np.ndarray:
    hsv = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2HSV)
    h, s, v = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    mask = (
        ((h <= p["hue_low"]) | (h >= p["hue_high"]))
        & (s >= p["sat_min"])
        & (v >= p["val_min"])
    ).astype(np.uint8) * 255
    # Chỉ lấp lỗ nhỏ (không "mở" ảnh để khỏi cắt mất đỉnh tam giác khi bia nhỏ trong ảnh);
    # nhiễu lẻ được loại theo diện tích cụm ở bước sau.
    mask = cv2.morphologyEx(
        mask, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
    )
    return mask


# ----------------------------------------------------------------------
# 2. PHÂN TÍCH HÌNH DẠNG: THANH + TAM GIÁC
# ----------------------------------------------------------------------
def _row_profile(u, v, nb):
    """Bề rộng và đường tâm theo từng hàng (mỗi hàng dày 1 điểm ảnh theo trục v)."""
    idx = np.clip(v.astype(np.int64), 0, nb - 1)
    cnt = np.bincount(idx, minlength=nb).astype(np.float64)
    umin = np.full(nb, np.inf)
    umax = np.full(nb, -np.inf)
    np.minimum.at(umin, idx, u)
    np.maximum.at(umax, idx, u)
    width = np.where(cnt > 0, umax - umin + 1.0, 0.0)
    mid = np.where(cnt > 0, (umax + umin) / 2.0, np.nan)
    return width, mid


def _analyze_orientation(pts, c0, theta, sign, p):
    """Thử một hướng (trục u = theta, 'xuống' = sign * pháp tuyến). Trả về dict hoặc None."""
    u_dir = np.array([math.cos(theta), math.sin(theta)])
    n_dir = np.array([-math.sin(theta), math.cos(theta)]) * sign
    rel = pts - c0
    u = rel @ u_dir
    v = rel @ n_dir
    vmin = v.min()
    v0 = v - vmin
    nb = int(math.floor(v0.max())) + 1
    if nb < 8:
        return None
    width, mid = _row_profile(u, v0, nb)

    ref_w = np.percentile(width[width > 0], 92)
    if ref_w < 6:
        return None
    w_s = width
    full = w_s >= 0.82 * ref_w
    first = int(np.argmax(full))
    if not full[first]:
        return None
    # khối thanh = chuỗi hàng liên tục đầu tiên có bề rộng gần cực đại
    end = first
    while end + 1 < nb and full[end + 1]:
        end += 1
    # cho phép "răng cưa" 1-2 hàng do xoay lệch vài phần mười độ
    while end + 3 < nb and (full[end + 2] or full[end + 3]) and w_s[end + 1] >= 0.6 * ref_w:
        end += 1
    bar_rows = end - first + 1
    # thanh phải nằm sát đầu của hình (không có gì phía trên)
    if first > 0.06 * nb + 2:
        return None
    thickness = float(bar_rows)
    if thickness < p["min_bar_thickness_px"]:
        return None

    # Hàng chuyển tiếp (cạnh dưới thanh chỉ phủ một phần hàng điểm ảnh): tính phần
    # lẻ vào bề dày thanh (độ chính xác dưới điểm ảnh) rồi bỏ khỏi đuôi tam giác.
    tail_start = end + 1
    n_transition = 0
    for _ in range(2):
        if tail_start + 2 < nb and width[tail_start] > 2.0 * width[tail_start + 1] + 3:
            tail_start += 1
            n_transition += 1
    tail_len = nb - tail_start
    if tail_len < max(3, int(0.25 * thickness)):
        return None
    tail_w = width[tail_start:nb]
    tail_mid = mid[tail_start:nb]
    ys = np.arange(tail_len, dtype=np.float64)
    # bỏ 1 hàng cuối (viền nhòe) khi khớp
    n_fit = max(3, tail_len - 1)
    ys_f, w_f, m_f = ys[:n_fit], tail_w[:n_fit], tail_mid[:n_fit]
    good = w_f > 0
    if good.sum() < 3:
        return None
    ys_f, w_f, m_f = ys_f[good], w_f[good], m_f[good]
    slope, intercept = np.polyfit(ys_f, w_f, 1)
    if slope <= 0.05:
        return None  # bề rộng phải tăng dần từ đỉnh xuống đáy tam giác
    pred = slope * ys_f + intercept
    ss_res = float(np.sum((w_f - pred) ** 2))
    ss_tot = float(np.sum((w_f - w_f.mean()) ** 2)) + 1e-9
    r2 = 1.0 - ss_res / ss_tot
    if r2 < 0.85:
        return None
    # đỉnh tam giác (bề rộng ngoại suy = 0) phải chạm đáy thanh
    apex_offset = -intercept / slope  # tính từ hàng đầu của đuôi
    if abs(apex_offset) > 0.5 * thickness + 4:
        return None
    base_w = slope * (tail_len - 1) + intercept
    if base_w < 0.3 * thickness or base_w > 1.6 * ref_w:
        return None
    if tail_len < 0.25 * thickness or tail_len > 4.0 * thickness:
        return None

    # đường tâm tam giác (khớp tuyến tính) -> hoành độ tại đáy thanh
    if len(ys_f) >= 4:
        skip = max(1, len(ys_f) // 6)
        ms, mi = np.polyfit(ys_f[skip:], m_f[skip:], 1)
        u_center = mi + ms * (-0.5)  # đáy thanh nằm ngay trước hàng đầu của đuôi
    else:
        u_center = float(np.median(m_f))

    # Cạnh dưới của thanh theo DIỆN TÍCH (chính xác dưới điểm ảnh, không phụ thuộc ngưỡng
    # tại hàng viền bị nhòe): bề dày = diện tích thanh / bề rộng thanh.
    transition_tail = sum(max(0.0, intercept - slope * k) for k in range(1, n_transition + 1))
    bar_area = float(width[:tail_start].sum()) - transition_tail
    thickness = max(1.0, bar_area / ref_w)
    top_edge = vmin - 0.5 + (1.0 - min(1.0, width[0] / ref_w))
    v_bottom = top_edge + thickness
    center = c0 + u_dir * u_center + n_dir * v_bottom
    quality = r2 - 0.02 * abs(apex_offset) / max(thickness, 1.0)
    return {
        "center": center,
        "thickness": thickness,
        "bar_length": float(ref_w),
        "tail_height": float(tail_len),
        "tail_base": float(base_w),
        "down": n_dir,
        "axis": u_dir,
        "quality": float(quality),
        "r2": float(r2),
    }


def _candidate_angles(pts: np.ndarray) -> list:
    """Các góc nghi là hướng của thanh: cạnh dài nhất của đường viền và hướng chữ nhật bao nhỏ nhất."""
    angles = []
    (_, _), (_, _), ang = cv2.minAreaRect(pts.astype(np.float32))
    angles.append(math.radians(ang))
    hull = cv2.convexHull(pts.astype(np.float32))
    poly = cv2.approxPolyDP(hull, 0.01 * cv2.arcLength(hull, True), True).reshape(-1, 2)
    edges = []
    for k in range(len(poly)):
        a, b = poly[k], poly[(k + 1) % len(poly)]
        edges.append((float(np.hypot(*(b - a))), math.atan2(b[1] - a[1], b[0] - a[0])))
    edges.sort(reverse=True)
    angles.extend(a for _, a in edges[:3])
    return angles


def _analyze_group(pts: np.ndarray, p: dict):
    if len(pts) < 40:
        return None
    c0 = pts.mean(0)
    best, best_theta = None, None
    for base in _candidate_angles(pts):
        for k in range(4):
            theta = base + k * math.pi / 2
            cand = _analyze_orientation(pts, c0, theta, 1.0, p)
            if cand and (best is None or cand["quality"] > best["quality"]):
                best, best_theta = cand, theta
    if best is None:
        return None
    # tinh chỉnh góc quanh nghiệm tốt nhất (bước nhỏ) để cạnh thanh thẳng hàng với lưới hàng điểm ảnh
    for step_deg in (1.0, 0.25):
        center_theta = best_theta
        for d in range(-4, 5):
            if d == 0:
                continue
            theta = center_theta + math.radians(d * step_deg)
            cand = _analyze_orientation(pts, c0, theta, 1.0, p)
            if cand and cand["quality"] > best["quality"]:
                best, best_theta = cand, theta
    return best


def find_red_target(img_bgr: np.ndarray, params: dict | None = None):
    """Tìm khối đỏ (thanh + tam giác). Trả về dict (xem _analyze_orientation) hoặc None."""
    p = merge_params(params)
    mask = red_mask(img_bgr, p)
    h, w = mask.shape
    # Nối các mảnh gần nhau (đỉnh tam giác chỉ chạm thanh tại một điểm)
    k = _odd(0.004 * max(h, w))
    joined = cv2.dilate(mask, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
    n, labels, stats, _ = cv2.connectedComponentsWithStats(joined)
    candidates = []
    for i in range(1, n):
        if stats[i, cv2.CC_STAT_AREA] < 60:
            continue
        group = (labels == i) & (mask > 0)
        ys, xs = np.nonzero(group)
        if len(xs) < 40:
            continue
        pts = np.column_stack([xs, ys]).astype(np.float64)
        result = _analyze_group(pts, p)
        if result:
            result["group_mask"] = group
            result["area"] = int(len(xs))
            candidates.append(result)
    if not candidates:
        return None
    # Ưu tiên cụm hợp lệ có diện tích lớn nhất (chống nhiễu đỏ nhỏ)
    return max(candidates, key=lambda c: c["area"])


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
    # vị trí tương đối theo hệ trục (u dọc thanh, n hướng xuống) so với tâm (đáy thanh)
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
    """Vẽ mặt bia, tâm, điểm ngắm và mũi tên độ lệch lên bản sao của ảnh."""
    out = img_bgr.copy()
    h, w = out.shape[:2]
    s = max(1.0, max(h, w) / 640.0)          # hệ số co giãn nét vẽ theo độ phân giải
    thick = max(1, int(round(1.5 * s)))

    board = result.get("board")
    if board is not None:
        color = (0, 200, 0) if result.get("board_source") == "detected" else (0, 170, 255)
        cv2.polylines(out, [np.round(board).astype(np.int32).reshape(-1, 1, 2)], True, color, thick)

    ax, ay = result["aim"]
    center = result.get("center")
    if center is not None:
        cx, cy = center
        r = max(4, int(round(6 * s)))
        cv2.drawMarker(out, (int(round(cx)), int(round(cy))), (255, 0, 0), cv2.MARKER_CROSS, 4 * r, thick)
        cv2.circle(out, (int(round(cx)), int(round(cy))), r, (255, 0, 0), thick)
        if result["verdict"] != VERDICT_MISS:
            cv2.arrowedLine(
                out, (int(round(ax)), int(round(ay))), (int(round(cx)), int(round(cy))),
                (0, 140, 255), thick, tipLength=0.15,
            )

    if result["verdict"] == VERDICT_CENTER:
        aim_color = (0, 200, 0)
    elif result["verdict"] == VERDICT_OFF:
        aim_color = (0, 165, 255)
    else:
        aim_color = (0, 0, 255)
    cv2.circle(out, (int(round(ax)), int(round(ay))), max(3, int(round(4 * s))), aim_color, -1)
    cv2.drawMarker(
        out, (int(round(ax)), int(round(ay))), aim_color, cv2.MARKER_TILTED_CROSS,
        max(12, int(round(18 * s))), thick + 1,
    )
    return out
