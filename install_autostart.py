"""Cài lịch cho tài khoản hiện tại, không ghi đè lịch đã tồn tại."""

import os
import plistlib
import re
import subprocess
import sys
from pathlib import Path

from settings import BASE_DIR, load_config

SCHEDULER = BASE_DIR / "run_scheduler.py"


def schedule_times(config: dict) -> list[tuple[int, int]]:
    values = config.get("schedule_times", [])
    if not isinstance(values, list) or not values:
        raise ValueError("schedule_times phải là danh sách giờ, ví dụ: [\"11:30\", \"19:30\"]")
    times = []
    for value in values:
        if not isinstance(value, str) or not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", value):
            raise ValueError(f"Giờ không hợp lệ: {value!r}, hãy dùng định dạng HH:MM")
        hour, minute = map(int, value.split(":"))
        if (hour, minute) in times:
            raise ValueError(f"Giờ bị trùng: {value}")
        times.append((hour, minute))
    return times


def create_file(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as f:
        f.write(data)


def install_macos(times: list[tuple[int, int]]) -> None:
    label = "vn.sentaithu.autopost"
    path = Path.home() / "Library" / "LaunchAgents" / f"{label}.plist"
    data = {
        "Label": label,
        "ProgramArguments": [sys.executable, str(SCHEDULER)],
        "WorkingDirectory": str(BASE_DIR),
        "EnvironmentVariables": {"PATH": os.environ.get("PATH", os.defpath)},
        "StartCalendarInterval": [{"Hour": hour, "Minute": minute} for hour, minute in times],
    }
    create_file(path, plistlib.dumps(data))
    subprocess.run(["launchctl", "bootstrap", f"gui/{os.getuid()}", str(path)], check=True)
    print(f"Đã cài LaunchAgent: {path}")


def systemd_quote(value: str, *, exec_arg: bool = False) -> str:
    if "\n" in value or "\r" in value:
        raise ValueError("Đường dẫn không được chứa ký tự xuống dòng")
    if exec_arg:
        value = value.replace("$", "$$")
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"').replace("%", "%%") + '"'


def install_linux(times: list[tuple[int, int]]) -> None:
    unit_dir = Path.home() / ".config" / "systemd" / "user"
    service_path = unit_dir / "sentai-thu-autopost.service"
    timer_path = unit_dir / "sentai-thu-autopost.timer"
    for path in (service_path, timer_path):
        if path.exists():
            raise FileExistsError(f"Không ghi đè file đã tồn tại: {path}")
    service = (
        "[Unit]\nDescription=Sen Tai Thu Auto-Post Service\n\n"
        "[Service]\nType=oneshot\n"
        f"WorkingDirectory={systemd_quote(str(BASE_DIR))}\n"
        f"Environment={systemd_quote('PATH=' + os.environ.get('PATH', os.defpath))}\n"
        f"ExecStart={systemd_quote(sys.executable, exec_arg=True)} {systemd_quote(str(SCHEDULER), exec_arg=True)}\n"
    )
    calendars = "".join(f"OnCalendar=*-*-* {hour:02d}:{minute:02d}:00\n" for hour, minute in times)
    timer = (
        "[Unit]\nDescription=Run Sen Tai Thu Auto-Post daily\n\n"
        f"[Timer]\n{calendars}Persistent=true\n\n"
        "[Install]\nWantedBy=timers.target\n"
    )
    create_file(service_path, service.encode("utf-8"))
    create_file(timer_path, timer.encode("utf-8"))
    subprocess.run(["systemctl", "--user", "daemon-reload"], check=True)
    subprocess.run(["systemctl", "--user", "enable", "--now", timer_path.name], check=True)
    print(f"Đã cài systemd timer: {timer_path}")


def install_windows(times: list[tuple[int, int]]) -> None:
    task_names = [f"SenTaiThu-Autopost-{hour:02d}{minute:02d}" for hour, minute in times]
    for name in task_names:
        result = subprocess.run(["schtasks", "/query", "/tn", name], capture_output=True)
        if result.returncode == 0:
            raise FileExistsError(f"Không ghi đè tác vụ đã tồn tại: {name}")
    command = subprocess.list2cmdline([sys.executable, str(SCHEDULER)])
    for (hour, minute), name in zip(times, task_names):
        subprocess.run(
            ["schtasks", "/create", "/tn", name, "/tr", command, "/sc", "daily",
             "/st", f"{hour:02d}:{minute:02d}", "/it"],
            check=True,
        )
        print(f"Đã cài Task Scheduler: {name}")


def main() -> None:
    times = schedule_times(load_config())
    if sys.platform == "darwin":
        install_macos(times)
    elif sys.platform.startswith("linux"):
        install_linux(times)
    elif sys.platform == "win32":
        install_windows(times)
    else:
        raise RuntimeError(f"Chưa hỗ trợ cài lịch trên {sys.platform}")
    print("Giờ chạy:", ", ".join(f"{hour:02d}:{minute:02d}" for hour, minute in times))


if __name__ == "__main__":
    main()
