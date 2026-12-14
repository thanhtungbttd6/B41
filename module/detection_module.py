# module/detection_module.py
"""
Nhận diện UAV / máy bay / chim bằng model YOLO-seg định dạng ONNX
(chạy bằng onnxruntime, không cần torch / ultralytics).

Cách xác định "trúng" (theo điểm ngắm):
  * Vật thể ĐỦ TO và mask đáng tin  -> trúng khi điểm ngắm nằm TRONG MASK.
  * Vật thể quá nhỏ (mask chỉ vài ô) -> trúng khi điểm ngắm nằm trong HỘP (nới nhẹ).

Vùng ảnh đưa vào model:
  * Cắt một cửa sổ vuông (đúng kích thước đầu vào của model, mặc định 640) quanh
    điểm ngắm, giữ nguyên độ phân giải gốc của ảnh -> vật thể nhỏ không bị thu nhỏ.
  * Nếu cửa sổ đó không có gì gần điểm ngắm, chạy thêm 1 lượt phóng to (mặc định 2x)
    để bắt vật thể rất nhỏ.
"""
import ast
import logging
import os

import cv2
import numpy as np

logger = logging.getLogger(__name__)

DEFAULT_NAMES = {0: "aircraft", 1: "bird", 2: "drone"}

DEFAULT_PARAMS = {
    # Ngưỡng NMS (IoU) khi gộp các hộp trùng nhau
    "nms_iou": 0.45,
    # Ngưỡng xác suất của mask để coi 1 điểm ảnh thuộc vật thể
    "mask_threshold": 0.5,
    # Mask phải có ít nhất bấy nhiêu ô (mỗi ô = 1 điểm của lưới mask, thường 4x4 px
    # trong ảnh của model) thì mới đủ tin cậy để tính trúng theo mask.
    "mask_min_cells": 48,
    # ...và mask phải phủ ít nhất tỷ lệ này của hộp (loại mask vỡ / quá mảnh)
    "mask_min_fill": 0.2,
    # Dung sai khi tính trúng theo mask (px ảnh gốc): điểm ngắm cách mask <= số này vẫn tính
    "mask_tolerance_px": 2.0,
    # Khi tính trúng theo hộp (vật thể nhỏ): nới hộp mỗi phía số px này (px ảnh gốc)
    "box_margin_px": 3.0,
    # Hệ số phóng to của lượt thử thứ hai khi vùng ảnh gốc không có gì gần điểm ngắm
    # (<= 1 = tắt lượt thử này)
    "retry_zoom": 2.0,
    # "Gần điểm ngắm" = hộp cách điểm ngắm không quá số px này (ảnh gốc)
    "retry_near_px": 120.0,
    # Số luồng CPU của onnxruntime (0 = tự chọn)
    "threads": 0,
    # Số phát hiện tối đa giữ lại
    "max_detections": 30,
}


def merge_params(user_params=None) -> dict:
    """Trộn tham số người dùng (config.json -> "uav") vào mặc định; giá trị sai thì dùng mặc định."""
    params = dict(DEFAULT_PARAMS)
    if isinstance(user_params, dict):
        for key, default in DEFAULT_PARAMS.items():
            if key not in user_params:
                continue
            try:
                params[key] = type(default)(user_params[key])
            except (TypeError, ValueError):
                logger.warning(f"Tham số uav.{key}='{user_params[key]}' không hợp lệ, dùng {default}.")
    return params


def _sigmoid(x):
    return 1.0 / (1.0 + np.exp(-np.clip(x, -50.0, 50.0)))


def _parse_names(raw, num_classes):
    """Đọc tên lớp từ metadata của file ONNX; thiếu thì dùng mặc định / đặt tên theo số."""
    names = None
    if raw:
        try:
            parsed = ast.literal_eval(raw) if isinstance(raw, str) else raw
            if isinstance(parsed, dict):
                names = {int(k): str(v) for k, v in parsed.items()}
            elif isinstance(parsed, (list, tuple)):
                names = {i: str(v) for i, v in enumerate(parsed)}
        except (ValueError, SyntaxError):
            names = None
    if not names or len(names) != num_classes:
        if num_classes == len(DEFAULT_NAMES):
            names = dict(DEFAULT_NAMES)
        else:
            names = {i: f"class_{i}" for i in range(num_classes)}
    return names


class ObjectDetector:
    def __init__(self, model_path, params=None):
        """
        model_path: file .onnx của model YOLO segmentation (đầu ra: [1,F,N] và [1,nm,ph,pw]).
        params: tham số (xem DEFAULT_PARAMS).
        Nếu nạp lỗi thì self.model = None (giống ObjectDetector bản YOLO cũ).
        """
        self.params = merge_params(params)
        self.model = None
        self.session = None
        self.names = dict(DEFAULT_NAMES)
        self.size = 640
        self.last_info = {}
        try:
            import onnxruntime as ort

            options = ort.SessionOptions()
            threads = int(self.params["threads"])
            if threads <= 0:
                threads = max(1, min(4, (os.cpu_count() or 2) - 1))
            options.intra_op_num_threads = threads
            options.inter_op_num_threads = 1
            options.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
            options.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
            self.session = ort.InferenceSession(
                str(model_path), sess_options=options, providers=["CPUExecutionProvider"]
            )
            self._read_model_layout()
            self.model = self.session
            print(
                f"✅ Model ONNX đã được tải: {os.path.basename(str(model_path))} | "
                f"đầu vào {self.size}x{self.size} | lớp: {self.names} | luồng CPU: {threads}"
            )
        except Exception as e:
            self.model = None
            self.session = None
            print(f"❌ Lỗi khi tải model ONNX: {e}")

    # ------------------------------------------------------------------
    # CẤU TRÚC MODEL
    # ------------------------------------------------------------------
    def _read_model_layout(self):
        inputs = self.session.get_inputs()
        outputs = self.session.get_outputs()
        if len(inputs) != 1 or len(outputs) < 2:
            raise RuntimeError(
                "Đây không phải model YOLO segmentation (cần 1 đầu vào và 2 đầu ra: hộp + mask)."
            )
        shape = inputs[0].shape  # [1, 3, H, W]
        h, w = shape[2], shape[3]
        if isinstance(h, int) and isinstance(w, int):
            if h != w:
                raise RuntimeError(f"Model có đầu vào {w}x{h}, chỉ hỗ trợ đầu vào vuông.")
            self.size = int(h)
        else:
            self.size = 640  # model đầu vào động: dùng 640
        self.input_name = inputs[0].name
        self.output_names = [o.name for o in outputs[:2]]

        # Kiểm tra bằng 1 lần chạy thử để biết số lớp / số hệ số mask thực tế
        dummy = np.zeros((1, 3, self.size, self.size), dtype=np.float32)
        pred, proto = self._infer(dummy)
        self.num_masks = int(proto.shape[0])
        self.proto_scale = self.size / float(proto.shape[2])
        self.num_classes = int(pred.shape[1]) - 4 - self.num_masks
        if self.num_classes < 1:
            raise RuntimeError(
                f"Đầu ra model không đúng định dạng YOLO-seg (nhận được {tuple(pred.shape)})."
            )
        meta = self.session.get_modelmeta().custom_metadata_map or {}
        self.names = _parse_names(meta.get("names"), self.num_classes)

    def _infer(self, tensor):
        """Chạy model; trả về (pred [N, 4+nc+nm], proto [nm, ph, pw])."""
        out0, out1 = self.session.run(self.output_names, {self.input_name: tensor})
        pred = np.asarray(out0)
        proto = np.asarray(out1)
        if pred.ndim == 3:
            pred = pred[0]
        if proto.ndim == 4:
            proto = proto[0]
        if pred.shape[0] < pred.shape[1]:  # [features, candidates] -> [candidates, features]
            pred = pred.T
        return pred, proto

    # ------------------------------------------------------------------
    # VÙNG ẢNH QUANH ĐIỂM NGẮM
    # ------------------------------------------------------------------
    def _roi_origin(self, img_w, img_h, aim, scale):
        """Góc trên-trái (x0, y0) của cửa sổ trong ảnh gốc; cửa sổ rộng size/scale px."""
        side = self.size / float(scale)
        x0 = aim[0] - side / 2.0
        y0 = aim[1] - side / 2.0
        # Giữ cửa sổ nằm trong ảnh nếu ảnh đủ lớn; ảnh nhỏ hơn cửa sổ thì canh giữa và đệm viền
        x0 = min(max(x0, 0.0), img_w - side) if img_w >= side else (img_w - side) / 2.0
        y0 = min(max(y0, 0.0), img_h - side) if img_h >= side else (img_h - side) / 2.0
        if scale == 1.0:
            x0, y0 = float(round(x0)), float(round(y0))  # không làm mờ ảnh khi không phóng to
        return x0, y0

    def _prepare(self, image, x0, y0, scale):
        matrix = np.array([[scale, 0.0, -x0 * scale], [0.0, scale, -y0 * scale]], np.float32)
        window = cv2.warpAffine(
            image,
            matrix,
            (self.size, self.size),
            flags=cv2.INTER_LINEAR,
            borderMode=cv2.BORDER_CONSTANT,
            borderValue=(114, 114, 114),
        )
        rgb = cv2.cvtColor(window, cv2.COLOR_BGR2RGB)
        tensor = np.transpose(rgb.astype(np.float32) / 255.0, (2, 0, 1))[None, ...]
        return np.ascontiguousarray(tensor)

    # ------------------------------------------------------------------
    # GIẢI MÃ ĐẦU RA
    # ------------------------------------------------------------------
    def _candidates(self, pred, conf):
        nc, nm = self.num_classes, self.num_masks
        scores_all = pred[:, 4 : 4 + nc]
        class_ids = np.argmax(scores_all, axis=1)
        scores = scores_all[np.arange(len(scores_all)), class_ids]
        keep = np.where(scores >= conf)[0]
        if len(keep) == 0:
            return []
        if len(keep) > 300:
            keep = keep[np.argsort(-scores[keep])[:300]]

        xywh = pred[keep, :4]
        boxes = np.empty((len(keep), 4), dtype=np.float32)
        boxes[:, 0] = xywh[:, 0] - xywh[:, 2] / 2
        boxes[:, 1] = xywh[:, 1] - xywh[:, 3] / 2
        boxes[:, 2] = xywh[:, 0] + xywh[:, 2] / 2
        boxes[:, 3] = xywh[:, 1] + xywh[:, 3] / 2
        boxes = np.clip(boxes, 0, self.size)
        cls = class_ids[keep]
        sc = scores[keep]
        coeffs = pred[keep, 4 + nc : 4 + nc + nm]

        selected = []
        for c in np.unique(cls):
            idx = np.where(cls == c)[0]
            b = boxes[idx]
            xywh_nms = np.column_stack((b[:, 0], b[:, 1], b[:, 2] - b[:, 0], b[:, 3] - b[:, 1]))
            kept = cv2.dnn.NMSBoxes(
                xywh_nms.astype(float).tolist(),
                sc[idx].astype(float).tolist(),
                float(conf),
                float(self.params["nms_iou"]),
            )
            if len(kept):
                selected.extend(idx[np.array(kept).reshape(-1)].tolist())
        selected.sort(key=lambda i: -float(sc[i]))
        selected = selected[: int(self.params["max_detections"])]
        return [
            {"box": boxes[i], "score": float(sc[i]), "cls": int(cls[i]), "coeff": coeffs[i]}
            for i in selected
        ]

    def _box_mask(self, proto, coeff, box):
        """
        Xác suất mask trong phạm vi hộp, ở độ phân giải của ảnh model.
        Trả về (prob [h, w], (rx1, ry1)); (rx1, ry1) là góc trên-trái của prob trong ảnh model.
        Chỉ tính phần lưới mask phủ hộp (cộng 1 ô viền) nên rất nhẹ.
        """
        k = self.proto_scale
        ph, pw = proto.shape[1], proto.shape[2]
        rx1, ry1 = int(np.floor(box[0])), int(np.floor(box[1]))
        rx2, ry2 = int(np.ceil(box[2])), int(np.ceil(box[3]))
        rx2, ry2 = max(rx2, rx1 + 1), max(ry2, ry1 + 1)

        cx1 = max(0, int(np.floor(rx1 / k)) - 1)
        cy1 = max(0, int(np.floor(ry1 / k)) - 1)
        cx2 = min(pw, int(np.ceil(rx2 / k)) + 1)
        cy2 = min(ph, int(np.ceil(ry2 / k)) + 1)
        logits = np.tensordot(coeff, proto[:, cy1:cy2, cx1:cx2], axes=(0, 0)).astype(np.float32)
        up_w = int(round((cx2 - cx1) * k))
        up_h = int(round((cy2 - cy1) * k))
        up = cv2.resize(logits, (up_w, up_h), interpolation=cv2.INTER_LINEAR)
        prob = _sigmoid(up)

        ox, oy = int(round(cx1 * k)), int(round(cy1 * k))
        sub = prob[ry1 - oy : ry2 - oy, rx1 - ox : rx2 - ox]
        return sub, (rx1, ry1)

    # ------------------------------------------------------------------
    # MỘT LƯỢT NHẬN DIỆN + ĐÁNH GIÁ TRÚNG
    # ------------------------------------------------------------------
    def _run_pass(self, image, aim, conf, scale):
        img_h, img_w = image.shape[:2]
        x0, y0 = self._roi_origin(img_w, img_h, aim, scale)
        tensor = self._prepare(image, x0, y0, scale)
        pred, proto = self._infer(tensor)
        cands = self._candidates(pred, conf)

        p = self.params
        thr = float(p["mask_threshold"])
        cell_area = self.proto_scale * self.proto_scale
        ax_m, ay_m = (aim[0] - x0) * scale, (aim[1] - y0) * scale

        detections = []
        for cand in cands:
            bx1, by1, bx2, by2 = [float(v) for v in cand["box"]]
            if bx2 - bx1 < 1.0 or by2 - by1 < 1.0:
                continue
            prob, (rx, ry) = self._box_mask(proto, cand["coeff"], cand["box"])
            binary = prob >= thr
            cells = float(binary.sum()) / cell_area
            box_cells = (bx2 - bx1) * (by2 - by1) / cell_area
            use_mask = cells >= p["mask_min_cells"] and cells >= p["mask_min_fill"] * box_cells

            contour = None
            if use_mask:
                r_m = float(p["mask_tolerance_px"]) * scale
                lx1 = max(0, int(np.floor(ax_m - r_m)) - rx)
                lx2 = min(prob.shape[1], int(np.ceil(ax_m + r_m)) + 1 - rx)
                ly1 = max(0, int(np.floor(ay_m - r_m)) - ry)
                ly2 = min(prob.shape[0], int(np.ceil(ay_m + r_m)) + 1 - ry)
                hit = bool(lx2 > lx1 and ly2 > ly1 and prob[ly1:ly2, lx1:lx2].max() >= thr)
                found, _ = cv2.findContours(
                    binary.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE
                )
                if found:
                    biggest = max(found, key=cv2.contourArea).reshape(-1, 2).astype(np.float32)
                    biggest[:, 0] += rx
                    biggest[:, 1] += ry
                    contour = biggest / scale + np.array([x0, y0], np.float32)
            else:
                margin = float(p["box_margin_px"]) * scale
                hit = bool(
                    bx1 - margin <= ax_m <= bx2 + margin and by1 - margin <= ay_m <= by2 + margin
                )

            nx1 = int(np.clip(round(bx1 / scale + x0), 0, img_w - 1))
            ny1 = int(np.clip(round(by1 / scale + y0), 0, img_h - 1))
            nx2 = int(np.clip(round(bx2 / scale + x0), 0, img_w - 1))
            ny2 = int(np.clip(round(by2 / scale + y0), 0, img_h - 1))
            if contour is not None:
                contour = np.stack(
                    [np.clip(contour[:, 0], 0, img_w - 1), np.clip(contour[:, 1], 0, img_h - 1)], axis=1
                )
            detections.append(
                {
                    "class_id": cand["cls"],
                    "class_name": self.names.get(cand["cls"], str(cand["cls"])),
                    "conf": cand["score"],
                    "box": [nx1, ny1, nx2, ny2],
                    "mode": "mask" if use_mask else "box",
                    "cells": round(cells, 1),
                    "hit": hit,
                    "contour": contour,
                    "scale": scale,
                }
            )
        return detections

    @staticmethod
    def _distance_to_box(aim, box):
        dx = max(box[0] - aim[0], 0, aim[0] - box[2])
        dy = max(box[1] - aim[1], 0, aim[1] - box[3])
        return float(np.hypot(dx, dy))

    @staticmethod
    def _iou(a, b):
        ix = max(0, min(a[2], b[2]) - max(a[0], b[0]))
        iy = max(0, min(a[3], b[3]) - max(a[1], b[1]))
        inter = ix * iy
        union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
        return inter / union if union > 0 else 0.0

    def detect(self, image, conf=0.30, aim_point=None):
        """
        Nhận diện quanh điểm ngắm.

        Args:
            image: ảnh BGR (OpenCV).
            conf: ngưỡng tin cậy.
            aim_point: (x, y) điểm ngắm trên ảnh; None = tâm ảnh.

        Returns:
            Danh sách dict (giảm dần theo độ tin cậy):
            class_id, class_name, conf, box [x1,y1,x2,y2], mode ("mask"/"box"),
            cells (số ô mask), hit (điểm ngắm có trúng không), contour (Nx2 hoặc None).
        """
        if self.model is None or image is None or image.size == 0:
            return []
        img_h, img_w = image.shape[:2]
        aim = (img_w / 2.0, img_h / 2.0) if aim_point is None else (float(aim_point[0]), float(aim_point[1]))

        detections = self._run_pass(image, aim, conf, 1.0)
        passes = 1

        retry = float(self.params["retry_zoom"])
        if retry > 1.0 and not any(d["hit"] for d in detections):
            near = float(self.params["retry_near_px"])
            if not any(self._distance_to_box(aim, d["box"]) <= near for d in detections):
                extra = self._run_pass(image, aim, conf, retry)
                passes = 2
                for d in extra:
                    if all(self._iou(d["box"], e["box"]) < 0.3 for e in detections):
                        detections.append(d)

        detections.sort(key=lambda d: -d["conf"])
        self.last_info = {"passes": passes}
        return detections
