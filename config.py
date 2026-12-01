import os

from platformdirs import user_data_dir

# Thư mục dữ liệu CHUNG của phần mềm hợp nhất (database, config, license, model, ảnh...)
APP_DATA_DIR = user_data_dir("ShootingApp_All", "LTSoftware")
os.makedirs(APP_DATA_DIR, exist_ok=True)
