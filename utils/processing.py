import os
from typing import List, Optional, Tuple

import cv2
import numpy as np


def friendly_object_name(filename: str) -> str:
    base = filename.split("/")[-1]
    name, _ = base.split(".") if "." in base else (base, "")
    return name.replace("_", " ")


def check_object_center(detections, image, calibrated_center, hit_classes=None):
    """
    Xác định phát bắn có trúng vật thể không.

    Mỗi phát hiện đã có sẵn kết luận "hit" do ObjectDetector tính:
    trong mask (vật thể đủ to) hoặc trong hộp (vật thể quá nhỏ).
    hit_classes: danh sách tên lớp được tính là trúng (None = mọi lớp).
    """
    if calibrated_center:
        center_x, center_y = calibrated_center
    else:
        h, w = image.shape[:2]
        center_x, center_y = w // 2, h // 2

    best = None
    for det in detections:
        if not det.get("hit"):
            continue
        if hit_classes is not None and det["class_name"] not in hit_classes:
            continue
        if best is None or det["conf"] > best["conf"]:
            best = det

    if best:
        x1, y1, x2, y2 = best["box"]
        hit_info = {
            "name": best["class_name"],
            "crop": image[y1 : y2 + 1, x1 : x2 + 1].copy(),
            "shot_point_absolute": (center_x, center_y),
            "conf": best["conf"],
            "box": (x1, y1, x2, y2),
            "mode": best.get("mode", "box"),
            "contour": best.get("contour"),
            "class_id": best.get("class_id", 0),
        }
        print(
            f"✅ TRÚNG: {hit_info['name']} (Conf: {hit_info['conf']:.2f}, "
            f"tính theo {'mask' if hit_info['mode'] == 'mask' else 'hộp'})"
        )
        return "BIA_NHAN_DIEN", hit_info

    print("❌ TRƯỢT | Điểm ngắm không nằm trong mục tiêu nào.")
    return "TRƯỢT", {"shot_point": (center_x, center_y)}


_CLASS_COLORS = {  # BGR
    "drone": (0, 165, 255),
    "aircraft": (255, 140, 30),
    "bird": (60, 200, 80),
}
_CLASS_LABELS = {"drone": "UAV", "aircraft": "MAY BAY", "bird": "CHIM"}


def draw_detections(frame, detections, aim_point, hit_det=None):
    """Vẽ viền mask / hộp của các vật thể và điểm ngắm lên frame (chỉ để hiển thị)."""
    for det in detections:
        color = _CLASS_COLORS.get(det["class_name"], (200, 200, 200))
        is_hit = hit_det is not None and det is hit_det
        thickness = 2 if is_hit else 1
        x1, y1, x2, y2 = det["box"]
        contour = det.get("contour")
        if contour is not None and len(contour) >= 3:
            cv2.polylines(
                frame, [np.round(contour).astype(np.int32).reshape(-1, 1, 2)], True, color, thickness, cv2.LINE_AA
            )
            cv2.rectangle(frame, (x1, y1), (x2, y2), color, 1)
        else:
            cv2.rectangle(frame, (x1, y1), (x2, y2), color, thickness)
        label = f"{_CLASS_LABELS.get(det['class_name'], det['class_name'])} {det['conf']:.2f}"
        label += " [mask]" if det.get("mode") == "mask" else " [hop]"
        cv2.putText(
            frame, label, (x1, max(12, y1 - 5)), cv2.FONT_HERSHEY_SIMPLEX, 0.4, color, 1, cv2.LINE_AA
        )

    ax, ay = int(aim_point[0]), int(aim_point[1])
    if hit_det is not None:
        cv2.circle(frame, (ax, ay), 4, (0, 255, 0), -1)
        cv2.circle(frame, (ax, ay), 7, (255, 255, 255), 1, cv2.LINE_AA)
    else:
        cv2.drawMarker(frame, (ax, ay), (0, 0, 255), markerType=cv2.MARKER_TILTED_CROSS, markerSize=20, thickness=3)
    return frame


def contour_to_yolo_polygon(contour, box, img_w, img_h, max_points=60):
    """Đổi viền mask (hoặc hộp nếu không có mask) thành dãy tọa độ chuẩn hóa của nhãn YOLO-seg."""
    if contour is not None and len(contour) >= 3:
        pts = np.asarray(contour, dtype=np.float32).reshape(-1, 1, 2)
        peri = cv2.arcLength(pts, True)
        approx = cv2.approxPolyDP(pts, max(0.5, 0.005 * peri), True).reshape(-1, 2)
        if len(approx) > max_points:
            approx = approx[np.linspace(0, len(approx) - 1, max_points).astype(int)]
        if len(approx) >= 3:
            poly = approx
        else:
            poly = None
    else:
        poly = None
    if poly is None:
        x1, y1, x2, y2 = box
        poly = np.array([[x1, y1], [x2, y1], [x2, y2], [x1, y2]], dtype=np.float32)
    out = []
    for x, y in poly:
        out.append(f"{min(max(x / img_w, 0.0), 1.0):.6f}")
        out.append(f"{min(max(y / img_h, 0.0), 1.0):.6f}")
    return " ".join(out)


def warp_crop_to_original(
    original_img: np.ndarray,
    obj_crop: np.ndarray,
    shot_point: Optional[Tuple[float, float]] = None,
    min_inliers: int = 5,
    ratio_thresh: float = 0.75,
    ransac_thresh: float = 4.0,
    max_reproj: float = 5.0,
) -> Tuple[Optional[np.ndarray], Optional[Tuple[float, float]]]:
    if original_img is None or obj_crop is None:
        print("[warp_crop_to_original] ERROR: Ảnh đầu vào bị None")
        return None, None

    orb = cv2.ORB_create(
        nfeatures=1500, scaleFactor=1.2, edgeThreshold=15, patchSize=31
    )
    kp1, des1 = orb.detectAndCompute(original_img, None)
    kp2, des2 = orb.detectAndCompute(obj_crop, None)

    if des1 is None or des2 is None or len(kp1) < 10 or len(kp2) < 10:
        print("[warp_crop_to_original] Không đủ đặc trưng để match.")
        return None, None

    bf = cv2.BFMatcher(cv2.NORM_HAMMING)
    matches12 = bf.knnMatch(des1, des2, k=2)
    matches21 = bf.knnMatch(des2, des1, k=2)

    # Lọc các điểm match tốt bằng Lowe's ratio test
    good12 = [m for m, n in matches12 if m.distance < ratio_thresh * n.distance]
    good21 = [m for m, n in matches21 if m.distance < ratio_thresh * n.distance]

    # Lọc các điểm match tương hỗ (mutual matches)
    mutual = []
    reverse_map = {(m.trainIdx, m.queryIdx) for m in good21}
    for m in good12:
        if (m.queryIdx, m.trainIdx) in reverse_map:
            mutual.append(m)

    if len(mutual) < min_inliers:
        print(f"[warp_crop_to_original] Mutual matches quá ít: {len(mutual)}")
        return None, None

    src_pts = np.float32([kp1[m.queryIdx].pt for m in mutual]).reshape(-1, 1, 2)
    dst_pts = np.float32([kp2[m.trainIdx].pt for m in mutual]).reshape(-1, 1, 2)

    H, mask = cv2.findHomography(dst_pts, src_pts, cv2.RANSAC, ransac_thresh)
    if H is None or abs(np.linalg.det(H)) < 1e-6:
        print("[warp_crop_to_original] Homography không hợp lệ hoặc suy biến.")
        return None, None

    transformed_point = None
    if shot_point is not None:
        try:
            px, py = float(shot_point[0]), float(shot_point[1])
            src_pt = np.array([[[px, py]]], dtype=np.float32)
            warped_pt = cv2.perspectiveTransform(src_pt, H)[0][0]
            transformed_point = (float(warped_pt[0]), float(warped_pt[1]))
            print(
                f"[warp_crop_to_original] Tọa độ vết đạn chuyển sang ảnh gốc: {transformed_point}"
            )
        except Exception as e:
            print(f"[warp_crop_to_original] Lỗi chuyển tọa độ điểm: {e}")

    print("[warp_crop_to_original] Warp ảnh thành công")
    warped = cv2.warpPerspective(
        obj_crop,
        H,
        (original_img.shape[1], original_img.shape[0]),
        flags=cv2.INTER_LINEAR,
    )
    return warped, transformed_point
