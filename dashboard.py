"""Web Dashboard cục bộ (http://127.0.0.1:8765) để điều khiển toàn bộ tool bằng chuột."""

import json
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs

BASE_DIR = Path(__file__).resolve().parent
CONFIG_PATH = BASE_DIR / "config.json"
VENV_PY = BASE_DIR / ".venv" / "bin" / "python"

LAST_TASK_OUTPUT = "Chưa có tác vụ nào được chạy trong phiên này."
TASK_RUNNING = False


def run_bg_command(cmd: list[str], label: str) -> None:
    global LAST_TASK_OUTPUT, TASK_RUNNING
    TASK_RUNNING = True
    LAST_TASK_OUTPUT = f"[{label}] Đang chạy..."
    try:
        res = subprocess.run(cmd, cwd=str(BASE_DIR), capture_output=True, text=True, timeout=600)
        LAST_TASK_OUTPUT = f"[{label}] Hoàn tất (exit {res.returncode}):\n{res.stdout}\n{res.stderr}".strip()
    except Exception as e:
        LAST_TASK_OUTPUT = f"[{label}] Lỗi: {e}"
    finally:
        TASK_RUNNING = False


def render_html() -> str:
    cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    log_path = Path(cfg["posted_log_path"])
    posted_log = json.loads(log_path.read_text(encoding="utf-8")) if log_path.exists() else {"posted_days": [], "history": []}
    videos = sorted(Path(cfg["output_videos_dir"]).glob("*.mp4"))
    shots = sorted(Path(cfg["logs_dir"]).glob("*.png"), reverse=True)[:6]
    found_path = BASE_DIR / "found_groups.json"
    found_groups = json.loads(found_path.read_text(encoding="utf-8")) if found_path.exists() else []
    selected_set = set(cfg.get("facebook_group_urls", []))

    groups_text = "\n".join(cfg.get("facebook_group_urls", []))
    status_badge = "ĐANG CHẠY..." if TASK_RUNNING else "Sẵn sàng"

    found_rows_html = "".join(
        f'<div style="margin:6px 0;"><label><input type="checkbox" name="selected_groups" value="{g["url"]}" '
        f'{"checked" if g["url"] in selected_set else ""}/> '
        f'<b>{g["name"]}</b> <small style="color:#64748b;">({g["source"]})</small> — '
        f'<a href="{g["url"]}" target="_blank">Mở nhóm</a></label></div>'
        for g in found_groups
    ) or "<p>Chưa quét nhóm nào. Bấm nút <b>🔍 Tìm Hội nhóm Facebook</b> ở trên để quét.</p>"

    return f"""<!DOCTYPE html>
<html lang="vi">
<head>
  <meta charset="utf-8" />
  <title>Sen Tài Thu Auto-Marketing Dashboard</title>
  <style>
    body {{ font-family: system-ui, -apple-system, sans-serif; background: #f4f6f5; color: #16383f; margin: 0; padding: 24px; }}
    .wrap {{ max-width: 960px; margin: 0 auto; }}
    .card {{ background: #fff; border-radius: 12px; padding: 20px; margin-bottom: 18px; box-shadow: 0 2px 10px rgba(0,0,0,.06); }}
    h1 {{ margin-top: 0; color: #10383f; }}
    .grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 12px; }}
    button {{ cursor: pointer; border: none; border-radius: 8px; padding: 12px 16px; font-weight: 600; font-size: 14px; background: #10383f; color: #f5d692; }}
    button.sec {{ background: #e6eceb; color: #10383f; }}
    button.warn {{ background: #b45309; color: #fff; }}
    input[type=text], textarea {{ width: 100%; box-sizing: border-box; padding: 10px; border: 1px solid #cbd5e1; border-radius: 8px; margin-top: 6px; margin-bottom: 12px; font-family: inherit; }}
    pre {{ background: #0f172a; color: #e2e8f0; padding: 14px; border-radius: 8px; overflow-x: auto; white-space: pre-wrap; max-height: 280px; }}
    .pill {{ display: inline-block; padding: 4px 10px; border-radius: 99px; background: #d6af66; color: #10383f; font-weight: 700; font-size: 13px; }}
    .shots img {{ width: 280px; border-radius: 8px; border: 1px solid #cbd5e1; margin: 6px; }}
  </style>
</head>
<body>
<div class="wrap">
  <div class="card">
    <h1>🌿 Sen Tài Thu - Tool Tự động Marketing</h1>
    <p>Trạng thái: <span class="pill">{status_badge}</span> &nbsp;|&nbsp; Đã đăng: <b>{len(posted_log.get('posted_days', []))}/30</b> ngày &nbsp;|&nbsp; Video đã dựng: <b>{len(videos)}</b> file &nbsp;|&nbsp; Hotline: <b>0392 222 170</b></p>
  </div>

  <div class="card">
    <h3>1. Bảng điều khiển nhanh</h3>
    <div class="grid">
      <form method="POST" action="/action"><input type="hidden" name="cmd" value="make_videos" /><button type="submit">🎬 Dựng Video ngắn (9:16)</button></form>
      <form method="POST" action="/action"><input type="hidden" name="cmd" value="login" /><button class="sec" type="submit">🔐 Mở trình duyệt Đăng nhập</button></form>
      <form method="POST" action="/action"><input type="hidden" name="cmd" value="dry_run" /><button class="sec" type="submit">🧪 Chạy thử (Dry-Run)</button></form>
      <form method="POST" action="/action"><input type="hidden" name="cmd" value="post_live" /><button class="warn" type="submit">🚀 Đăng bài tiếp theo NGAY</button></form>
      <form method="POST" action="/action"><input type="hidden" name="cmd" value="post_groups" /><button type="submit">👥 Rải bài Hội nhóm FB</button></form>
      <form method="POST" action="/action"><input type="hidden" name="cmd" value="find_groups" /><button class="sec" type="submit">🔍 Tìm Hội nhóm Facebook</button></form>
      <form method="POST" action="/action"><input type="hidden" name="cmd" value="install_timer" /><button class="sec" type="submit">⏰ Bật tự động 11:30 & 19:30</button></form>
    </div>
  </div>

  <div class="card">
    <h3>2. Cấu hình Kênh đăng</h3>
    <form method="POST" action="/save_config">
      <label>Link Fanpage Facebook (để trống nếu chưa dùng):</label>
      <input type="text" name="facebook_page_url" value="{cfg.get('facebook_page_url', '')}" placeholder="https://www.facebook.com/tenfanpagecuaban" />
      <label>Danh sách Link Hội nhóm Facebook (mỗi link 1 dòng):</label>
      <textarea name="facebook_group_urls" rows="4" placeholder="https://www.facebook.com/groups/...">{groups_text}</textarea>
      <label><input type="checkbox" name="enable_facebook_page" {'checked' if cfg.get('enable_facebook_page') else ''} /> Bật Facebook Fanpage</label> &nbsp;&nbsp;
      <label><input type="checkbox" name="enable_tiktok" {'checked' if cfg.get('enable_tiktok') else ''} /> Bật TikTok Studio</label> &nbsp;&nbsp;
      <label><input type="checkbox" name="enable_threads" {'checked' if cfg.get('enable_threads') else ''} /> Bật Threads</label> &nbsp;&nbsp;
      <label><input type="checkbox" name="dry_run" {'checked' if cfg.get('dry_run') else ''} /> Chế độ Chạy thử (Dry-Run)</label>
      <br/><br/>
      <button type="submit">💾 Lưu cấu hình</button>
    </form>
  </div>

  <div class="card">
    <h3>3. Hội nhóm Facebook tìm được ({len(found_groups)} nhóm)</h3>
    <p><small>Mẹo: Bấm "Mở nhóm" để tham gia nhóm nếu chưa vào, sau đó tick chọn các nhóm bạn muốn bot đăng bài rồi bấm Lưu danh sách.</small></p>
    <form method="POST" action="/save_groups">
      <div style="max-height:260px; overflow-y:auto; border:1px solid #e2e8f0; padding:10px; border-radius:8px; margin-bottom:12px;">
        {found_rows_html}
      </div>
      <button type="submit">✅ Lưu các nhóm đã tick vào Cấu hình</button>
    </form>
  </div>

  <div class="card">
    <h3>4. Kết quả tác vụ gần nhất <a href="/" style="font-size:13px; margin-left:10px;">🔄 Làm mới</a></h3>
    <pre>{LAST_TASK_OUTPUT}</pre>
  </div>

  <div class="card shots">
    <h3>5. Ảnh chụp màn hình kiểm tra gần nhất</h3>
    {''.join(f'<img src="/logs/{s.name}" alt="{s.name}" title="{s.name}" />' for s in shots) or '<p>Chưa có ảnh chụp nào.</p>'}
  </div>
</div>
</body>
</html>"""


class DashboardHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path.startswith("/logs/"):
            fname = Path(self.path).name
            fpath = BASE_DIR / "logs" / fname
            if fpath.exists() and fpath.suffix.lower() == ".png":
                self.send_response(200)
                self.send_header("Content-Type", "image/png")
                self.end_headers()
                self.wfile.write(fpath.read_bytes())
                return
            self.send_error(404)
            return

        html = render_html().encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(html)

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(length).decode("utf-8")
        form = parse_qs(body)

        if self.path == "/save_config":
            cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            cfg["facebook_page_url"] = form.get("facebook_page_url", [""])[0].strip()
            raw_groups = form.get("facebook_group_urls", [""])[0]
            cfg["facebook_group_urls"] = [line.strip() for line in raw_groups.splitlines() if line.strip()]
            cfg["enable_facebook_page"] = "enable_facebook_page" in form
            cfg["enable_tiktok"] = "enable_tiktok" in form
            cfg["enable_threads"] = "enable_threads" in form
            cfg["dry_run"] = "dry_run" in form
            CONFIG_PATH.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")

        elif self.path == "/save_groups":
            cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            selected = [u.strip() for u in form.get("selected_groups", []) if u.strip()]
            cfg["facebook_group_urls"] = selected
            CONFIG_PATH.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")

        elif self.path == "/action" and not TASK_RUNNING:
            cmd_name = form.get("cmd", [""])[0]
            mapping = {
                "make_videos": ([str(VENV_PY), str(BASE_DIR / "video_maker.py")], "Dựng Video"),
                "login": ([str(VENV_PY), str(BASE_DIR / "social_bot.py"), "--login"], "Đăng nhập Trình duyệt"),
                "dry_run": ([str(VENV_PY), str(BASE_DIR / "social_bot.py"), "--post-next", "--dry-run"], "Chạy thử Dry-Run"),
                "post_live": ([str(VENV_PY), str(BASE_DIR / "social_bot.py"), "--post-next", "--live"], "Đăng bài Live"),
                "post_groups": ([str(VENV_PY), str(BASE_DIR / "social_bot.py"), "--post-groups"], "Rải bài Hội nhóm"),
                "find_groups": ([str(VENV_PY), str(BASE_DIR / "social_bot.py"), "--find-groups"], "Tìm Hội nhóm FB"),
                "install_timer": (["bash", str(BASE_DIR / "install_autostart.sh")], "Cài đặt Lịch tự động"),
            }
            if cmd_name in mapping:
                cmd, label = mapping[cmd_name]
                threading.Thread(target=run_bg_command, args=(cmd, label), daemon=True).start()

        self.send_response(303)
        self.send_header("Location", "/")
        self.end_headers()

    def log_message(self, format, *args):
        pass


if __name__ == "__main__":
    server = HTTPServer(("127.0.0.1", 8765), DashboardHandler)
    print("Dashboard đang chạy tại: http://127.0.0.1:8765")
    server.serve_forever()
