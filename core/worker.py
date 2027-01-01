# core/worker.py
"""Luồng chấm kết quả: nhận ảnh + điểm ngắm, tìm bia chỉ đỏ và trả về kết quả."""

import logging
import os
from datetime import datetime

import cv2
import numpy as np
from PySide6.QtCore import QObject, Signal, Slot

from config import APP_DATA_DIR
from utils.recognition_manager import load_recognition_module

logger = logging.getLogger(__name__)

# Số ảnh "không thấy bia" tối đa được giữ lại để chỉnh ngưỡng (tránh đầy ổ đĩa)
MAX_FAILED_FRAMES = 300


class ProcessingWorker(QObject):
    finished = Signal(dict)

    def __init__(self, config: dict):
        super().__init__()
        self.config = config
        self.recognition_module, self.recognition_source = load_recognition_module()
        self.params = self.recognition_module.merge_params(config.get("red_target"))
        self.save_debug_frames = bool(config.get("save_debug_frames", False))
        self.save_failed_frames = bool(config.get("save_failed_frames", True))
        logger.info(
            "Worker bia chỉ đỏ: nguồn nhận diện=%s, tham số=%s",
            self.recognition_source,
            self.params,
        )

    @Slot()
    def reload_recognition_module(self):
        """Nạp lại module nhận diện sau khi người dùng cập nhật trong Cài đặt."""
        try:
            module, source = load_recognition_module()
            # Chỉ thay module đang chạy sau khi module mới đã nạp và kiểm tra thành công.
            params = module.merge_params(self.config.get("red_target"))
            self.recognition_module = module
            self.recognition_source = source
            self.params = params
            logger.info("Đã nạp lại module nhận diện: %s", source)
        except Exception as exc:
            logger.exception("Không thể nạp lại module nhận diện: %s", exc)

    # ------------------------------------------------------------------
    def _save_frame(self, subdir: str, name: str, image, cap: int | None = None):
        try:
            folder = os.path.join(APP_DATA_DIR, "debug_ai_frames", subdir)
            os.makedirs(folder, exist_ok=True)
            if cap is not None and len(os.listdir(folder)) >= cap:
                return
            cv2.imwrite(os.path.join(folder, name), image)
        except Exception as e:
            logger.warning(f"Không lưu được ảnh debug: {e}")

    @Slot(np.ndarray, object, str)
    def process_image(self, photo_frame, calibrated_center, timestamp):
        try:
            result = self.recognition_module.evaluate_shot(
                photo_frame, calibrated_center, self.params
            )
        except Exception as e:
            logger.error(f"Lỗi khi chấm bia chỉ đỏ: {e}", exc_info=True)
            self.finished.emit(
                {
                    "time_str": datetime.now().strftime("%H:%M:%S"),
                    "target_name": "Lỗi xử lý ảnh",
                    "label": "LỖI",
                    "score": 0,
                    "result_frame": photo_frame,
                    "coords": None,
                    "image_path": timestamp,
                    "target_detected_raw": "ERROR",
                }
            )
            return

        annotated = self.recognition_module.draw_result(photo_frame, result)
        label = result["label"]
        logger.info(
            f"Kết quả: {label} | bia={'có' if result['target_found'] else 'KHÔNG THẤY'} "
            f"| mặt bia={result['board_source']} | dx={result['dx']} dy={result['dy']} "
            f"| bề dày thanh={result['unit_px']} px | {result['reason']}"
        )

        if self.save_debug_frames:
            self._save_frame("all", f"{timestamp}_input.jpg", photo_frame)
            self._save_frame("all", f"{timestamp}_result.jpg", annotated)
        elif self.save_failed_frames and not result["target_found"]:
            # Giữ lại ảnh không thấy bia để chỉnh ngưỡng màu/hình dạng cho đúng hiện trường
            self._save_frame(
                "not_found", f"{timestamp}.jpg", photo_frame, MAX_FAILED_FRAMES
            )

        bar_cm = self.params.get("bar_thickness_cm", 0)
        self.finished.emit(
            {
                "time_str": datetime.now().strftime("%H:%M:%S"),
                "target_name": label,
                "label": label,
                "verdict": result["verdict"],
                "horizontal": result["horizontal"],
                "vertical": result["vertical"],
                "dx": result["dx"],
                "dy": result["dy"],
                "offset_text": self.recognition_module.offset_text(result, bar_cm),
                "unit_px": result["unit_px"],
                "target_found": result["target_found"],
                "reason": result["reason"],
                "score": (
                    1
                    if result["verdict"] == self.recognition_module.VERDICT_CENTER
                    else 0
                ),
                "result_frame": annotated,
                "coords": result["aim"],
                "image_path": timestamp,
                "target_detected_raw": label,
            }
        )
