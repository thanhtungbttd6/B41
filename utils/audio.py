# utils/audio.py
import logging
import os

import pygame
from PySide6.QtCore import QTimer

from utils.resource_path import resource_path

logger = logging.getLogger(__name__)


class AudioManager:
    """
    Lớp quản lý âm thanh sử dụng pygame.mixer.

    Ngoài việc phát âm thanh rời, lớp này hỗ trợ phát NỐI TIẾP một chuỗi âm thanh
    (ví dụ: tiếng bắn -> tiếng nổ -> thông báo kết quả) trên một kênh riêng,
    đảm bảo âm thanh sau chỉ phát khi âm thanh trước đã kết thúc.
    """

    SEQUENCE_POLL_MS = 15

    # Tên (không gồm .mp3) của các file đọc kết quả theo 2 trục, dùng khi xác thực hình
    # học thành công (xem module/geometry_target.py + core/worker.py). Tùy chọn: thiếu
    # file nào thì build_result_announcement() tự phát "hit" thay thế, không lỗi.
    RESULT_ANNOUNCE_SOUNDS = ["trung_tam", "lech", "trai", "phai", "cao", "thap"]

    def __init__(self):
        self._queue = []
        self._seq_channel = None
        self._seq_timer = QTimer()
        self._seq_timer.setInterval(self.SEQUENCE_POLL_MS)
        self._seq_timer.timeout.connect(self._advance_sequence)

        try:
            pygame.mixer.init()
            # Dành riêng kênh 0 cho chuỗi âm thanh nối tiếp
            pygame.mixer.set_reserved(1)
            self._seq_channel = pygame.mixer.Channel(0)
            self.sounds = {}
            logger.info("Pygame mixer đã được khởi tạo thành công.")
            self._load_sounds()
        except pygame.error as e:
            logger.error(
                f"Lỗi khi khởi tạo pygame.mixer: {e}. Âm thanh sẽ không hoạt động."
            )
            self.sounds = None

    def _load_sounds(self):
        """Tải các file âm thanh cần thiết."""
        if self.sounds is None:
            return
        logger.info("Đang tải các file âm thanh...")

        sounds_dir = resource_path(os.path.join("assets", "sounds"))

        # Load các file cứng: shot, explosion, miss, hit
        sound_names = ["shot", "explosion", "miss", "hit"]

        for name in sound_names:
            file_name = f"{name}.mp3"
            sound_path = os.path.join(sounds_dir, file_name)

            if os.path.exists(sound_path):
                try:
                    self.sounds[name] = pygame.mixer.Sound(sound_path)
                except pygame.error as e:
                    logger.error(f"Lỗi khi tải file âm thanh '{name}': {e}")
            else:
                logger.warning(f"Không tìm thấy file âm thanh: {sound_path}")

        # Âm thanh đọc độ lệch theo 2 trục (tùy chọn): "trúng tâm", "lệch" + "trái"/"phải"
        # + "cao"/"thấp". Thiếu file không coi là lỗi vì đã có "hit" làm dự phòng.
        for name in self.RESULT_ANNOUNCE_SOUNDS:
            sound_path = os.path.join(sounds_dir, f"{name}.mp3")
            if os.path.exists(sound_path):
                try:
                    self.sounds[name] = pygame.mixer.Sound(sound_path)
                except pygame.error as e:
                    logger.error(f"Lỗi khi tải file âm thanh '{name}': {e}")
            else:
                logger.info(f"Chưa có file âm thanh tùy chọn: {sound_path}")

    def build_result_announcement(self, verdict, horizontal, vertical):
        """Danh sách âm thanh đọc kết quả một phát TRÚNG, theo độ lệch 2 trục.

        - Trúng tâm: trung_tam.mp3 (thiếu file thì dùng hit.mp3).
        - Lệch: lech + (trai|phai) + (cao|thap), ví dụ "lệch trái cao".
          Thiếu file thì phát hit.mp3 (người bắn biết đã trúng, dù không nghe rõ hướng).
        - Không xác thực được hình học (verdict=None): hit.mp3 như hành vi cũ.
        """
        if verdict == "TRUNG_TAM":
            return ["trung_tam"] if self.has_sound("trung_tam") else ["hit"]
        if verdict != "LECH":
            return ["hit"]
        sequence = ["lech"] + [x for x in (horizontal, vertical) if x]
        if all(self.has_sound(name) for name in sequence):
            return sequence
        logger.warning(f"Thiếu file âm thanh để đọc kết quả lệch: {sequence}")
        return ["hit"]

    def has_sound(self, name: str) -> bool:
        """Kiểm tra một âm thanh đã được tải thành công hay chưa."""
        return bool(self.sounds) and name in self.sounds

    def play_sound(self, name: str):
        """Phát một âm thanh đã được tải dựa theo tên."""
        if self.sounds and name in self.sounds:
            self.sounds[name].play()
        elif self.sounds is None:
            logger.warning(
                "Không thể phát âm thanh vì pygame.mixer chưa được khởi tạo."
            )
        else:
            logger.warning(f"Không tìm thấy âm thanh có tên: '{name}'")

    # ==============================================
    # CHUỖI ÂM THANH NỐI TIẾP
    # ==============================================

    def start_sequence(self, names):
        """Dừng chuỗi đang phát (nếu có) và bắt đầu chuỗi mới."""
        self.stop_sequence()
        self.enqueue_sounds(names)

    def enqueue_sounds(self, names):
        """Thêm âm thanh vào cuối hàng đợi; phát ngay nếu kênh đang rảnh."""
        if self.sounds is None or self._seq_channel is None:
            logger.warning(
                "Không thể phát âm thanh vì pygame.mixer chưa được khởi tạo."
            )
            return
        self._queue.extend(names)
        if not self._seq_timer.isActive():
            self._seq_timer.start()
        self._advance_sequence()

    def stop_sequence(self):
        """Dừng và xóa toàn bộ chuỗi âm thanh nối tiếp."""
        self._queue.clear()
        self._seq_timer.stop()
        if self._seq_channel is not None:
            self._seq_channel.stop()

    def _advance_sequence(self):
        """Phát âm thanh kế tiếp khi âm thanh trước đã kết thúc."""
        if self.sounds is None or self._seq_channel is None:
            self._queue.clear()
            self._seq_timer.stop()
            return

        if not self._seq_channel.get_busy():
            while self._queue:
                name = self._queue.pop(0)
                sound = self.sounds.get(name)
                if sound is None:
                    logger.warning(f"Bỏ qua âm thanh không tồn tại: '{name}'")
                    continue
                self._seq_channel.play(sound)
                break

        if not self._queue:
            self._seq_timer.stop()

    # Thêm các hàm hỗ trợ logic Trúng/Trượt trực tiếp
    def play_hit(self):
        """Phát tiếng báo Trúng."""
        self.play_sound("hit")

    def play_miss(self):
        """Phát tiếng báo Trượt."""
        self.play_sound("miss")

    def play_shot(self):
        """Phát tiếng Nổ súng."""
        self.play_sound("shot")
