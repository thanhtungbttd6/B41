# module/detection_module.py
"""Nhận diện bia bằng YOLO, hỗ trợ hai định dạng model:

- ``.onnx`` (KHUYÊN DÙNG): chạy bằng onnxruntime (CPU). Bản đóng gói không cần torch /
  ultralytics nên file cài đặt nhẹ hơn rất nhiều và khởi động nhanh hơn.
- ``.pt``  : chạy bằng ultralytics (cần cài ultralytics + torch). Chỉ dùng khi phát triển /
  huấn luyện; bản đóng gói gọn nhẹ không kèm các thư viện này.

Cả hai đều trả về cùng định dạng kết quả, nên phần còn lại của phần mềm không cần biết
đang dùng backend nào. Chuyển ``.pt`` sang ``.onnx`` bằng ``chuyen-model-onnx.bat``
(hoặc ``tools/export_onnx.py``).
"""

import ast
import logging
import os

import cv2
import numpy as np

logger = logging.getLogger(__name__)

SUPPORTED_EXTENSIONS = (".onnx", ".pt")

# Ngưỡng IoU khi lọc các khung chồng nhau (NMS) — cùng mặc định với ultralytics.
NMS_IOU = 0.7
MAX_DETECTIONS = 100
# Màu nền khi letterbox — cùng giá trị ultralytics dùng khi huấn luyện/suy luận.
LETTERBOX_COLOR = (114, 114, 114)


class ObjectDetector:
    def __init__(self, model_path="bia_so_16.onnx", imgsz=320):
        """
        model_path: đường dẫn model ``.onnx`` hoặc ``.pt``.
        imgsz: kích thước ảnh khi nhận diện (bội số của 32), lấy từ config "yolo_imgsz".
               Với model ONNX có kích thước đầu vào cố định thì dùng đúng kích thước đó.

        Sau khi khởi tạo: ``self.model`` là None nếu nạp lỗi (``self.error`` ghi lý do);
        ``self.names`` là dict {id lớp: tên lớp}.
        """
        self.imgsz = int(imgsz)
        self.model = None
        self.names = {}
        self.error = ""
        self.backend = ""
        self._session = None
        self._input_name = None
        self._input_is_fp16 = False

        ext = os.path.splitext(str(model_path))[1].lower()
        try:
            if ext == ".onnx":
                self._load_onnx(model_path)
            elif ext == ".pt":
                self._load_pt(model_path)
            else:
                raise ValueError(
                    f"Định dạng model '{ext or '?'}' không được hỗ trợ (chỉ .onnx hoặc .pt)."
                )
            logger.info(
                f"Model đã tải thành công ({self.backend}). Các lớp: {self.names}"
            )
        except Exception as e:
            self.model = None
            self.error = str(e)
            logger.error(f"Lỗi khi tải model '{model_path}': {e}")

    # ------------------------------------------------------------------
    # NẠP MODEL
    # ------------------------------------------------------------------
    def _load_onnx(self, model_path):
        import onnxruntime as ort  # nhập tại đây: bản dev chỉ dùng .pt không bắt buộc có

        opts = ort.SessionOptions()
        opts.log_severity_level = 3  # chỉ báo lỗi, không in cảnh báo tối ưu hóa
        opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        # Mỗi phát bắn chỉ chạy một ảnh nhỏ: vài luồng là đủ, nhiều hơn chỉ tốn tài nguyên.
        opts.intra_op_num_threads = max(1, min(4, os.cpu_count() or 1))
        session = ort.InferenceSession(
            str(model_path), sess_options=opts, providers=["CPUExecutionProvider"]
        )

        inp = session.get_inputs()[0]
        shape = inp.shape  # [1, 3, H, W]; H, W có thể là chuỗi nếu model động
        if len(shape) != 4:
            raise ValueError(f"Đầu vào model có dạng lạ {shape}, không phải ảnh NCHW.")
        h, w = shape[2], shape[3]
        if isinstance(h, int) and isinstance(w, int) and h == w:
            self.imgsz = int(h)  # model cố định kích thước: bắt buộc dùng đúng cỡ này
        elif isinstance(h, int) and isinstance(w, int):
            raise ValueError(
                f"Model có đầu vào chữ nhật {w}x{h}; chỉ hỗ trợ đầu vào vuông "
                "(xuất lại bằng `imgsz=320`)."
            )

        out_shape = session.get_outputs()[0].shape
        if len(out_shape) != 3:
            raise ValueError(
                f"Đầu ra model có dạng lạ {out_shape}: cần model phát hiện vật thể YOLOv8/YOLO11."
            )

        meta = session.get_modelmeta().custom_metadata_map or {}
        names = {}
        raw_names = meta.get("names")
        if raw_names:
            try:
                parsed = ast.literal_eval(raw_names)
                if isinstance(parsed, dict):
                    names = {int(k): str(v) for k, v in parsed.items()}
                elif isinstance(parsed, (list, tuple)):
                    names = {i: str(v) for i, v in enumerate(parsed)}
            except (ValueError, SyntaxError):
                logger.warning("Không đọc được danh sách lớp trong model ONNX.")
        if not names:
            # Model thiếu metadata: suy số lớp từ số kênh đầu ra (4 hộp + nc điểm).
            dims = [d for d in out_shape[1:] if isinstance(d, int)]
            nc = (min(dims) - 4) if dims else 1
            names = {i: f"class_{i}" for i in range(max(1, nc))}
            logger.warning("Model ONNX không có tên lớp, dùng tên tạm class_0, class_1, ...")

        self._session = session
        self._input_name = inp.name
        self._input_is_fp16 = "float16" in str(inp.type)
        self.names = names
        self.model = session
        self.backend = "onnxruntime"

    def _load_pt(self, model_path):
        try:
            from ultralytics import YOLO
        except ImportError as e:
            raise RuntimeError(
                "Bản cài đặt gọn nhẹ không hỗ trợ model .pt (không kèm torch/ultralytics). "
                "Hãy chuyển model sang .onnx bằng chuyen-model-onnx.bat."
            ) from e
        model = YOLO(str(model_path))
        self.names = {int(k): str(v) for k, v in dict(model.names).items()}
        self.model = model
        self.backend = "ultralytics"

    # ------------------------------------------------------------------
    # NHẬN DẠNG
    # ------------------------------------------------------------------
    def detect(self, image, conf=0.25):
        """
        Thực hiện nhận dạng đối tượng trên ảnh.

        Args:
            image: Ảnh đầu vào (BGR, định dạng OpenCV).
            conf: Ngưỡng tin cậy.

        Returns:
            Danh sách dict, mỗi dict là một vật thể được phát hiện, sắp theo độ tin cậy giảm dần.
            Ví dụ: [{'box': [x1, y1, x2, y2], 'conf': 0.95, 'class_name': 'bia_so_4'}]
        """
        if self.model is None:
            return []
        if self._session is not None:
            return self._detect_onnx(image, conf)
        return self._detect_pt(image, conf)

    def _detect_pt(self, image, conf):
        detections = []
        results = self.model(image, conf=conf, imgsz=self.imgsz, verbose=False)
        if results and results[0].boxes:
            res = results[0]
            boxes_xyxy = res.boxes.xyxy.cpu().numpy()
            confs = res.boxes.conf.cpu().numpy()
            class_ids = res.boxes.cls.cpu().numpy()
            for box, score, cls_id in zip(boxes_xyxy, confs, class_ids):
                detections.append(
                    {
                        "box": [int(coord) for coord in box],
                        "conf": float(score),
                        "class_name": self.names.get(int(cls_id), str(int(cls_id))),
                    }
                )
        return detections

    def _letterbox(self, image):
        """Thu ảnh về khung vuông imgsz x imgsz giữ nguyên tỷ lệ, viền xám hai bên."""
        h, w = image.shape[:2]
        size = self.imgsz
        ratio = min(size / h, size / w)
        new_w, new_h = int(round(w * ratio)), int(round(h * ratio))
        if (new_w, new_h) != (w, h):
            image = cv2.resize(image, (new_w, new_h), interpolation=cv2.INTER_LINEAR)
        pad_w, pad_h = size - new_w, size - new_h
        left, top = int(round(pad_w / 2 - 0.1)), int(round(pad_h / 2 - 0.1))
        right, bottom = pad_w - left, pad_h - top
        image = cv2.copyMakeBorder(
            image, top, bottom, left, right, cv2.BORDER_CONSTANT, value=LETTERBOX_COLOR
        )
        return image, ratio, left, top

    def _detect_onnx(self, image, conf):
        if image is None or image.ndim != 3:
            return []
        orig_h, orig_w = image.shape[:2]
        boxed, ratio, pad_left, pad_top = self._letterbox(image)

        blob = cv2.cvtColor(boxed, cv2.COLOR_BGR2RGB).transpose(2, 0, 1)
        blob = np.ascontiguousarray(blob[None], dtype=np.float32) / 255.0
        if self._input_is_fp16:
            blob = blob.astype(np.float16)

        output = self._session.run(None, {self._input_name: blob})[0]
        pred = np.squeeze(output, axis=0).astype(np.float32)  # (4+nc, N) hoặc (N, 4+nc)
        nc = len(self.names)
        if pred.shape[0] == 4 + nc:
            pred = pred.T
        elif pred.shape[1] != 4 + nc:
            logger.error(f"Đầu ra model có dạng {pred.shape}, không khớp {nc} lớp.")
            return []

        scores = pred[:, 4:]
        class_ids = scores.argmax(axis=1)
        confs = scores[np.arange(len(scores)), class_ids]
        keep = confs >= conf
        if not np.any(keep):
            return []
        pred, class_ids, confs = pred[keep], class_ids[keep], confs[keep]

        # (tâm x, tâm y, rộng, cao) trên ảnh letterbox -> (x1, y1, x2, y2) trên ảnh gốc
        cx, cy, bw, bh = pred[:, 0], pred[:, 1], pred[:, 2], pred[:, 3]
        x1 = (cx - bw / 2 - pad_left) / ratio
        y1 = (cy - bh / 2 - pad_top) / ratio
        x2 = (cx + bw / 2 - pad_left) / ratio
        y2 = (cy + bh / 2 - pad_top) / ratio
        x1, x2 = np.clip(x1, 0, orig_w), np.clip(x2, 0, orig_w)
        y1, y2 = np.clip(y1, 0, orig_h), np.clip(y2, 0, orig_h)

        # NMS theo từng lớp: dời các khung của lớp khác ra xa nhau để không loại nhầm.
        offset = class_ids.astype(np.float32) * (max(orig_w, orig_h) + 1)
        nms_boxes = np.stack([x1 + offset, y1 + offset, x2 - x1, y2 - y1], axis=1)
        indices = cv2.dnn.NMSBoxes(
            nms_boxes.tolist(), confs.tolist(), float(conf), NMS_IOU
        )
        indices = np.array(indices).reshape(-1)

        detections = []
        for i in indices[np.argsort(-confs[indices])][:MAX_DETECTIONS]:
            detections.append(
                {
                    "box": [int(x1[i]), int(y1[i]), int(x2[i]), int(y2[i])],
                    "conf": float(confs[i]),
                    "class_name": self.names.get(int(class_ids[i]), str(int(class_ids[i]))),
                }
            )
        return detections
