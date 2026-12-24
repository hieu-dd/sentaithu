"""Chạy các tác vụ theo lịch bằng cùng môi trường Python với dashboard."""

import shutil
import subprocess
import sys

from settings import BASE_DIR, load_config


def main() -> None:
    cfg = load_config()
    steps = []
    if cfg.get("enable_tiktok") or shutil.which("ffmpeg"):
        steps.append([sys.executable, "-X", "utf8", str(BASE_DIR / "video_maker.py")])
    steps.append([sys.executable, "-X", "utf8", str(BASE_DIR / "social_bot.py"), "--post-next"])
    if cfg.get("facebook_group_urls"):
        steps.append([sys.executable, "-X", "utf8", str(BASE_DIR / "social_bot.py"), "--post-groups"])

    failed = False
    for cmd in steps:
        res = subprocess.run(cmd, cwd=BASE_DIR)
        if res.returncode != 0:
            failed = True
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
