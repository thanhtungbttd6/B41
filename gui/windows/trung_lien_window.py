"""Trung Lien Window Controller."""

import logging
import time
from datetime import datetime

import cv2
import numpy as np
from PySide6.QtCore import QPoint, QTimer, Qt, Signal, Slot
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QInputDialog,
    QLineEdit,
    QMainWindow,
    QMessageBox,
)

from core.database import DatabaseManager, save_shot_image
from utils.audio import AudioManager
from utils.camera import Camera, find_available_cameras
from utils.display import display_target_name
from utils.weapons import WEAPON_TRUNG_LIEN

from ..ui.ui_trung_lien import TrungLienGui

logger = logging.getLogger(__name__)


class TrungLienWindow(QMainWindow):
    """Cửa sổ giao diện Trung liên: camera, zoom, hiệu chỉnh tâm, bắn đơn/liên thanh."""

    WEAPON = WEAPON_TRUNG_LIEN

    # Gửi ảnh đến worker nhận diện (phát một và từng viên của loạt liên thanh)
    request_processing = Signal(np.ndarray, object, str)

    # Khoảng cho phép của số viên TỐI ĐA mỗi loạt (chống đè cò). Giá trị thực tế do người dùng
    # chọn trong Cài đặt (khóa "burst_max_shots"). Bóp nhanh vẫn có thể chỉ ra 1 viên.
    MAX_BURST_SHOTS = 7
    MIN_BURST_SHOTS = 2
    # Độ trễ tối đa (giây) của giao diện so với lúc nhấn cò mà vẫn tính nhịp từ lúc nhấn
    MAX_START_LAG = 0.25
    # Chu kỳ kiểm tra thời điểm bắn của liên thanh (ms)
    BURST_TICK_MS = 5

    def __init__(
        self,
        config=None,
        trigger=None,
        db: DatabaseManager = None,
        audio_manager: AudioManager | None = None,
    ):
        super().__init__()

        self.config = config or {}
        self.bt_trigger = trigger
        self.db = db
        self.gui = TrungLienGui(self.config)

        self.setWindowTitle("LUYỆN TẬP TRUNG LIÊN")
        self.setMinimumSize(1100, 720)
        self.setCentralWidget(self.gui)

        self.back_button = self.gui.back_button

        # --- TRẠNG THÁI CAMERA (logic giống PracticeWindow) ---
        self.cam = None
        self.final_size = (480, 640)
        self.zoom_level = 1.0
        self.calibrated_center = None
        self.is_camera_connected = False
        self.frame_read_failures = 0
        self.FRAME_FAILURE_THRESHOLD = 3

        self.clean_zoomed_frame_for_processing = None
        self.shot_point_on_zoomed_frame = None

        self.video_timer = QTimer(self)

        # --- TRẠNG THÁI BẮN ---
        # Dùng chung một AudioManager với màn hình B41 (cùng kênh âm thanh)
        self.audio_manager = audio_manager or AudioManager()
        self._screen_active = False

        # Mã phát bắn đơn đang chờ kết quả nhận diện (None = không chờ)
        self._last_single_timestamp = None

        # --- PHIÊN BẮN ---
        self.active_session_id = None
        self.is_session_active = False
        self.shot_counter = 0
        # Phát bắn đơn đã gửi nhận diện nhưng chưa có kết quả: {timestamp: id phiên}
        self._pending_shots = {}
        # Số thứ tự loạt của từng viên đang chờ kết quả: {timestamp: số loạt}
        self._pending_burst_no = {}
        # Số loạt liên thanh đã bắn trong phiên hiện tại
        self._burst_counter = 0
        # Phiên mà loạt liên thanh hiện tại thuộc về (None = không lưu)
        self._burst_session_id = None
        # Các viên của loạt vừa bắn đang chờ/đã có kết quả nhận diện: {timestamp: shot}
        self._burst_shots_by_ts = {}
        # Còn chờ đọc kết quả của loạt vừa bắn (mỗi loạt chỉ đọc 1 lần)
        self._burst_announce_pending = False

        # Các phát đã chụp của loạt bắn hiện tại
        self.shot_results = []
        self.current_shot_index = -1

        # Trạng thái loạt bắn liên thanh
        self._burst_active = False
        self._burst_interval = 0.0
        self._burst_start_time = 0.0
        self._burst_press_ts = None  # mốc nhấn cò đo tại luồng nghe phím
        self._burst_limit = self.MAX_BURST_SHOTS  # số viên tối đa của loạt đang bắn
        self._burst_target = None  # đã nhả cò nhưng còn phải bắn nốt đến số viên này
        self._burst_shots_fired = 0
        self.burst_timer = QTimer(self)
        self.burst_timer.setTimerType(Qt.PreciseTimer)
        self.burst_timer.setInterval(self.BURST_TICK_MS)
        self.burst_timer.timeout.connect(self._on_burst_tick)

        # --- KẾT NỐI TÍN HIỆU CAMERA ---
        self.video_timer.timeout.connect(self.update_frame)
        self.gui.calibrate_button.clicked.connect(self.toggle_calibration_mode)
        self.gui.zoom_slider.valueChanged.connect(self.on_zoom_changed)

        self.gui.camera_selector.currentIndexChanged.connect(self.on_camera_selected)
        self.gui.refresh_button.clicked.connect(self.refresh_camera_list)
        self.gui.camera_view_label.clicked.connect(self.set_new_center)

        # --- KẾT NỐI PHIÊN BẮN ---
        self.gui.session_button.clicked.connect(self.toggle_session)
        self.gui.soldier_selector.currentIndexChanged.connect(self.reset_ui_state)
        self.gui.burst_switch.toggled.connect(self._update_session_ui)
        self.populate_soldier_selector()
        self._update_session_ui()

        # --- KẾT NỐI ĐIỀU HƯỚNG ẢNH KẾT QUẢ ---
        self.gui.prev_shot_button.clicked.connect(self.show_previous_shot)
        self.gui.next_shot_button.clicked.connect(self.show_next_shot)

        logger.info("Đã khởi tạo giao diện Trung liên.")

    # ==============================================
    # CAMERA SELECTION
    # ==============================================

    def on_camera_selected(self, index):
        cam_idx = self.gui.camera_selector.currentData()
        if cam_idx is None:
            return
        if (
            self.cam
            and hasattr(self.cam, "index")
            and self.cam.index == cam_idx
            and self.cam.isOpened()
        ):
            return
        logger.info(f"Trung liên: người dùng chọn chuyển sang Camera {cam_idx}")
        self.connect_camera(cam_idx)
        self.config["camera_index"] = cam_idx

    def refresh_camera_list(self):
        logger.info("Trung liên: đang làm mới danh sách camera...")
        self.gui.camera_selector.blockSignals(True)
        self.gui.camera_selector.clear()

        available_indexes = find_available_cameras()

        if not available_indexes:
            self.gui.camera_selector.addItem("Không tìm thấy Camera", None)
            self.disconnect_camera("Không tìm thấy thiết bị nào")
        else:
            target_index = self.config.get("camera_index", 0)
            best_match_index = 0

            for i, cam_idx in enumerate(available_indexes):
                display_name = f"Camera {cam_idx}"
                self.gui.camera_selector.addItem(display_name, cam_idx)
                if cam_idx == target_index:
                    best_match_index = i

            self.gui.camera_selector.setCurrentIndex(best_match_index)
            selected_cam_idx = self.gui.camera_selector.itemData(best_match_index)
            self.connect_camera(selected_cam_idx)

        self.gui.camera_selector.blockSignals(False)

    def start_camera(self):
        logger.info("Màn hình Trung liên: kích hoạt camera và trigger...")
        self._screen_active = True
        if self.bt_trigger:
            self.bt_trigger.activate()
        if not self.is_session_active:
            self.populate_soldier_selector()
        self.refresh_camera_list()

    # ==============================================
    # CAMERA CONNECTION
    # ==============================================

    def connect_camera(self, index):
        self.disconnect_camera()

        logger.info(f"Trung liên: đang thử kết nối camera index {index}...")
        self.cam = Camera(index)

        if not self.cam.isOpened():
            logger.error(f"Lỗi driver camera {index}.")
            self.gui.clear_video_feed(f"Lỗi kết nối Camera {index}")
            return

        attempts = 0
        success = False
        while attempts < 10:
            ret, frame = self.cam.read()
            if ret and frame is not None:
                success = True
                break
            time.sleep(0.2)
            attempts += 1

        if success:
            self.is_camera_connected = True
            self.video_timer.start(30)
            logger.info(f"Trung liên: kết nối thành công Camera {index}")
        else:
            logger.error(f"Camera {index} mở được nhưng không trả về hình ảnh.")
            self.disconnect_camera("Camera không phản hồi hình ảnh")

    def disconnect_camera(self, message="Vui lòng chọn camera"):
        self._finish_burst()
        self.video_timer.stop()
        if self.cam:
            self.cam.release()
        self.cam = None
        self.is_camera_connected = False
        self.gui.clear_video_feed(message)
        logger.info(f"Trung liên: đã ngắt kết nối camera. Lý do: {message}")

    # ==============================================
    # FRAME PROCESSING
    # ==============================================

    def update_frame(self):
        if not (self.cam and self.cam.isOpened()):
            return

        ret, frame = self.cam.read()
        if not ret or frame is None:
            self.frame_read_failures += 1
            if self.frame_read_failures > self.FRAME_FAILURE_THRESHOLD:
                self.disconnect_camera(
                    "Mất kết nối với camera...\nVui lòng kiểm tra và nhấn 'Làm mới'."
                )
            return

        self.frame_read_failures = 0
        if not self.is_camera_connected:
            self.is_camera_connected = True

        processed_frame = self.crop_and_resize_frame(frame)
        if processed_frame is None:
            return

        self.clean_zoomed_frame_for_processing = self.apply_digital_zoom(
            processed_frame, self.zoom_level
        )

        point_to_draw = None
        h_orig, w_orig, _ = processed_frame.shape
        h_zoom, w_zoom, _ = self.clean_zoomed_frame_for_processing.shape

        if self.calibrated_center:
            cx, cy = self.calibrated_center
            start_x_on_orig = (w_orig - int(w_orig / self.zoom_level)) // 2
            start_y_on_orig = (h_orig - int(h_orig / self.zoom_level)) // 2

            if cx >= start_x_on_orig and cy >= start_y_on_orig:
                zoomed_cx = int((cx - start_x_on_orig) * self.zoom_level)
                zoomed_cy = int((cy - start_y_on_orig) * self.zoom_level)
                if zoomed_cx < w_zoom and zoomed_cy < h_zoom:
                    point_to_draw = (zoomed_cx, zoomed_cy)
        else:
            point_to_draw = (w_zoom // 2, h_zoom // 2)

        self.shot_point_on_zoomed_frame = point_to_draw

        frame_to_display = self.clean_zoomed_frame_for_processing.copy()
        if self.shot_point_on_zoomed_frame:
            cv2.drawMarker(
                frame_to_display,
                self.shot_point_on_zoomed_frame,
                (0, 0, 255),
                cv2.MARKER_CROSS,
                15,
                1,
            )

        self.gui.display_frame(frame_to_display)

    def crop_and_resize_frame(self, frame):
        h, w, _ = frame.shape
        target_aspect_ratio = 3.0 / 4.0
        new_w = int(h * target_aspect_ratio)
        start_x = (w - new_w) // 2 if w > new_w else 0
        cropped_frame = frame[:, start_x : start_x + new_w]
        return cv2.resize(cropped_frame, self.final_size, interpolation=cv2.INTER_AREA)

    def apply_digital_zoom(self, frame, zoom):
        if frame is None or zoom <= 1.0:
            return frame
        h, w, _ = frame.shape
        crop_w, crop_h = int(w / zoom), int(h / zoom)
        start_x, start_y = (w - crop_w) // 2, (h - crop_h) // 2
        cropped = frame[start_y : start_y + crop_h, start_x : start_x + crop_w]
        return cv2.resize(cropped, (w, h), interpolation=cv2.INTER_CUBIC)

    # ==============================================
    # CALIBRATION & ZOOM
    # ==============================================

    def toggle_calibration_mode(self):
        is_calibrating = not self.gui.camera_view_label._is_calibrating
        self.gui.camera_view_label.set_calibration_mode(is_calibrating)
        self.gui.calibrate_button.setText("Hủy" if is_calibrating else "Hiệu chỉnh tâm")

    def set_new_center(self, click_pos: QPoint):
        widget_size = self.gui.camera_view_label.size()
        img_w, img_h = self.final_size
        scale = min(widget_size.width() / img_w, widget_size.height() / img_h)
        display_w, display_h = int(img_w * scale), int(img_h * scale)
        offset_x, offset_y = (widget_size.width() - display_w) // 2, (
            widget_size.height() - display_h
        ) // 2
        if not (
            offset_x <= click_pos.x() < offset_x + display_w
            and offset_y <= click_pos.y() < offset_y + display_h
        ):
            return
        click_on_display_x = click_pos.x() - offset_x
        click_on_display_y = click_pos.y() - offset_y
        click_on_zoomed_image_x = int(click_on_display_x / scale)
        click_on_zoomed_image_y = int(click_on_display_y / scale)
        start_x_on_original = (img_w - int(img_w / self.zoom_level)) // 2
        start_y_on_original = (img_h - int(img_h / self.zoom_level)) // 2
        final_img_x = int(
            start_x_on_original + (click_on_zoomed_image_x / self.zoom_level)
        )
        final_img_y = int(
            start_y_on_original + (click_on_zoomed_image_y / self.zoom_level)
        )
        self.calibrated_center = (final_img_x, final_img_y)
        self.toggle_calibration_mode()

    def on_zoom_changed(self, value):
        self.zoom_level = value / 10.0

    # ==============================================
    # SHOOTING: TRIGGER HANDLERS
    # ==============================================

    def _can_shoot(self) -> bool:
        """Kiểm tra điều kiện để chụp một phát."""
        if not self._screen_active:
            return False
        if not self.is_camera_connected:
            logger.warning("Trung liên: bắn bị chặn vì camera chưa kết nối.")
            return False
        if self.clean_zoomed_frame_for_processing is None:
            logger.error("Trung liên: chưa có khung hình sạch để chụp.")
            return False
        return True

    @Slot()
    def on_trigger_single(self):
        """Bóp cò ở chế độ bắn đơn (Liên thanh TẮT): chụp 1 phát, nhận diện, báo kết quả."""
        if self.gui.is_burst_enabled() or self._burst_active:
            return
        if not self._can_shoot():
            return

        self.shot_results = []
        self.current_shot_index = -1
        self._last_single_timestamp = None
        self._burst_shots_by_ts = {}
        self.gui.target_name_label.setText("Tên mục tiêu: --")
        self.gui.score_label.setText("Kết quả: --")

        if not self._capture_shot(single=True):
            return

        shot = self.shot_results[-1]
        self._last_single_timestamp = shot["timestamp"]
        if self.is_session_active:
            self._pending_shots[shot["timestamp"]] = self.active_session_id
        # Gửi bản sao để worker không vẽ đè lên ảnh sạch đã lưu
        self.request_processing.emit(
            shot["frame"].copy(), shot["point"], shot["timestamp"]
        )

    @Slot(dict)
    def on_processing_finished(self, result):
        """Nhận kết quả nhận diện của phát bắn đơn và đọc thông báo Trúng/Trượt."""
        # Luôn ghi vào phiên trước (kể cả kết quả của phát cũ đã bị phát mới thay thế)
        # để không bỏ sót phát nào và không treo trạng thái "đang xử lý".
        self._record_single_shot(result)

        if not self._screen_active:
            return

        # Kết quả của một viên thuộc loạt liên thanh: hiển thị từng viên,
        # cả loạt có kết quả mới đọc thông báo một lần
        if result.get("image_path") in self._burst_shots_by_ts:
            self._on_burst_shot_result(result)
            return

        # Bỏ qua kết quả không phải của phát bắn đơn hiện tại
        # (kết quả của B41, của phát cũ, hoặc khi đã chuyển sang liên thanh)
        if (
            self._last_single_timestamp is None
            or result.get("image_path") != self._last_single_timestamp
        ):
            return

        score = result.get("score", 0)
        if score == 1:
            self.audio_manager.enqueue_sounds(["hit"])
            score_text = "TRÚNG"
        else:
            self.audio_manager.enqueue_sounds(["miss"])
            score_text = "TRƯỢT"

        self.gui.target_name_label.setText(
            f"Tên mục tiêu: {display_target_name(result.get('target_name'))}"
        )
        self.gui.score_label.setText(f"Kết quả: {score_text}")

        result_frame = result.get("result_frame")
        if result_frame is not None:
            self.gui.show_result_image(result_frame)

    def burst_max_shots(self) -> int:
        """Số viên tối đa mỗi loạt theo Cài đặt (2-7)."""
        try:
            value = int(self.config.get("burst_max_shots", self.MAX_BURST_SHOTS))
        except (TypeError, ValueError):
            value = self.MAX_BURST_SHOTS
        return max(self.MIN_BURST_SHOTS, min(self.MAX_BURST_SHOTS, value))

    @Slot(float)
    def on_trigger_pressed(self, press_ts: float = 0.0):
        """Bắt đầu đè cò: nếu Liên thanh BẬT thì khởi động loạt bắn."""
        if not self._screen_active:
            return
        if not self.gui.is_burst_enabled() or self._burst_active:
            return
        if not self._can_shoot():
            return
        self._start_burst(press_ts)

    @Slot(float)
    def on_trigger_released(self, release_ts: float = 0.0):
        """Nhả cò: chốt số viên theo thời gian giữ cò thật rồi kết thúc loạt bắn."""
        if not self._burst_active:
            return
        self._settle_burst_on_release(release_ts)

    def _expected_shots_for_hold(self, hold_seconds: float) -> int:
        """Số viên ứng với thời gian giữ cò: viên đầu ngay khi bóp, các viên sau theo nhịp bắn,
        tối đa _burst_limit. Bóp nhanh hơn một nhịp thì chỉ ra 1 viên."""
        by_hold = int(max(0.0, hold_seconds) / self._burst_interval) + 1
        return max(1, min(self._burst_limit, by_hold))

    def _settle_burst_on_release(self, release_ts: float):
        """Chốt số viên của loạt khi nhả cò, dựa trên thời gian giữ cò đo tại luồng nghe phím.

        - Bắn thừa (tín hiệu nhả xếp hàng chậm ở luồng giao diện): bỏ bớt viên thừa.
        - Bắn thiếu (giao diện bận chưa kịp tick): để loạt chạy tiếp theo đúng nhịp cho đến
          khi đủ số viên rồi mới dừng, không bắn dồn các viên cùng lúc.
        """
        # Thời gian giữ cò thật = mốc nhả - mốc nhấn (cùng đồng hồ perf_counter, cùng đo tại
        # luồng nghe phím). Thiếu mốc nhả (tín hiệu cũ) thì tạm lấy thời điểm hiện tại.
        press = (
            self._burst_press_ts
            if self._burst_press_ts is not None
            else self._burst_start_time
        )
        release = release_ts if release_ts > 0.0 else time.perf_counter()
        hold = release - press
        expected = self._expected_shots_for_hold(hold)
        fired = self._burst_shots_fired
        logger.info(
            f"Trung liên: giữ cò {hold * 1000:.0f} ms -> {expected} viên "
            f"(đã bắn {fired}, tối đa {self._burst_limit})."
        )

        if fired > expected:
            del self.shot_results[expected:]
            self._burst_shots_fired = expected
            self.current_shot_index = len(self.shot_results) - 1
            self._refresh_result_view()
            fired = expected

        if fired >= expected:
            logger.info(f"Trung liên: kết thúc loạt bắn ({fired} viên).")
            self._finish_burst()
        else:
            # Chưa đủ số viên: để timer bắn nốt, _on_burst_tick sẽ tự kết thúc
            self._burst_target = expected

    # ==============================================
    # SHOOTING: BURST MECHANISM
    # ==============================================

    def _start_burst(self, press_ts: float = 0.0):
        rate = max(1, self.gui.rate_slider.value())  # viên/phút
        self._burst_interval = 60.0 / rate  # giây giữa hai viên
        self._burst_shots_fired = 0
        self._burst_limit = self.burst_max_shots()
        self._burst_target = None
        self._burst_active = True

        # Mốc nhấn cò thật (đo tại luồng nghe phím) luôn được dùng để tính thời gian giữ cò,
        # dù giao diện xử lý trễ bao lâu. Chỉ khi không có mốc hợp lệ mới lấy giờ hiện tại.
        now = time.perf_counter()
        if 0.0 < press_ts <= now:
            self._burst_press_ts = press_ts
        else:
            self._burst_press_ts = now
            press_ts = now

        # Nhịp bắn tính từ mốc nhấn thật nếu giao diện trễ không quá một nhịp (viên đầu
        # chỉ muộn tối đa một nhịp). Trễ hơn thì tính nhịp từ bây giờ để không bắn dồn
        # nhiều viên cùng lúc; số viên cuối cùng vẫn được chốt theo thời gian giữ thật.
        max_lag = min(self.MAX_START_LAG, self._burst_interval)
        self._burst_start_time = press_ts if now - press_ts <= max_lag else now

        self.shot_results = []
        self.current_shot_index = -1
        self._burst_session_id = (
            self.active_session_id if self.is_session_active else None
        )

        # Bỏ kết quả bắn đơn cũ và kết quả của loạt trước (nếu còn chờ) khỏi màn hình
        self._last_single_timestamp = None
        self._burst_shots_by_ts = {}
        self.audio_manager.stop_sequence()
        self.gui.target_name_label.setText("Tên mục tiêu: --")
        self.gui.score_label.setText("Kết quả: --")

        logger.info(
            f"Trung liên: bắt đầu loạt bắn {rate} viên/phút "
            f"(tối đa {self._burst_limit} viên)."
        )

        self.burst_timer.start()
        # Viên đầu tiên bắn ngay khi bóp cò
        self._on_burst_tick()

    def _on_burst_tick(self):
        """Bắn viên kế tiếp khi đến thời điểm tương ứng với tốc độ bắn.

        Dùng mốc thời gian tuyệt đối thay vì cộng dồn khoảng trễ của timer,
        nên tốc độ trung bình luôn đúng với giá trị trên thanh kéo.
        """
        if not self._burst_active:
            return

        elapsed = time.perf_counter() - self._burst_start_time
        shots_due = int(elapsed / self._burst_interval) + 1

        if (
            shots_due > self._burst_shots_fired
            and self._burst_shots_fired < self._burst_limit
        ):
            if self._capture_shot():
                self._burst_shots_fired += 1
            else:
                # Không chụp được (mất camera/khung hình) -> dừng loạt bắn
                self._finish_burst()
                return

        if (
            self._burst_target is not None
            and self._burst_shots_fired >= self._burst_target
        ):
            logger.info(
                f"Trung liên: kết thúc loạt bắn ({self._burst_shots_fired} viên)."
            )
            self._finish_burst()
            return

        if self._burst_shots_fired >= self._burst_limit:
            logger.info(
                f"Trung liên: đạt giới hạn {self._burst_limit} viên/loạt, "
                "bỏ qua phần đè cò còn lại."
            )
            self._finish_burst()

    def _finish_burst(self):
        """Dừng loạt bắn và lưu các viên đã bắn vào phiên (an toàn khi gọi nhiều lần)."""
        was_active = self._burst_active
        self.burst_timer.stop()
        self._burst_active = False
        self._burst_press_ts = None
        self._burst_target = None
        if was_active:
            self._dispatch_burst_for_recognition()

    # ==============================================
    # SHOOTING: CAPTURE & RESULT DISPLAY
    # ==============================================

    def _capture_shot(self, single=False) -> bool:
        """Chụp một phát: phát tiếng nổ, lưu khung hình sạch và hiển thị.

        single=True (bắn đơn): tiếng nổ phát trên kênh nối tiếp để thông báo
        Trúng/Trượt được đọc sau khi tiếng nổ kết thúc.
        single=False (liên thanh): phát tiếng nổ chồng lên nhau, không báo kết quả.
        """
        frame = self.clean_zoomed_frame_for_processing
        if frame is None:
            return False

        if single:
            shot_name = (
                "trung_lien_shot"
                if self.audio_manager.has_sound("trung_lien_shot")
                else "shot"
            )
            self.audio_manager.start_sequence([shot_name])
        else:
            self.audio_manager.play_trung_lien_shot()

        self.shot_results.append(
            {
                "frame": frame.copy(),  # ảnh sạch, dùng cho nhận diện
                "point": self.shot_point_on_zoomed_frame,
                "timestamp": datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:-3],
                "burst": not single,
            }
        )
        self.current_shot_index = len(self.shot_results) - 1
        self._refresh_result_view()
        return True

    @staticmethod
    def _render_shot_image(shot):
        """Ảnh của một phát: ảnh kết quả nhận diện nếu đã có, ngược lại vẽ dấu ngắm
        lên bản sao (không đụng tới ảnh sạch đã lưu)."""
        result_frame = shot.get("result_frame")
        if result_frame is not None:
            return result_frame.copy()
        image = shot["frame"].copy()
        if shot["point"]:
            cv2.drawMarker(
                image,
                shot["point"],
                (0, 0, 255),
                cv2.MARKER_CROSS,
                15,
                1,
            )
        return image

    def _refresh_result_view(self):
        """Hiển thị phát đang chọn lên khung kết quả và cập nhật điều hướng."""
        total = len(self.shot_results)
        if total == 0 or not (0 <= self.current_shot_index < total):
            self.gui.clear_result_image()
            return

        shot = self.shot_results[self.current_shot_index]
        self.gui.show_result_image(self._render_shot_image(shot))
        self.gui.set_shot_navigation(self.current_shot_index, total)
        if shot.get("burst"):
            self._show_burst_shot_labels(shot)

    def show_previous_shot(self):
        if self.current_shot_index > 0:
            self.current_shot_index -= 1
            self._refresh_result_view()

    def show_next_shot(self):
        if self.current_shot_index < len(self.shot_results) - 1:
            self.current_shot_index += 1
            self._refresh_result_view()

    # ==============================================
    # LIFECYCLE
    # ==============================================

    def shutdown_components(self):
        """Ngắt camera, tắt trigger và đưa giao diện về trạng thái ban đầu."""
        self._screen_active = False
        self._last_single_timestamp = None
        self._finish_burst()
        self._pending_shots.clear()
        self._pending_burst_no.clear()
        self._burst_shots_by_ts = {}
        self.audio_manager.stop_sequence()
        self.disconnect_camera("Camera Trung liên chưa được kết nối")
        if self.bt_trigger:
            self.bt_trigger.deactivate()
        self.reset_ui_state()

    def reset_ui_state(self, *_):
        """Đưa giao diện về trạng thái ban đầu."""
        self.shot_results = []
        self.current_shot_index = -1
        self._burst_shots_by_ts = {}

        self.gui.target_name_label.setText("Tên mục tiêu: --")
        self.gui.score_label.setText("Kết quả: --")

        self.gui.clear_result_image()

    # ==============================================
    # PHIÊN BẮN & NGƯỜI BẮN
    # ==============================================

    def _trainee_term(self) -> str:
        return self.config.get("labels", {}).get("trainee", "Chiến sĩ")

    def populate_soldier_selector(self):
        """Nạp danh sách người bắn từ cơ sở dữ liệu (giữ lại người đang chọn)."""
        if self.db is None:
            return
        previous = self.gui.soldier_selector.currentData()
        previous_id = previous.get("id") if isinstance(previous, dict) else None

        self.gui.soldier_selector.blockSignals(True)
        self.gui.soldier_selector.clear()
        soldiers = self.db.get_all_soldiers()

        if soldiers:
            select_index = 0
            for index, soldier in enumerate(soldiers):
                name = soldier.get("name") or "Không tên"
                class_name = soldier.get("class_name")
                text = f"{name}  -  {class_name}" if class_name else name
                self.gui.soldier_selector.addItem(text, userData=soldier)
                if soldier.get("id") == previous_id:
                    select_index = index
            self.gui.soldier_selector.setCurrentIndex(select_index)
        else:
            prompt = self.config.get("labels", {}).get(
                "practice_no_trainees_in_selector", "Chưa có {trainee} nào"
            )
            self.gui.soldier_selector.addItem(
                prompt.format(trainee=self._trainee_term().lower())
            )
        self.gui.soldier_selector.blockSignals(False)

    def toggle_session(self):
        if self.is_session_active:
            self._end_session()
        else:
            self._start_session()

    def _start_session(self):
        if not self.is_camera_connected:
            QMessageBox.warning(
                self,
                "Chưa kết nối Camera",
                "Vui lòng kết nối camera USB và chờ tín hiệu hiển thị "
                "trước khi bắt đầu.",
            )
            return

        soldier = self.gui.soldier_selector.currentData()
        if not isinstance(soldier, dict):
            prompt = self.config.get("labels", {}).get(
                "practice_select_trainee_first",
                "Vui lòng chọn một {trainee} trước khi bắt đầu.",
            )
            QMessageBox.warning(
                self,
                self._trainee_term(),
                prompt.format(trainee=self._trainee_term().lower()),
            )
            return

        session_id = self.db.create_session(soldier["id"], weapon=self.WEAPON)
        if not session_id:
            QMessageBox.critical(
                self, "Lỗi dữ liệu", "Không thể tạo phiên tập mới trong cơ sở dữ liệu."
            )
            return

        self.active_session_id = session_id
        self.is_session_active = True
        self.shot_counter = 0
        self._burst_counter = 0
        self._pending_shots.clear()
        self._pending_burst_no.clear()
        self.reset_ui_state()
        logger.info(f"Trung liên: bắt đầu phiên ID {session_id} cho người bắn ID {soldier['id']}")
        self._update_session_ui()

    def _end_session(self):
        if self._pending_shots or self._burst_active:
            QMessageBox.information(
                self,
                "Đang xử lý",
                "Phát bắn vừa rồi đang được xử lý.\nVui lòng chờ vài giây rồi kết thúc.",
            )
            return

        shot_count = self.db.get_shot_count_for_session(self.active_session_id)

        if shot_count == 0:
            box = QMessageBox(self)
            box.setWindowTitle("Xác nhận Kết thúc")
            box.setText("Bạn chưa thực hiện phát bắn nào.")
            box.setInformativeText("Bạn có muốn kết thúc và xóa luôn phiên tập này?")
            box.setIcon(QMessageBox.Question)
            delete_button = box.addButton("Kết thúc và Xóa", QMessageBox.DestructiveRole)
            box.addButton("Hủy", QMessageBox.RejectRole)
            box.exec()
            if box.clickedButton() != delete_button:
                return
            self.db.delete_session(self.active_session_id)
            logger.info(f"Đã xóa phiên trống ID {self.active_session_id}")
            self._finalize_session()
            return

        soldier = self.gui.soldier_selector.currentData()
        soldier_id = soldier["id"] if isinstance(soldier, dict) else None
        default_name = f"Phiên tập #{self.active_session_id}"

        while True:
            name, ok = QInputDialog.getText(
                self,
                "Đặt tên Phiên tập",
                "Nhập tên để lưu lại phiên tập này:",
                QLineEdit.Normal,
                default_name,
            )
            if not ok:
                return  # Hủy: tiếp tục phiên
            final_name = name.strip() or default_name
            if self.db.session_name_exists(
                final_name,
                soldier_id=soldier_id,
                exclude_session_id=self.active_session_id,
            ):
                QMessageBox.warning(
                    self,
                    "Tên bị trùng",
                    f"{self._trainee_term()} này đã có phiên tập tên '{final_name}'."
                    "\nVui lòng chọn một tên khác.",
                )
                default_name = final_name
                continue
            self.db.update_session_name(self.active_session_id, final_name)
            self._finalize_session()
            return

    def _finalize_session(self):
        self.db.end_session(self.active_session_id)
        logger.info(f"Trung liên: đã kết thúc phiên ID {self.active_session_id}")
        self.is_session_active = False
        self.active_session_id = None
        self.shot_counter = 0
        self._burst_counter = 0
        self._pending_shots.clear()
        self._pending_burst_no.clear()
        self._update_session_ui()

    def _update_session_ui(self, *_):
        """Đồng bộ nút/nhãn với trạng thái phiên (đang bắn hoặc chưa bắt đầu)."""
        active = self.is_session_active
        button = self.gui.session_button
        button.setText("KẾT THÚC" if active else "BẮT ĐẦU")
        button.setObjectName("danger" if active else "")
        button.style().unpolish(button)
        button.style().polish(button)

        self.gui.back_button.setEnabled(not active)
        self.gui.soldier_selector.setEnabled(not active)

        if not active:
            text = "Chưa bắt đầu phiên - kết quả không được lưu"
        else:
            text = f"Đang ghi phiên - đã lưu {self.shot_counter} phát"
        self.gui.session_status_label.setText(text)

    def _record_single_shot(self, result: dict):
        """Lưu kết quả của một phát bắn đơn vào phiên (nếu phát này thuộc một phiên)."""
        session_id = self._pending_shots.pop(result.get("image_path"), None)
        burst_no = self._pending_burst_no.pop(result.get("image_path"), None)
        if session_id is None or self.db is None:
            return
        if result.get("target_detected_raw") == "ERROR":
            logger.warning("Bỏ qua phát bắn bị lỗi model AI, không lưu vào phiên.")
            return

        self.shot_counter += 1
        image_path = save_shot_image(
            session_id, self.shot_counter, result.get("result_frame")
        )
        self.db.add_shot(
            session_id=session_id,
            shot_number=self.shot_counter,
            target_detected=result.get("target_detected_raw"),
            score=1 if result.get("score") == 1 else 0,
            coords=result.get("coords"),
            image_path=image_path,
            burst_id=burst_no,
        )
        self._update_session_ui()

    def _dispatch_burst_for_recognition(self):
        """Gửi lần lượt các viên của loạt vừa kết thúc sang worker để nhận diện.

        Gửi sau khi loạt kết thúc để việc nhận diện không làm lệch nhịp bắn.
        Kết quả về theo đúng thứ tự; mỗi viên thuộc phiên (nếu có) sẽ được lưu
        khi có kết quả, cùng đường lưu với phát bắn đơn.
        """
        session_id = self._burst_session_id
        self._burst_session_id = None
        shots = list(self.shot_results)
        if not shots:
            return

        self._burst_shots_by_ts = {}
        self._burst_announce_pending = True
        in_session = session_id is not None and self.db is not None
        if in_session:
            self._burst_counter += 1
        for shot in shots:
            self._burst_shots_by_ts[shot["timestamp"]] = shot
            shot["pending"] = True
            if in_session:
                self._pending_shots[shot["timestamp"]] = session_id
                self._pending_burst_no[shot["timestamp"]] = self._burst_counter

        logger.info(
            f"Trung liên: gửi {len(shots)} viên liên thanh đi nhận diện"
            f"{' (lưu vào phiên ' + str(session_id) + ')' if session_id else ''}."
        )
        self._refresh_result_view()

        for shot in shots:
            # Gửi bản sao để worker không vẽ đè lên ảnh sạch
            self.request_processing.emit(
                shot["frame"].copy(), shot["point"], shot["timestamp"]
            )

    def _on_burst_shot_result(self, result: dict):
        """Nhận kết quả nhận diện của một viên liên thanh và cập nhật màn hình."""
        shot = self._burst_shots_by_ts.get(result.get("image_path"))
        if shot is None:
            return
        shot["pending"] = False
        shot["result"] = {
            "target_name": result.get("target_name"),
            "score": result.get("score", 0),
            "error": result.get("target_detected_raw") == "ERROR",
        }
        if not shot["result"]["error"] and result.get("result_frame") is not None:
            shot["result_frame"] = result["result_frame"]

        # Cập nhật ngay nếu đang xem đúng viên này (hoặc để cập nhật tổng loạt)
        if self.shot_results and 0 <= self.current_shot_index < len(self.shot_results):
            self._refresh_result_view()

        self._announce_burst_result_if_done()

    def _announce_burst_result_if_done(self):
        """Khi cả loạt đã có kết quả thì đọc 1 lần: trượt, hoặc 'trúng X trên Y'."""
        if not self._burst_announce_pending:
            return
        batch = list(self._burst_shots_by_ts.values())
        if not batch or any(shot.get("result") is None for shot in batch):
            return
        self._burst_announce_pending = False

        valid = [shot for shot in batch if not shot["result"]["error"]]
        if not valid:
            return
        hits = sum(1 for shot in valid if shot["result"]["score"] == 1)
        sounds = self.audio_manager.build_burst_announcement(hits, len(valid))
        if sounds:
            self.audio_manager.enqueue_sounds(sounds)

    def _burst_summary(self):
        """(số viên trúng, số viên đã có kết quả hợp lệ, tổng số viên) của loạt hiện tại."""
        shots = [x for x in self.shot_results if x.get("burst")]
        done = [x for x in shots if x.get("result") and not x["result"]["error"]]
        hits = sum(1 for x in done if x["result"]["score"] == 1)
        return hits, len(done), len(shots)

    def _show_burst_shot_labels(self, shot):
        """Hiển thị tên mục tiêu/kết quả của viên đang xem trong loạt liên thanh."""
        result = shot.get("result")
        if result is None:
            self.gui.target_name_label.setText("Tên mục tiêu: --")
            text = "Đang nhận diện..." if shot.get("pending") else "--"
            self.gui.score_label.setText(f"Kết quả: {text}")
            return

        if result["error"]:
            self.gui.target_name_label.setText("Tên mục tiêu: --")
            self.gui.score_label.setText("Kết quả: Lỗi model AI")
            return

        hits, done, total = self._burst_summary()
        score_text = "TRÚNG" if result["score"] == 1 else "TRƯỢT"
        self.gui.target_name_label.setText(
            f"Tên mục tiêu: {display_target_name(result.get('target_name'))}"
        )
        summary = f" (loạt: {hits}/{total} trúng)" if done == total else ""
        self.gui.score_label.setText(f"Kết quả: {score_text}{summary}")

    def abort_session_on_exit(self):
        """Gọi khi đóng ứng dụng: xóa phiên trống, giữ phiên đã có phát bắn."""
        if self.is_session_active and self.active_session_id and self.db is not None:
            if self.db.get_shot_count_for_session(self.active_session_id) == 0:
                self.db.delete_session(self.active_session_id)
        self.is_session_active = False
        self.active_session_id = None
