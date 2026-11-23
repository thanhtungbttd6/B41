import os

from platformdirs import user_data_dir

APP_DATA_DIR = user_data_dir("ShootingApp_B41", "LTSoftware")
os.makedirs(APP_DATA_DIR, exist_ok=True)
