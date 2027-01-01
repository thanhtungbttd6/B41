"""Quản lý module nhận diện có thể cập nhật độc lập sau khi cài đặt."""
from __future__ import annotations

import importlib.util
import logging
import os
import shutil
import sys
import tempfile
from datetime import datetime
from types import ModuleType

from config import APP_DATA_DIR
from module import red_target as builtin_red_target

logger = logging.getLogger(__name__)

RECOGNITION_DIR = os.path.join(APP_DATA_DIR, "recognition")
OVERRIDE_PATH = os.path.join(RECOGNITION_DIR, "red_target.py")
BACKUP_DIR = os.path.join(RECOGNITION_DIR, "backups")

REQUIRED_CALLABLES = (
    "merge_params", "find_red_target", "find_board",
    "evaluate_shot", "offset_text", "draw_result",
)
REQUIRED_CONSTANTS = ("CENTER_LABEL", "MISS_LABEL", "VERDICT_CENTER")


def _load_from_path(path: str) -> ModuleType:
    module_name = "_bia_chido_custom_red_target"
    spec = importlib.util.spec_from_file_location(module_name, path)
    if spec is None or spec.loader is None:
        raise ImportError("Không tạo được bộ nạp cho file nhận diện.")
    module = importlib.util.module_from_spec(spec)
    old_module = sys.modules.get(module_name)
    sys.modules[module_name] = module
    try:
        spec.loader.exec_module(module)
    except Exception:
        if old_module is None:
            sys.modules.pop(module_name, None)
        else:
            sys.modules[module_name] = old_module
        raise
    return module


def validate_recognition_file(path: str) -> tuple[bool, str]:
    path = os.path.abspath(path)
    if not os.path.isfile(path):
        return False, "Không tìm thấy file đã chọn."
    if not path.lower().endswith(".py"):
        return False, "Chỉ chấp nhận file Python có đuôi .py."
    try:
        module = _load_from_path(path)
        missing = [name for name in REQUIRED_CALLABLES if not callable(getattr(module, name, None))]
        missing += [name for name in REQUIRED_CONSTANTS if not hasattr(module, name)]
        if missing:
            return False, "File thiếu thành phần tương thích: " + ", ".join(missing)
        if not isinstance(module.merge_params(None), dict):
            return False, "merge_params(None) phải trả về dict."
        return True, "Module hợp lệ."
    except Exception as exc:
        logger.exception("Kiểm tra module nhận diện thất bại: %s", path)
        return False, f"Không nạp được module: {exc}"


def install_recognition_file(source_path: str) -> str:
    ok, message = validate_recognition_file(source_path)
    if not ok:
        raise ValueError(message)
    os.makedirs(RECOGNITION_DIR, exist_ok=True)
    os.makedirs(BACKUP_DIR, exist_ok=True)
    if os.path.isfile(OVERRIDE_PATH):
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        shutil.copy2(OVERRIDE_PATH, os.path.join(BACKUP_DIR, f"red_target_{stamp}.py"))

    fd, temp_path = tempfile.mkstemp(prefix="red_target_", suffix=".py", dir=RECOGNITION_DIR)
    os.close(fd)
    try:
        shutil.copyfile(source_path, temp_path)
        ok, message = validate_recognition_file(temp_path)
        if not ok:
            raise ValueError(message)
        os.replace(temp_path, OVERRIDE_PATH)
    finally:
        if os.path.exists(temp_path):
            try:
                os.remove(temp_path)
            except OSError:
                pass
    logger.info("Đã cài module nhận diện tùy chỉnh: %s", OVERRIDE_PATH)
    return OVERRIDE_PATH


def reset_recognition_file() -> None:
    if os.path.isfile(OVERRIDE_PATH):
        os.makedirs(BACKUP_DIR, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        shutil.move(OVERRIDE_PATH, os.path.join(BACKUP_DIR, f"red_target_removed_{stamp}.py"))
        logger.info("Đã gỡ module tùy chỉnh; dùng module mặc định.")


def load_recognition_module() -> tuple[ModuleType, str]:
    if os.path.isfile(OVERRIDE_PATH):
        ok, message = validate_recognition_file(OVERRIDE_PATH)
        if ok:
            try:
                return _load_from_path(OVERRIDE_PATH), "custom"
            except Exception as exc:
                logger.exception("Không nạp được module tùy chỉnh: %s", exc)
        else:
            logger.error("Module nhận diện tùy chỉnh không hợp lệ: %s", message)
    return builtin_red_target, "builtin"


def recognition_status() -> tuple[str, str]:
    if os.path.isfile(OVERRIDE_PATH):
        ok, message = validate_recognition_file(OVERRIDE_PATH)
        if ok:
            try:
                module = _load_from_path(OVERRIDE_PATH)
                return "custom", str(getattr(module, "__version__", "Bản tùy chỉnh"))
            except Exception as exc:
                return "error", f"Không nạp được: {exc}"
        return "error", message
    return "builtin", "Đang dùng module mặc định tích hợp trong phần mềm"
