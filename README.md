# Sen Tài Thu Auto-Marketing

Tool Python dựng video và hỗ trợ đăng bài qua Facebook, TikTok và Threads.

## Yêu cầu

- Windows, macOS hoặc Linux có giao diện đồ họa, Python 3.10 trở lên.
- FFmpeg có trong `PATH` để dựng video. Kiểm tra bằng `ffmpeg -version`.
- Chromium của Playwright và tài khoản đã đăng nhập vào các kênh cần dùng.
- File CSV bài đăng (`02_bo_bai_dang_30_ngay.csv`) và file Markdown mẫu hội nhóm (`04_mau_bai_dang_hoi_nhom_fb.md`), đã có sẵn mẫu trong repo để bạn chỉnh thêm nếu cần.

Ví dụ cài FFmpeg: `brew install ffmpeg` trên macOS, `winget install --id Gyan.FFmpeg -e` trên Windows, hoặc `sudo apt install ffmpeg` trên Ubuntu / Debian. Sau khi cài, mở lại terminal nếu lệnh `ffmpeg` chưa có trong `PATH`.

## Cài đặt

macOS / Linux, chạy trong thư mục project:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m playwright install chromium
.venv/bin/python dashboard.py
```

Windows, chạy trong PowerShell tại thư mục project:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m playwright install chromium
.\.venv\Scripts\python.exe dashboard.py
```

Trên Linux, Playwright có thể cần các thư viện hệ thống bổ sung. Trình cài Chromium sẽ thông báo nếu máy thiếu.

Mở dashboard tại `http://127.0.0.1:8765`. Dùng nút đăng nhập để đăng nhập các kênh trong Chromium. Hồ sơ trình duyệt được lưu trong `.data/profile`, không chia sẻ thư mục này vì có thể chứa phiên đăng nhập.

## Cấu hình

Trong `config.json`, chỉnh `csv_path` và `groups_md_path` đến hai file nội dung của bạn. Đường dẫn tương đối được tính từ thư mục project, đường dẫn tuyệt đối và `~` cũng được hỗ trợ. Trên Windows, dùng dấu `/` hoặc viết `\\` trong đường dẫn JSON.

CSV cần các cột `Ngay`, `Tieu_De_SEO`, `Noi_Dung_Bai_Dang`, `Hashtag` và có thể có `Goi_Y_Anh_Video`. File Markdown cần các tiêu đề dạng `### Mẫu 1` và nội dung mẫu trên các dòng bắt đầu bằng `>`.

Chọn kênh và nhóm trong dashboard. `dry_run` mặc định là `true`, bot chuẩn bị nội dung và chụp màn hình mà không bấm đăng. Nút `Đăng bài tiếp theo NGAY` luôn đăng thật, bất kể cấu hình `dry_run`.

Nếu đã dùng phiên bản cũ trên Linux, giữ lại dữ liệu cũ trước khi chạy thật: sao chép `posted_log.json` cũ vào thư mục project để tránh đăng lại các ngày đã đăng, và sao chép hồ sơ trình duyệt cũ vào `.data/profile` hoặc đăng nhập lại. Đóng Chromium trước khi sao chép hồ sơ. Bạn cũng có thể cấu hình `posted_log_path` và `profile_dir` trỏ tới dữ liệu cũ.

## Lịch tự động

Chỉnh danh sách `schedule_times` theo định dạng `HH:MM` trong `config.json`, sau đó chọn `Cài lịch tự động` trên dashboard. Lịch dùng Task Scheduler trên Windows, LaunchAgent trên macOS, hoặc systemd user timer trên Linux. Việc cài lịch không ghi đè các tác vụ hoặc file lịch cùng tên đã tồn tại.

Lịch chạy `run_scheduler.py`: dựng video (khi bật TikTok hoặc có FFmpeg), đăng bài tiếp theo từ CSV và rải bài hội nhóm (tối đa `max_groups_per_day` nhóm thành công mỗi ngày) theo cài đặt `dry_run`. Máy cần có phiên đăng nhập và môi trường đồ họa phù hợp để mở trình duyệt. Linux cần systemd user session. Đường dẫn project và môi trường `.venv` phải giữ nguyên sau khi cài lịch.

Nếu cần đổi giờ hoặc di chuyển project, hãy gỡ lịch cũ bằng công cụ của hệ điều hành trước khi cài lại:

- Windows: xóa các tác vụ `SenTaiThu-Autopost-HHMM` trong Task Scheduler.
- macOS: dùng `launchctl bootout gui/$(id -u) ~/Library/LaunchAgents/vn.sentaithu.autopost.plist`, sau đó xóa file plist đó.
- Linux: chạy `systemctl --user disable --now sentai-thu-autopost.timer`, xóa hai file `sentai-thu-autopost.service` và `sentai-thu-autopost.timer` trong `~/.config/systemd/user/`, rồi chạy `systemctl --user daemon-reload`.

Nếu cài lịch thất bại giữa chừng, kiểm tra và gỡ các file hoặc tác vụ vừa tạo trước khi thử lại.
