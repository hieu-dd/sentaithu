"""Đọc cấu hình và chuẩn hóa đường dẫn theo thư mục project."""

import json
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
CONFIG_PATH = BASE_DIR / "config.json"
PATH_KEYS = (
    "csv_path",
    "groups_md_path",
    "assets_dir",
    "output_videos_dir",
    "logs_dir",
    "profile_dir",
    "posted_log_path",
)


def load_config() -> dict:
    config = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    for key in PATH_KEYS:
        path = Path(config[key]).expanduser()
        config[key] = str(path if path.is_absolute() else BASE_DIR / path)
    return config
