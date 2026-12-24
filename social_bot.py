"""Bot tự động đăng bài đa kênh (Facebook Fanpage/Group, TikTok Studio, Threads) bằng Playwright."""

import argparse
import csv
import json
import os
import random
import re
import shutil
import signal
import sys
import time
import unicodedata
from datetime import datetime
from pathlib import Path
from urllib.parse import quote_plus
from playwright.sync_api import sync_playwright, Page, TimeoutError as PlaywrightTimeout

from settings import BASE_DIR, load_config


def load_posted_log(path: Path) -> dict:
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return {"posted_days": [], "history": []}


def save_posted_log(path: Path, data: dict) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def load_csv_posts(csv_path: Path) -> list[dict]:
    with open(csv_path, encoding="utf-8") as f:
        return list(csv.DictReader(f))


AI_METADATA_MARKERS = (
    b"c2pa",
    b"contentcredentials",
    b"trainedalgorithmicmedia",
    b"compositewithtrainedalgorithmicmedia",
    b"generative ai",
    b"synthid",
)


def _normalize_vi(text: str) -> str:
    lowered = text.lower().replace("đ", "d")
    decomposed = unicodedata.normalize("NFD", lowered)
    return "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")


def _has_ai_metadata(path: Path) -> bool:
    try:
        raw = path.read_bytes().lower()
    except OSError:
        return False
    return any(marker in raw for marker in AI_METADATA_MARKERS)


def list_clean_images(assets_dir: Path) -> list[Path]:
    """Liệt kê ảnh sạch (không có metadata C2PA/AI) trong thư mục assets."""
    candidates = sorted(
        p for p in assets_dir.iterdir()
        if p.is_file() and p.suffix.lower() in {".jpg", ".jpeg", ".png"}
    )
    return [p for p in candidates if not _has_ai_metadata(p)]


def load_group_templates(md_path: Path) -> list[dict]:
    """Trích xuất danh sách mẫu bài đăng (kèm phân loại [category] nếu có) từ file markdown."""
    text = md_path.read_text(encoding="utf-8")
    matches = list(re.finditer(r"^### Mẫu (\d+)(?:\s*\[([^\]]+)\])?.*$", text, flags=re.MULTILINE))
    templates = []
    for i, m in enumerate(matches):
        start = m.end()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        block = text[start:end]
        lines = [line.lstrip("> ").rstrip() for line in block.strip().splitlines() if line.strip().startswith(">")]
        if lines:
            templates.append({
                "id": int(m.group(1)),
                "category": (m.group(2) or "general").strip().lower(),
                "text": "\n".join(lines),
            })
    return templates


def pick_media_for_post(row: dict, config: dict) -> tuple[Path | None, Path | None]:
    """Chọn ảnh sạch (tránh ảnh có metadata AI) và video phù hợp cho bài đăng."""
    assets_dir = Path(config["assets_dir"])
    videos_dir = Path(config["output_videos_dir"])
    hint = _normalize_vi(row.get("Goi_Y_Anh_Video") or "")

    clean_imgs = list_clean_images(assets_dir)
    clean_by_name = {p.name.lower(): p for p in clean_imgs}

    keyword_map = [
        ("sen_tai_thu_smart_city.jpg", "sen_tai_thu_smart_city.jpg"),
        ("sen_tai_thu_phong_xong.jpg", "sen_tai_thu_phong_xong.jpg"),
        ("sen_tai_thu_massage_doi.jpg", "sen_tai_thu_massage_doi.jpg"),
        ("sen_tai_thu_sanh_le_tan.jpg", "sen_tai_thu_sanh_le_tan.jpg"),
        ("smart city", "sen_tai_thu_smart_city.jpg"),
        ("tay mo", "sen_tai_thu_smart_city.jpg"),
        ("xong", "sen_tai_thu_phong_xong.jpg"),
        ("vip", "sen_tai_thu_massage_doi.jpg"),
        ("doi", "sen_tai_thu_massage_doi.jpg"),
        ("massage", "sen_tai_thu_massage_doi.jpg"),
        ("bam huyet", "sen_tai_thu_massage_doi.jpg"),
    ]
    img = None
    for key, filename in keyword_map:
        if key in hint and filename.lower() in clean_by_name:
            img = clean_by_name[filename.lower()]
            break
    if img is None:
        pool = [p for p in clean_imgs if p.name != "sen_tai_thu_smart_city.jpg"] or clean_imgs
        if not pool:
            pool = sorted(assets_dir.glob("*.jpg")) + sorted(assets_dir.glob("*.png"))
        if pool:
            idx = (int(row.get("Ngay", 1)) - 1) % len(pool)
            img = pool[idx]

    videos = sorted(videos_dir.glob("*.mp4"))
    vid = None
    if videos:
        idx = (int(row.get("Ngay", 1)) - 1) % len(videos)
        vid = videos[idx]
    return img, vid


def save_screenshot(page: Page, logs_dir: Path, name: str) -> str:
    logs_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    out = logs_dir / f"{ts}_{name}.png"
    page.screenshot(path=str(out))
    return str(out)


def _find_system_browser_channel() -> str | None:
    """Tìm Chrome hoặc Edge đã cài sẵn trên máy để không cần tải Chromium khi mạng chặn."""
    candidates = [
        ("chrome", [
            "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
            shutil.which("google-chrome"),
            shutil.which("google-chrome-stable"),
            str(Path(os.environ.get("PROGRAMFILES", "C:/Program Files")) / "Google/Chrome/Application/chrome.exe"),
            str(Path(os.environ.get("PROGRAMFILES(X86)", "C:/Program Files (x86)")) / "Google/Chrome/Application/chrome.exe"),
            str(Path(os.environ.get("LOCALAPPDATA", "")) / "Google/Chrome/Application/chrome.exe"),
        ]),
        ("msedge", [
            "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
            shutil.which("microsoft-edge"),
            shutil.which("microsoft-edge-stable"),
            str(Path(os.environ.get("PROGRAMFILES(X86)", "C:/Program Files (x86)")) / "Microsoft/Edge/Application/msedge.exe"),
            str(Path(os.environ.get("PROGRAMFILES", "C:/Program Files")) / "Microsoft/Edge/Application/msedge.exe"),
        ]),
    ]
    for channel, paths in candidates:
        if any(path and Path(path).exists() for path in paths):
            return channel
    return None


def _launch_browser_context(p, profile_dir: Path, config: dict, headless: bool):
    profile_dir.mkdir(parents=True, exist_ok=True)
    kwargs = {
        "headless": headless,
        "chromium_sandbox": True,
        "ignore_default_args": ["--enable-automation"],
        "no_viewport": True,
        "args": ["--window-size=1280,860"],
    }
    channel = config.get("browser_channel")
    if not channel and not Path(p.chromium.executable_path).exists():
        channel = _find_system_browser_channel()
    if channel:
        kwargs["channel"] = channel
    try:
        return p.chromium.launch_persistent_context(str(profile_dir), **kwargs)
    except Exception:
        if not sys.platform.startswith("linux"):
            raise
        kwargs["chromium_sandbox"] = False
        return p.chromium.launch_persistent_context(str(profile_dir), **kwargs)


def run_login(config: dict) -> None:
    """Mở trình duyệt thật để người dùng đăng nhập Facebook, TikTok, Threads 1 lần."""
    profile_dir = Path(config["profile_dir"])
    stop = False

    def _handle_stop(signum, frame):
        nonlocal stop
        stop = True

    signal.signal(signal.SIGTERM, _handle_stop)
    print("Đang mở trình duyệt để bạn đăng nhập. Hãy đăng nhập xong rồi đóng cửa sổ trình duyệt.")
    with sync_playwright() as p:
        ctx = _launch_browser_context(p, profile_dir, config, headless=False)
        urls = [
            "https://www.facebook.com/",
            "https://www.tiktok.com/tiktokstudio/upload",
            "https://www.threads.net/",
        ]
        for i, url in enumerate(urls):
            page = ctx.pages[0] if i == 0 and ctx.pages else ctx.new_page()
            page.goto(url, wait_until="domcontentloaded")
        print("Chờ bạn hoàn tất đăng nhập và đóng trình duyệt...")
        while not stop and ctx.pages:
            try:
                ctx.pages[0].wait_for_timeout(500)
            except Exception:
                break
        try:
            ctx.close()
        except Exception:
            pass


def post_to_facebook(page: Page, target_url: str, caption: str, media_path: Path | None, dry_run: bool, logs_dir: Path, tag: str) -> dict:
    """Đăng bài lên Fanpage hoặc Hội nhóm Facebook."""
    page.goto(target_url, wait_until="domcontentloaded", timeout=60000)
    page.wait_for_timeout(4000)

    # Tìm nút mở hộp tạo bài viết
    composer_triggers = [
        "div[role='button']:has-text('Bạn viết gì đi')",
        "span:has-text('Bạn viết gì đi')",
        "div[role='button']:has-text('Bạn đang nghĩ gì')",
        "div[role='button']:has-text('Viết gì đó')",
        "div[role='button']:has-text('Tạo bài viết')",
        "span:has-text('Bạn đang nghĩ gì')",
        "span:has-text('Viết gì đó')",
    ]
    opened = False
    for sel in composer_triggers:
        loc = page.locator(sel).first
        if loc.count() > 0 and loc.is_visible():
            loc.click()
            opened = True
            break

    if not opened:
        shot = save_screenshot(page, logs_dir, f"{tag}_no_composer")
        return {"ok": False, "error": "Không tìm thấy khung tạo bài viết (cần đăng nhập hoặc kiểm tra link)", "screenshot": shot}

    page.wait_for_timeout(2000)
    textbox = page.locator("div[role='dialog'] div[role='textbox']").first
    textbox.wait_for(state="visible", timeout=15000)
    textbox.click()
    textbox.fill(caption)
    page.wait_for_timeout(1000)

    if media_path and media_path.exists():
        file_input = page.locator("div[role='dialog'] input[type='file']").first
        if file_input.count() > 0:
            file_input.set_input_files(str(media_path))
            page.wait_for_timeout(4000)

    shot = save_screenshot(page, logs_dir, f"{tag}_ready")
    if dry_run:
        return {"ok": True, "dry_run": True, "screenshot": shot}

    post_btn = page.locator("div[role='dialog'] div[aria-label='Đăng'], div[role='dialog'] span:has-text('Đăng')").last
    post_btn.click()
    page.wait_for_timeout(5000)
    shot_done = save_screenshot(page, logs_dir, f"{tag}_posted")
    return {"ok": True, "dry_run": False, "screenshot": shot_done}


def post_to_tiktok(page: Page, caption: str, video_path: Path | None, dry_run: bool, logs_dir: Path) -> dict:
    """Đăng video ngắn lên TikTok Studio Web."""
    if not video_path or not video_path.exists():
        return {"ok": False, "error": "Chưa có file video .mp4 trong output_videos/"}

    page.goto("https://www.tiktok.com/tiktokstudio/upload", wait_until="domcontentloaded", timeout=60000)
    page.wait_for_timeout(4000)

    file_input = page.locator("input[type='file']").first
    if file_input.count() == 0:
        shot = save_screenshot(page, logs_dir, "tiktok_no_upload")
        return {"ok": False, "error": "Chưa đăng nhập TikTok Studio hoặc không thấy nút upload", "screenshot": shot}

    file_input.set_input_files(str(video_path))
    page.wait_for_timeout(6000)

    caption_box = page.locator("div[contenteditable='true']").first
    if caption_box.count() > 0:
        caption_box.click()
        page.keyboard.press("Meta+A" if sys.platform == "darwin" else "Control+A")
        caption_box.fill(caption[:2000])
        page.wait_for_timeout(1500)

    shot = save_screenshot(page, logs_dir, "tiktok_ready")
    if dry_run:
        return {"ok": True, "dry_run": True, "screenshot": shot}

    post_btn = page.locator("button:has-text('Đăng'), button:has-text('Post')").last
    post_btn.click()
    page.wait_for_timeout(6000)
    shot_done = save_screenshot(page, logs_dir, "tiktok_posted")
    return {"ok": True, "dry_run": False, "screenshot": shot_done}


def post_to_threads(page: Page, caption: str, image_path: Path | None, dry_run: bool, logs_dir: Path) -> dict:
    """Đăng bài lên Threads."""
    page.goto("https://www.threads.net/", wait_until="domcontentloaded", timeout=60000)
    page.wait_for_timeout(4000)

    create_triggers = [
        "text=/What.s new/i",
        "div[role='button']:has-text('Post')",
        "svg[aria-label='Create']",
        "text='Start a thread'",
        "text='Bắt đầu thread'",
    ]
    opened = False
    for sel in create_triggers:
        loc = page.locator(sel).first
        if loc.count() > 0 and loc.is_visible():
            loc.click()
            opened = True
            break
    if not opened:
        shot = save_screenshot(page, logs_dir, "threads_no_composer")
        return {"ok": False, "error": "Chưa đăng nhập Threads hoặc không thấy nút tạo bài", "screenshot": shot}
    page.wait_for_timeout(2000)
    textbox = page.locator("div[role='textbox']").first
    textbox.fill(caption[:480])
    page.wait_for_timeout(1000)

    if image_path and image_path.exists():
        file_input = page.locator("input[type='file']").first
        if file_input.count() > 0:
            file_input.set_input_files(str(image_path))
            page.wait_for_timeout(3000)

    shot = save_screenshot(page, logs_dir, "threads_ready")
    if dry_run:
        return {"ok": True, "dry_run": True, "screenshot": shot}

    post_btn = page.locator("div[role='button']:has-text('Post'), div[role='button']:has-text('Đăng')").last
    post_btn.click()
    page.wait_for_timeout(4000)
    shot_done = save_screenshot(page, logs_dir, "threads_posted")
    return {"ok": True, "dry_run": False, "screenshot": shot_done}


def post_next_scheduled(config: dict, force_dry_run: bool | None = None) -> dict:
    dry_run = config.get("dry_run", True) if force_dry_run is None else force_dry_run
    posts = load_csv_posts(Path(config["csv_path"]))
    log_path = Path(config["posted_log_path"])
    posted_log = load_posted_log(log_path)
    posted_days = set(posted_log.get("posted_days", []))

    next_row = next((r for r in posts if int(r["Ngay"]) not in posted_days), None)
    if not next_row:
        return {"ok": True, "message": "Đã đăng hết 30 ngày! Hãy reset posted_log.json nếu muốn chạy vòng mới."}

    day_num = int(next_row["Ngay"])
    caption = f"{next_row['Tieu_De_SEO']}\n\n{next_row['Noi_Dung_Bai_Dang']}\n\n{next_row['Hashtag']}"
    img_path, vid_path = pick_media_for_post(next_row, config)
    logs_dir = Path(config["logs_dir"])
    profile_dir = Path(config["profile_dir"])
    profile_dir.mkdir(parents=True, exist_ok=True)

    results = {"day": day_num, "dry_run": dry_run, "channels": {}}

    with sync_playwright() as p:
        ctx = _launch_browser_context(p, profile_dir, config, headless=config.get("headless", False))
        page = ctx.pages[0] if ctx.pages else ctx.new_page()

        if config.get("enable_facebook_page") and config.get("facebook_page_url"):
            try:
                results["channels"]["facebook_page"] = post_to_facebook(
                    page, config["facebook_page_url"], caption, img_path, dry_run, logs_dir, f"fb_day{day_num}"
                )
            except PlaywrightTimeout as e:
                results["channels"]["facebook_page"] = {"ok": False, "error": str(e)}

        if config.get("enable_tiktok"):
            try:
                results["channels"]["tiktok"] = post_to_tiktok(page, caption, vid_path, dry_run, logs_dir)
            except PlaywrightTimeout as e:
                results["channels"]["tiktok"] = {"ok": False, "error": str(e)}

        if config.get("enable_threads"):
            try:
                results["channels"]["threads"] = post_to_threads(page, caption, img_path, dry_run, logs_dir)
            except PlaywrightTimeout as e:
                results["channels"]["threads"] = {"ok": False, "error": str(e)}

        ctx.close()

    if not dry_run and any(v.get("ok") for v in results["channels"].values()):
        posted_log.setdefault("posted_days", []).append(day_num)
    posted_log.setdefault("history", []).append({"time": datetime.now().isoformat(), **results})
    save_posted_log(log_path, posted_log)
    return results


GROUP_SEARCH_KEYWORDS = [
    "voucher spa massage ha noi",
    "thanh ly voucher spa ha noi",
    "mua ban voucher ha noi",
    "sen tai thu",
    "massage tri lieu ha noi",
    "cu dan vinhomes smart city tay mo",
    "cho cu dan long bien nguyen son",
    "cho cu dan dong da thai thinh",
    "cho cu dan cau giay pham van dong",
    "cho cu dan ba dinh van cao",
    "cho cu dan tay ho lac long quan",
    "cho cu dan hoan kiem hai ba trung",
    "cho cu dan times city minh khai",
    "cho cu dan thanh xuan royal city",
    "cho cu dan ha dong my dinh",
]

EXCLUDED_GROUP_TERMS = (
    "tai nghe",
    "sennheiser",
    "hoa sen",
    "hoa sung",
    "sen da",
    "sen voi",
    "sen tam",
    "sen cay",
    "giay cau long",
    "can cau",
    "tuyen nhan vien",
    "chuyen nhuong",
    "cho thue can ho",
    "mua ban nha dat",
    "tu lanh",
    "may giat",
    "sofa",
    "xe dap",
    "bac giang",
    "long son",
    "do spa",
    "ghe massage",
    "shopee",
    "antigravity",
    "iphone",
)


def _is_relevant_group_name(name: str) -> bool:
    norm = _normalize_vi(name)
    return not any(term in norm for term in EXCLUDED_GROUP_TERMS)


def _load_found_group_names() -> dict[str, str]:
    found_path = BASE_DIR / "found_groups.json"
    if not found_path.exists():
        return {}
    try:
        items = json.loads(found_path.read_text(encoding="utf-8"))
        return {g["url"]: g.get("name", "") for g in items if isinstance(g, dict) and g.get("url")}
    except Exception:
        return {}


def classify_group(url: str, name: str = "") -> str:
    """Phân loại nhóm để chọn đúng bộ kịch bản và ảnh phù hợp."""
    norm = _normalize_vi(f"{name} {url}")
    if any(k in norm for k in ("voucher", "vocher", "coupon", "thanh ly ve", "thanh ly sen tai thu", "san sale")):
        return "voucher"
    if any(k in norm for k in ("massage", "tri lieu", "huong sen", "di an, di choi", "di choi")):
        return "massage"
    if any(k in norm for k in ("smart city", "smartcity", "tay mo", "vinsmart")):
        return "cudan_smartcity"
    if any(k in norm for k in ("pham van dong", "cau giay", "the nine", "nghia do", "nghia tan", "dich vong", "ngoai giao doan", "ecohome", "tay ho", "pham hung", "my dinh", "cau dien", "phu dien", "phuc dien", "van cao", "ba dinh", "flc", "gardenia", "giao luu")):
        return "cudan_phamvandong"
    if any(k in norm for k in ("thai thinh", "thai ha", "yen lang", "dong da")):
        return "cudan_thaithinh"
    if any(k in norm for k in ("long bien", "nguyen son", "khai son", "ngoc thuy", "thach ban", "thach cau", "bat khoi", "gia lam", "thuong thanh")):
        return "cudan_longbien"
    return "cudan_chung"


def pick_group_template(templates: list[dict], category: str, recent_ids: list[int]) -> dict:
    pool = [t for t in templates if t["category"] == category]
    if not pool and category.startswith("cudan_"):
        pool = [t for t in templates if t["category"] == "cudan_chung"]
    if not pool:
        pool = templates
    fresh = [t for t in pool if t["id"] not in recent_ids]
    return random.choice(fresh or pool)


def pick_group_image(category: str, clean_imgs: list[Path], idx: int) -> Path | None:
    if not clean_imgs:
        return None
    by_name = {p.name: p for p in clean_imgs}
    if category == "cudan_smartcity" and "sen_tai_thu_smart_city.jpg" in by_name:
        pool = [by_name["sen_tai_thu_smart_city.jpg"]] + [
            p for p in clean_imgs if p.name != "sen_tai_thu_smart_city.jpg"
        ]
    else:
        pool = [p for p in clean_imgs if p.name != "sen_tai_thu_smart_city.jpg"] or clean_imgs
    return pool[idx % len(pool)]


def _extract_groups_from_page(page: Page, source_label: str) -> list[dict]:
    """Trích xuất tên và URL chuẩn của các Facebook Group từ trang hiện tại."""
    raw = page.evaluate(
        """() => {
            const out = [];
            for (const a of document.querySelectorAll('a[href*="/groups/"]')) {
                const href = a.href || '';
                const text = (a.innerText || '').trim().replace(/\\s+/g, ' ');
                if (href && text && text.length >= 4) out.push({ href, text });
            }
            return out;
        }"""
    )
    skip_slugs = {"feed", "discover", "joins", "create", "notifications", "search"}
    found = []
    seen = set()
    for item in raw:
        m = re.match(r"https://(?:www|m)\.facebook\.com/groups/([^/?#]+)", item["href"])
        if not m:
            continue
        slug = m.group(1)
        if slug in skip_slugs or slug.startswith("permalink"):
            continue
        clean_url = f"https://www.facebook.com/groups/{slug}/"
        if clean_url in seen:
            continue
        seen.add(clean_url)
        found.append({"name": item["text"][:100], "url": clean_url, "source": source_label})
    return found


def find_facebook_groups(config: dict) -> dict:
    """Quét các nhóm đã tham gia và tìm nhóm mới phù hợp theo từ khóa."""
    profile_dir = Path(config["profile_dir"])
    profile_dir.mkdir(parents=True, exist_ok=True)
    out_path = BASE_DIR / "found_groups.json"

    all_groups: dict[str, dict] = {}
    with sync_playwright() as p:
        ctx = _launch_browser_context(p, profile_dir, config, headless=config.get("headless", False))
        page = ctx.pages[0] if ctx.pages else ctx.new_page()

        # 1. Quét các nhóm bạn đã tham gia sẵn
        try:
            page.goto("https://www.facebook.com/groups/joins/", wait_until="domcontentloaded", timeout=45000)
            page.wait_for_timeout(4000)
            for g in _extract_groups_from_page(page, "Đã tham gia"):
                all_groups[g["url"]] = g
        except Exception as e:
            print("Lỗi quét nhóm đã tham gia:", e)

        # 2. Tìm thêm nhóm theo từ khóa khu vực & voucher (lọc bỏ nhóm lạc chủ đề)
        for kw in GROUP_SEARCH_KEYWORDS:
            try:
                url = f"https://www.facebook.com/search/groups/?q={quote_plus(kw)}"
                page.goto(url, wait_until="domcontentloaded", timeout=45000)
                page.wait_for_timeout(3500)
                for g in _extract_groups_from_page(page, f"Tìm: {kw}"):
                    if _is_relevant_group_name(g["name"]):
                        all_groups.setdefault(g["url"], g)
            except Exception as e:
                print(f"Lỗi tìm nhóm '{kw}':", e)

        ctx.close()

    groups_list = list(all_groups.values())
    out_path.write_text(json.dumps(groups_list, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"ok": True, "total": len(groups_list), "file": str(out_path), "sample": groups_list[:10]}


def post_facebook_groups(config: dict, force_dry_run: bool | None = None) -> dict:
    dry_run = config.get("dry_run", True) if force_dry_run is None else force_dry_run
    group_urls = [u.strip() for u in config.get("facebook_group_urls", []) if u.strip()]
    if not group_urls:
        return {"ok": False, "error": "Chưa cấu hình facebook_group_urls trong config.json"}

    templates = load_group_templates(Path(config["groups_md_path"]))
    if not templates:
        return {"ok": False, "error": "Không tìm thấy mẫu bài nào trong groups_md_path"}

    assets_dir = Path(config["assets_dir"])
    clean_imgs = list_clean_images(assets_dir)
    if not clean_imgs:
        clean_imgs = sorted(assets_dir.glob("*.jpg")) + sorted(assets_dir.glob("*.png"))

    max_per_day = int(config.get("max_groups_per_day", config.get("max_groups_per_run", 2)))
    max_per_run = int(config.get("max_groups_per_run", max_per_day))

    log_path = Path(config["posted_log_path"])
    posted_log = load_posted_log(log_path)
    today_key = datetime.now().strftime("%Y-%m-%d")
    daily_counts = posted_log.setdefault("group_daily_counts", {})
    today_count = int(daily_counts.get(today_key, 0))

    if not dry_run and today_count >= max_per_day:
        return {
            "ok": True,
            "dry_run": False,
            "today_count": today_count,
            "max_per_day": max_per_day,
            "message": f"Hôm nay đã đăng đủ {today_count}/{max_per_day} nhóm.",
            "groups": [],
        }

    remaining_today = max_per_run if dry_run else max(0, max_per_day - today_count)
    target_posts = min(max_per_run, remaining_today, len(group_urls))
    max_attempts = min(len(group_urls), max(target_posts * 4, 6))

    cursor = int(posted_log.get("group_cursor", 0)) % len(group_urls)
    recent_ids = list(posted_log.get("recent_group_template_ids", []))[-6:]
    group_names = _load_found_group_names()

    profile_dir = Path(config["profile_dir"])
    logs_dir = Path(config["logs_dir"])
    results = {
        "dry_run": dry_run,
        "target_posts": target_posts,
        "posted_count": 0,
        "today_count": today_count,
        "max_per_day": max_per_day,
        "groups": [],
    }

    attempts = 0
    with sync_playwright() as p:
        ctx = _launch_browser_context(p, profile_dir, config, headless=config.get("headless", False))
        page = ctx.pages[0] if ctx.pages else ctx.new_page()

        while attempts < max_attempts and results["posted_count"] < target_posts:
            g_url = group_urls[(cursor + attempts) % len(group_urls)]
            attempts += 1
            category = classify_group(g_url, group_names.get(g_url, ""))
            tpl = pick_group_template(templates, category, recent_ids)
            img = pick_group_image(category, clean_imgs, cursor + attempts - 1)
            try:
                res = post_to_facebook(page, g_url, tpl["text"], img, dry_run, logs_dir, f"group_{attempts}")
            except Exception as e:
                res = {"ok": False, "error": str(e)}
            results["groups"].append({
                "url": g_url,
                "category": category,
                "template_id": tpl["id"],
                "image": img.name if img else None,
                **res,
            })
            if res.get("ok"):
                results["posted_count"] += 1
                recent_ids = (recent_ids + [tpl["id"]])[-6:]
                if not dry_run:
                    today_count += 1
                    results["today_count"] = today_count
                if not dry_run and results["posted_count"] < target_posts:
                    delay = random.randint(
                        config.get("group_delay_seconds_min", 120),
                        config.get("group_delay_seconds_max", 300),
                    )
                    time.sleep(delay)

        ctx.close()

    if not dry_run:
        posted_log["group_cursor"] = (cursor + attempts) % len(group_urls)
        posted_log["recent_group_template_ids"] = recent_ids
        daily_counts[today_key] = today_count
    posted_log.setdefault("group_history", []).append({"time": datetime.now().isoformat(), **results})
    save_posted_log(log_path, posted_log)
    return results


def _send_messenger_dm(ctx, profile_url: str, message: str, dry_run: bool, logs_dir: Path, idx: int) -> dict:
    """Mở trang cá nhân người comment và nhắn tin Messenger."""
    dm_page = ctx.new_page()
    try:
        dm_page.goto(profile_url, wait_until="domcontentloaded", timeout=45000)
        dm_page.wait_for_timeout(3000)
        msg_btn = dm_page.locator('div[role="button"]:has-text("Nhắn tin"), div[role="button"]:has-text("Message"), a[aria-label*="Nhắn tin" i], a[aria-label*="Message" i]').first
        if msg_btn.count() == 0:
            shot = save_screenshot(dm_page, logs_dir, f"dm_no_btn_{idx}")
            return {"ok": False, "error": "Không thấy nút Nhắn tin trên trang cá nhân", "screenshot": shot}
        msg_btn.click()
        dm_page.wait_for_timeout(2500)

        chat_box = dm_page.locator('div[role="textbox"][aria-label*="Tin nhắn" i], div[role="textbox"][aria-label*="Message" i], div[contenteditable="true"][role="textbox"]').last
        if chat_box.count() == 0:
            shot = save_screenshot(dm_page, logs_dir, f"dm_no_box_{idx}")
            return {"ok": False, "error": "Không mở được khung chat Messenger", "screenshot": shot}
        chat_box.click()
        dm_page.keyboard.type(message, delay=20)
        dm_page.wait_for_timeout(800)

        if dry_run:
            shot = save_screenshot(dm_page, logs_dir, f"dm_ready_{idx}")
            return {"ok": True, "dry_run": True, "screenshot": shot}

        dm_page.keyboard.press("Enter")
        dm_page.wait_for_timeout(2500)
        shot = save_screenshot(dm_page, logs_dir, f"dm_sent_{idx}")
        return {"ok": True, "dry_run": False, "screenshot": shot}
    finally:
        dm_page.close()


def _is_user_profile_url(href: str) -> bool:
    if not href or "facebook.com" not in href and not href.startswith("/"):
        return False
    low = href.lower()
    excluded = ["/groups/", "/posts/", "/photo", "/watch", "/hashtag/", "/events/", "/pages/", "/reel/", "/stories/", "comment_id="]
    if any(x in low for x in excluded):
        return False
    return "/user/" in low or "profile.php?id=" in low or bool(re.match(r"^(https?://(www\.)?facebook\.com)?/[a-zA-Z0-9.\-_]+/?(\?.*)?$", href))


def _is_voucher_post(page: Page) -> bool:
    """Kiểm tra bài viết có đúng là bài bán voucher Sen Tài Thu của mình không."""
    try:
        main_el = page.locator('div[role="main"]').first
        body_text = (main_el.inner_text() if main_el.count() > 0 else page.inner_text("body")).lower()
    except Exception:
        return False
    has_brand = "sen tài thu" in body_text or "sen tai thu" in body_text
    has_voucher_or_phone = any(k in body_text for k in ["0392 222 170", "0392222170", "voucher", "31/12/2027"])
    return has_brand and has_voucher_or_phone


def _find_target_comment_block(page: Page, comment_id: str | None):
    """Tìm đúng khối bình luận theo comment_id trên URL."""
    if comment_id:
        link = page.locator(f'a[href*="comment_id={comment_id}"]').first
        if link.count() > 0:
            block = link.locator('xpath=ancestor::div[@role="article"][1]')
            if block.count() > 0:
                return block
    articles = page.locator('div[role="article"]')
    if articles.count() > 1:
        return articles.nth(1)
    return None


def check_and_reply_comments(config: dict, force_dry_run: bool | None = None) -> dict:
    """Quét thông báo comment mới trên bài bán voucher, trả lời công khai và inbox khách."""
    dry_run = config.get("dry_run", True) if force_dry_run is None else force_dry_run
    log_path = Path(config["posted_log_path"])
    posted_log = load_posted_log(log_path)
    handled = set(posted_log.get("handled_comments", []))

    profile_dir = Path(config["profile_dir"])
    logs_dir = Path(config["logs_dir"])
    reply_text = "Mình vừa nhắn tin cho bạn rồi, bạn check mục Tin nhắn chờ hoặc nhắn Zalo 0392 222 170 mình báo giá nhanh nhé."
    dm_text = "Chào bạn, mình thấy bạn vừa quan tâm voucher Sen Tài Thu. Bạn định đi cơ sở nào, mấy người và gói 60p, 90p hay 120p để mình báo giá ưu đãi với hỗ trợ đặt lịch giúp luôn nhé?"

    results = {"dry_run": dry_run, "checked": 0, "processed": []}
    with sync_playwright() as p:
        ctx = _launch_browser_context(p, profile_dir, config, headless=config.get("headless", False))
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.goto("https://www.facebook.com/notifications", wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(4000)

        notif_links = page.locator('a[href*="comment_id="]')
        candidates = []
        seen_urls = set()
        for i in range(min(notif_links.count(), 40)):
            a = notif_links.nth(i)
            href = a.get_attribute("href") or ""
            txt = (a.inner_text() or "").strip()
            low = txt.lower()
            if not href or href in seen_urls:
                continue
            # Bỏ qua thông báo gắn thẻ ảnh hoặc bài không phải bình luận vào bài viết
            if any(skip in low for skip in ["gắn thẻ", "tagged", "ảnh mà bạn", "photo you"]):
                continue
            if any(k in low for k in ["bình luận về bài viết", "commented on your post", "đã bình luận trong", "commented in", "trả lời bình luận", "replied to"]):
                full_url = href if href.startswith("http") else f"https://www.facebook.com{href}"
                key = full_url.split("&__cft__")[0]
                if key not in handled:
                    seen_urls.add(href)
                    candidates.append((key, full_url, txt[:100]))
            if len(candidates) >= 5:
                break

        results["checked"] = len(candidates)
        for idx, (key, url, preview) in enumerate(candidates, 1):
            item_res = {"url": url, "preview": preview, "reply": None, "dm": None}
            try:
                page.goto(url, wait_until="domcontentloaded", timeout=60000)
                page.wait_for_timeout(3500)

                if not _is_voucher_post(page):
                    item_res["skipped"] = "Không phải bài bán voucher Sen Tài Thu của bạn"
                    if not dry_run:
                        posted_log.setdefault("handled_comments", []).append(key)
                    results["processed"].append(item_res)
                    continue

                m_cid = re.search(r"comment_id=(\d+)", url)
                comment_id = m_cid.group(1) if m_cid else None
                comment_block = _find_target_comment_block(page, comment_id)
                if comment_block is None:
                    item_res["skipped"] = "Không xác định được đúng bình luận mục tiêu"
                    results["processed"].append(item_res)
                    continue

                reply_btn = comment_block.locator('div[role="button"]:has-text("Phản hồi"), div[role="button"]:has-text("Reply")').first
                if reply_btn.count() > 0:
                    reply_btn.click()
                    page.wait_for_timeout(1200)
                    box = page.locator('div[role="textbox"][contenteditable="true"]').last
                    if box.count() > 0:
                        box.click()
                        page.keyboard.type(reply_text, delay=20)
                        page.wait_for_timeout(600)
                        if dry_run:
                            shot = save_screenshot(page, logs_dir, f"comment_reply_ready_{idx}")
                            item_res["reply"] = {"ok": True, "dry_run": True, "screenshot": shot}
                        else:
                            page.keyboard.press("Enter")
                            page.wait_for_timeout(2000)
                            shot = save_screenshot(page, logs_dir, f"comment_replied_{idx}")
                            item_res["reply"] = {"ok": True, "dry_run": False, "screenshot": shot}
                    else:
                        item_res["reply"] = {"ok": False, "error": "Không thấy ô nhập phản hồi"}
                else:
                    item_res["reply"] = {"ok": False, "error": "Không thấy nút Phản hồi"}

                p_url = None
                links = comment_block.locator('a[href]')
                for li in range(min(links.count(), 8)):
                    cand_href = links.nth(li).get_attribute("href") or ""
                    if _is_user_profile_url(cand_href):
                        p_url = cand_href if cand_href.startswith("http") else f"https://www.facebook.com{cand_href}"
                        break

                if p_url:
                    item_res["dm"] = _send_messenger_dm(ctx, p_url, dm_text, dry_run, logs_dir, idx)
                else:
                    item_res["dm"] = {"ok": False, "error": "Không tìm thấy link trang cá nhân người bình luận"}

                if not dry_run and ((item_res["reply"] and item_res["reply"].get("ok")) or (item_res["dm"] and item_res["dm"].get("ok"))):
                    posted_log.setdefault("handled_comments", []).append(key)
            except Exception as e:
                item_res["error"] = str(e)
            results["processed"].append(item_res)

        ctx.close()

    save_posted_log(log_path, posted_log)
    return results


def main():
    parser = argparse.ArgumentParser(description="Tool tự động đăng bài Sen Tài Thu")
    parser.add_argument("--login", action="store_true", help="Mở trình duyệt để đăng nhập các kênh 1 lần")
    parser.add_argument("--post-next", action="store_true", help="Đăng bài tiếp theo từ CSV")
    parser.add_argument("--post-groups", action="store_true", help="Rải bài vào danh sách Hội nhóm Facebook")
    parser.add_argument("--find-groups", action="store_true", help="Quét nhóm đã tham gia & tìm nhóm mới phù hợp")
    parser.add_argument("--check-comments", action="store_true", help="Quét thông báo comment mới, trả lời công khai và inbox khách")
    parser.add_argument("--dry-run", action="store_true", help="Ép chạy thử (không bấm nút Đăng)")
    parser.add_argument("--live", action="store_true", help="Ép chạy thật (bấm nút Đăng)")
    parser.add_argument("--status", action="store_true", help="Xem trạng thái đã đăng")
    args = parser.parse_args()

    config = load_config()
    force_dry = True if args.dry_run else (False if args.live else None)

    if args.login:
        run_login(config)
    elif args.post_next:
        print(json.dumps(post_next_scheduled(config, force_dry), ensure_ascii=False, indent=2))
    elif args.post_groups:
        print(json.dumps(post_facebook_groups(config, force_dry), ensure_ascii=False, indent=2))
    elif args.find_groups:
        print(json.dumps(find_facebook_groups(config), ensure_ascii=False, indent=2))
    elif args.check_comments:
        print(json.dumps(check_and_reply_comments(config, force_dry), ensure_ascii=False, indent=2))
    elif args.status:
        log = load_posted_log(Path(config["posted_log_path"]))
        videos = [p.name for p in sorted(Path(config["output_videos_dir"]).glob("*.mp4"))]
        today_key = datetime.now().strftime("%Y-%m-%d")
        print(json.dumps({
            "posted_days": log.get("posted_days", []),
            "videos": videos,
            "history_count": len(log.get("history", [])),
            "configured_groups": len(config.get("facebook_group_urls", [])),
            "group_today_count": int(log.get("group_daily_counts", {}).get(today_key, 0)),
            "max_groups_per_day": int(config.get("max_groups_per_day", config.get("max_groups_per_run", 2))),
        }, ensure_ascii=False, indent=2))
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
