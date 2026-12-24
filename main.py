# file: main.py
import json
import logging
import multiprocessing
import os
import shutil
import sys
import torchvision

from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QInputDialog,
    QMainWindow,
    QMessageBox,
    QProxyStyle,
    QStackedWidget,
    QStyleFactory,
)

# Bắt buộc thêm đoạn này để ép Python in toàn bộ log INFO ra terminal
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(message)s",
    datefmt="%H:%M:%S",
    stream=sys.stdout,
)

from PySide6.QtCore import QThread, Signal
from PySide6.QtGui import QColor, QFont, QIcon, QPalette

from config import APP_DATA_DIR
from core.database import DatabaseManager
from core.triggers import BluetoothTrigger
from core.worker import ProcessingWorker
from gui.windows.settings_dialog import SettingsDialog
from gui.windows.main_menu_window import MainMenuWindow
from gui.windows.manage_window import ManageWindow
from gui.windows.practice_window import PracticeWindow
from gui.windows.trung_lien_window import TrungLienWindow
from utils.audio import AudioManager
from utils.branding import save_config
from utils.license_manager import verify_key
from utils.resource_path import resource_path
from utils.weapons import MODEL_KEYS, WEAPON_B41, WEAPON_TRUNG_LIEN

log_file_path = os.path.join(APP_DATA_DIR, "app_log.txt")
root_logger = logging.getLogger()
root_logger.setLevel(logging.INFO)

file_handler = logging.FileHandler(log_file_path, encoding="utf-8")
file_handler.setLevel(logging.INFO)
formatter = logging.Formatter("%(asctime)s [%(levelname)s] (%(name)s) - %(message)s")
file_handler.setFormatter(formatter)
root_logger.addHandler(file_handler)

logging.info("--- Application Started ---")

# --- GIAO DIỆN SÁNG (LIGHT THEME) ---
GLOBAL_STYLESHEET = """
    QWidget {
        color: #1e293b;
        font-family: 'Segoe UI', sans-serif;
    }
    QMessageBox {
        background-color: #ffffff;
    }
    QMessageBox QLabel {
        color: #1e293b;
    }
    QMessageBox QPushButton {
        background-color: #f1f5f9;
        color: #1e293b;
        border: 1px solid #cbd5e1;
        border-radius: 4px;
        padding: 5px 15px;
        min-width: 60px;
    }
    QMessageBox QPushButton:hover {
        background-color: #e2e8f0;
    }
    QLineEdit {
        background-color: #ffffff;
        color: #1e293b;
        border: 1px solid #cbd5e1;
        border-radius: 4px;
        padding: 5px;
        selection-background-color: #0ea5e9;
        selection-color: white;
    }
    QComboBox {
        background-color: #ffffff;
        color: #1e293b;
        border: 1px solid #cbd5e1;
        border-radius: 4px;
        padding: 5px;
    }
    QComboBox::drop-down {
        border: none;
        width: 20px;
    }
    QComboBox QAbstractItemView {
        background-color: #ffffff;
        color: #1e293b;
        selection-background-color: #0ea5e9;
        selection-color: white;
        border: 1px solid #cbd5e1;
    }
    QScrollBar:vertical {
        border: none;
        background: #f8fafc;
        width: 10px;
        margin: 0px;
    }
    QScrollBar::handle:vertical {
        background: #cbd5e1;
        min-height: 20px;
        border-radius: 5px;
    }
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
        height: 0px;
    }
"""


def check_or_request_license() -> bool:
    license_file_path = os.path.join(APP_DATA_DIR, "license.key")
    if os.path.exists(license_file_path):
        try:
            with open(license_file_path, "r", encoding="utf-8") as f:
                key = f.read().strip()
            if verify_key(key):
                logging.info("License hợp lệ.")
                return True
            else:
                logging.warning("License không hợp lệ hoặc đã hết hạn.")
                os.remove(license_file_path)
        except Exception as e:
            logging.error(f"Lỗi đọc file license: {e}")

    while True:
        key, ok = QInputDialog.getText(
            None, "Yêu cầu Kích hoạt", "Vui lòng nhập License Key để tiếp tục:"
        )
        if not ok:
            return False
        if verify_key(key):
            try:
                with open(license_file_path, "w", encoding="utf-8") as f:
                    f.write(key)
                QMessageBox.information(
                    None, "Thành công", "Kích hoạt phần mềm thành công!"
                )
                return True
            except Exception as e:
                QMessageBox.critical(None, "Lỗi", f"Không thể lưu license: {e}")
                return False
        else:
            QMessageBox.warning(
                None, "Lỗi", "License Key không hợp lệ. Vui lòng kiểm tra lại."
            )


class ApplicationController(QMainWindow):
    # Gửi đường dẫn file model mới sang worker của từng loại súng (chạy ở luồng riêng)
    b41_model_update_requested = Signal(str)
    trung_lien_model_update_requested = Signal(str)

    def __init__(self):
        super().__init__()
        self.config = self._load_config()
        self._settings_dialog = None
        self._ensure_assets_are_in_appdata()

        app_title = self.config.get("labels", {}).get("app_title", "Phần Mềm Bắn Súng")
        self.setWindowTitle(app_title)
        self.setStyleSheet(
            "background-color: #f8fafc;"
        )  # Màu nền sáng cho container chính

        # Cơ sở dữ liệu DÙNG CHUNG cho cả hai loại súng: một chiến sĩ luyện được cả hai
        self.db = DatabaseManager()

        # Mỗi loại súng có worker nhận diện (model AI) riêng, cùng chạy trên một luồng
        self.processing_thread = QThread()
        self.b41_worker = ProcessingWorker(self.config, WEAPON_B41)
        self.trung_lien_worker = ProcessingWorker(self.config, WEAPON_TRUNG_LIEN)
        self.bt_trigger = BluetoothTrigger()

        self.processing_thread.setObjectName("ProcessingThread")
        self.b41_worker.moveToThread(self.processing_thread)
        self.trung_lien_worker.moveToThread(self.processing_thread)

        # Một AudioManager dùng chung (chung kênh âm thanh nối tiếp)
        self.audio_manager = AudioManager()

        self.main_menu = MainMenuWindow(self.config)
        self.practice_screen = PracticeWindow(
            worker=self.b41_worker,
            trigger=self.bt_trigger,
            config=self.config,
            db=self.db,
            audio_manager=self.audio_manager,
        )
        self.trung_lien_screen = TrungLienWindow(
            config=self.config,
            trigger=self.bt_trigger,
            db=self.db,
            audio_manager=self.audio_manager,
        )
        self.manage_screen = ManageWindow(self.config, self.db)

        self.stacked_widget = QStackedWidget()
        self.setCentralWidget(self.stacked_widget)
        self.stacked_widget.addWidget(self.main_menu)
        self.stacked_widget.addWidget(self.practice_screen)
        self.stacked_widget.addWidget(self.trung_lien_screen)
        self.stacked_widget.addWidget(self.manage_screen)
        self.connect_signals()

        self.processing_thread.start()
        self.bt_trigger.start_global_listener()

    def _load_config(self) -> dict:
        config_filename = "config.json"
        dest_path = os.path.join(APP_DATA_DIR, config_filename)
        if not os.path.exists(dest_path):
            source_path = resource_path(config_filename)
            if os.path.exists(source_path):
                try:
                    shutil.copyfile(source_path, dest_path)
                    logging.info(f"Đã khởi tạo config mặc định tại: {dest_path}")
                except Exception as e:
                    logging.error(f"Lỗi khởi tạo config: {e}")
        if os.path.exists(dest_path):
            try:
                with open(dest_path, "r", encoding="utf-8") as f:
                    config = json.load(f)
            except Exception as e:
                logging.error(f"Lỗi đọc config.json: {e}")
                return {}
            self._merge_new_default_keys(config, dest_path)
            return config
        return {}

    def _merge_new_default_keys(self, config: dict, dest_path: str):
        """
        Bổ sung vào config.json trong AppData những khóa mới có ở config mặc định
        (ví dụ công tắc lưu ảnh training sau khi cập nhật phần mềm).
        Giá trị người dùng đã chỉnh được giữ nguyên.
        """
        try:
            source_path = resource_path("config.json")
            if not os.path.exists(source_path):
                return
            with open(source_path, "r", encoding="utf-8") as f:
                defaults = json.load(f)
            added = [k for k in defaults if k not in config]
            if not added:
                return
            for key in added:
                config[key] = defaults[key]
            with open(dest_path, "w", encoding="utf-8") as f:
                json.dump(config, f, ensure_ascii=False, indent=4)
            logging.info(f"Đã bổ sung khóa mới vào config.json: {added}")
        except Exception as e:
            logging.error(f"Không thể bổ sung khóa config mới: {e}")

    def _ensure_assets_are_in_appdata(self):
        dest_assets_dir = os.path.join(APP_DATA_DIR, "assets")
        os.makedirs(dest_assets_dir, exist_ok=True)

        # Model AI của từng loại súng: chép model đóng gói sẵn nếu chưa có trong AppData
        for model_key in MODEL_KEYS.values():
            model_filename = self.config.get(model_key)
            if not model_filename:
                continue
            dest_model_path = os.path.join(APP_DATA_DIR, model_filename)
            if not os.path.exists(dest_model_path):
                source_model_path = resource_path(
                    os.path.join("assets", "models", model_filename)
                )
                if os.path.exists(source_model_path):
                    try:
                        shutil.copyfile(source_model_path, dest_model_path)
                    except Exception as e:
                        logging.error(f"Lỗi sao chép model: {e}")

        target_logos = ["logo_left.png", "logo_right.png"]
        for filename in target_logos:
            dest_path = os.path.join(dest_assets_dir, filename)
            if not os.path.exists(dest_path):
                source_path = resource_path(os.path.join("assets", filename))
                if os.path.exists(source_path):
                    try:
                        shutil.copyfile(source_path, dest_path)
                    except Exception as e:
                        logging.error(f"Lỗi khi copy {filename}: {e}")

    def connect_signals(self):
        self.main_menu.practice_button.clicked.connect(self.show_practice_screen)
        self.main_menu.trung_lien_button.clicked.connect(self.show_trung_lien_screen)
        self.main_menu.stats_button.clicked.connect(self.show_manage_screen)
        self.main_menu.settings_button.clicked.connect(self.open_settings)
        self.practice_screen.gui.back_button.clicked.connect(self.show_main_menu)
        self.trung_lien_screen.back_button.clicked.connect(self.show_main_menu)
        self.manage_screen.ui.back_button.clicked.connect(self.show_main_menu)
        self.main_menu.exit_button.clicked.connect(self.close)

        # Gửi ảnh đến worker nhận diện của ĐÚNG loại súng và nhận kết quả về đúng màn hình
        self.practice_screen.request_processing.connect(self.b41_worker.process_image)
        self.b41_worker.finished.connect(self.practice_screen.on_processing_finished)
        self.trung_lien_screen.request_processing.connect(
            self.trung_lien_worker.process_image
        )
        self.trung_lien_worker.finished.connect(
            self.trung_lien_screen.on_processing_finished
        )

        # Bóp cò: chỉ chuyển tín hiệu cho màn hình luyện tập đang mở
        self.bt_trigger.triggered.connect(self.on_trigger_single)
        self.bt_trigger.pressed.connect(self.on_trigger_pressed)
        self.bt_trigger.released.connect(self.on_trigger_released)

        # Cập nhật model AI: chọn file ở luồng giao diện, nạp model ở luồng worker
        self.b41_model_update_requested.connect(self.b41_worker.reload_model)
        self.trung_lien_model_update_requested.connect(
            self.trung_lien_worker.reload_model
        )
        self.b41_worker.model_update_finished.connect(self.on_model_update_finished)
        self.trung_lien_worker.model_update_finished.connect(
            self.on_model_update_finished
        )

    # ------------------------------------------------------------------
    # BÓP CÒ: định tuyến theo màn hình đang mở
    # ------------------------------------------------------------------
    def on_trigger_single(self):
        screen = self.stacked_widget.currentWidget()
        if screen is self.practice_screen:
            self.practice_screen.capture_photo()
        elif screen is self.trung_lien_screen:
            self.trung_lien_screen.on_trigger_single()

    # Mốc thời gian (perf_counter) đo tại luồng nghe phím phải được chuyển nguyên vẹn
    # sang màn hình Trung liên để tính đúng thời gian giữ cò.
    def on_trigger_pressed(self, press_ts: float = 0.0):
        if self.stacked_widget.currentWidget() is self.trung_lien_screen:
            self.trung_lien_screen.on_trigger_pressed(press_ts)

    def on_trigger_released(self, release_ts: float = 0.0):
        if self.stacked_widget.currentWidget() is self.trung_lien_screen:
            self.trung_lien_screen.on_trigger_released(release_ts)

    def _request_model_update(self, weapon: str, path: str):
        if weapon == WEAPON_B41:
            self.b41_model_update_requested.emit(path)
        else:
            self.trung_lien_model_update_requested.emit(path)

    def open_settings(self):
        """Mở hộp thoại Cài đặt (thông tin hiển thị, hình ảnh, model AI)."""
        dialog = SettingsDialog(self.config, self)
        dialog.model_update_requested.connect(self._request_model_update)
        self._settings_dialog = dialog
        try:
            accepted = dialog.exec() == QDialog.Accepted
        finally:
            self._settings_dialog = None
        if accepted:
            # Số viên tối đa mỗi loạt liên thanh: cửa sổ Trung liên dùng chung dict config
            # này nên áp dụng ngay từ loạt bắn kế tiếp; _save_branding ghi cả khóa này ra file.
            self.config["burst_max_shots"] = dialog.get_burst_max()
            self._save_branding(dialog.get_branding())

    def _save_branding(self, branding: dict):
        """Lưu cấu hình giao diện vào config.json và áp dụng ngay lên menu chính."""
        self.config["branding"] = branding
        try:
            save_config(self.config)
        except Exception as e:
            logging.error(f"Không thể lưu config.json: {e}", exc_info=True)
            QMessageBox.warning(
                self,
                "Cài đặt",
                f"Không thể lưu cài đặt vào ổ đĩa: {e}\n"
                "Cài đặt chỉ có hiệu lực đến khi đóng phần mềm.",
            )
        self.main_menu.apply_branding()

    def on_model_update_finished(self, success: bool, message: str):
        dialog = self._settings_dialog
        if dialog is not None:
            dialog.set_model_busy(False)
        parent = dialog if dialog is not None else self
        if success:
            QMessageBox.information(parent, "Cập nhật model AI", message)
        else:
            QMessageBox.warning(parent, "Cập nhật model AI", message)

    def cleanup_before_exit(self):
        # Ngắt camera (lưu nốt loạt liên thanh đang dở) và đóng phiên trống trước khi thoát
        self.practice_screen.disconnect_camera()
        self.practice_screen.abort_session_on_exit()
        self.trung_lien_screen.disconnect_camera()
        self.trung_lien_screen.abort_session_on_exit()

        if self.bt_trigger:
            self.bt_trigger.stop_global_listener()
        if self.processing_thread.isRunning():
            self.processing_thread.quit()
            if not self.processing_thread.wait(3000):
                self.processing_thread.terminate()
        self.db.close()

    def show_practice_screen(self):
        self.practice_screen.start_camera()
        self.stacked_widget.setCurrentWidget(self.practice_screen)

    def show_trung_lien_screen(self):
        self.trung_lien_screen.start_camera()
        self.stacked_widget.setCurrentWidget(self.trung_lien_screen)

    def show_manage_screen(self):
        self.manage_screen.load_soldiers()
        self.stacked_widget.setCurrentWidget(self.manage_screen)

    def show_main_menu(self):
        current_widget = self.stacked_widget.currentWidget()
        if current_widget == self.practice_screen:
            self.practice_screen.shutdown_components()
        elif current_widget == self.trung_lien_screen:
            self.trung_lien_screen.shutdown_components()

        self.stacked_widget.setCurrentWidget(self.main_menu)


def request_high_resolution_timer():
    """Windows: yêu cầu độ phân giải đồng hồ 1 ms (mặc định ~15,6 ms) để nhịp bắn liên thanh
    của timer 5 ms không bị trễ/nhảy theo bước 15 ms. Tự trả lại khi thoát tiến trình."""
    if sys.platform != "win32":
        return
    try:
        import ctypes

        ctypes.windll.winmm.timeBeginPeriod(1)
    except Exception as e:
        logging.getLogger(__name__).warning(f"Không đặt được độ phân giải timer 1 ms: {e}")


if __name__ == "__main__":
    multiprocessing.freeze_support()
    request_high_resolution_timer()
    app = QApplication(sys.argv)

    app.setStyle("Fusion")
    app.setStyleSheet(GLOBAL_STYLESHEET)
    font = QFont("Segoe UI", 10)
    app.setFont(font)
    icon_path = resource_path("assets/app_icon.ico")
    app_icon = QIcon(icon_path)
    app.setWindowIcon(app_icon)

    if check_or_request_license():
        controller = ApplicationController()
        app.aboutToQuit.connect(controller.cleanup_before_exit)
        controller.showMaximized()
        sys.exit(app.exec())
    else:
        sys.exit()
