"""Tự động dựng video ngắn dọc 9:16 (1080x1920) từ ảnh bảng giá & ảnh thực tế bằng Pillow + FFmpeg."""

import os
import subprocess
import tempfile
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

from settings import load_config

VIDEO_PRESETS = [
    {
        "filename": "01_bang_gia_thai_thinh.mp4",
        "images": ["TaiThu1.png"],
        "hook": "Sen Tài Thu 49/110 Thái Thịnh - Chỉ từ 395k!",
        "cta": "Zalo / Book lịch: 0392 222 170",
    },
    {
        "filename": "02_bang_gia_5_co_so.mp4",
        "images": ["TaiThu2.png"],
        "hook": "Tiết kiệm tới 110k/vé tại 5 cơ sở Hà Nội!",
        "cta": "Có thẻ giấy hạn 31/12/2027 - Zalo: 0392 222 170",
    },
    {
        "filename": "03_tong_hop_6_co_so.mp4",
        "images": ["TaiThu1.png", "TaiThu2.png"],
        "hook": "Đừng mua vé ở quầy trước khi xem bảng giá này!",
        "cta": "Đủ 4 bước: Xông - Tắm - Massage - Ăn nhẹ | 0392 222 170",
    },
]


def find_unicode_font() -> str | None:
    """Tìm font hỗ trợ tiếng Việt có sẵn trên hệ thống."""
    candidates = [
        str(Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts" / "arialbd.ttf"),
        "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
        "/Library/Fonts/Arial Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/dejavu-sans-fonts/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/google-noto/NotoSans-Bold.ttf",
        "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
        "/usr/share/fonts/liberation-sans/LiberationSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    ]
    for path in candidates:
        if os.path.exists(path):
            return path
    for root, _, files in os.walk("/usr/share/fonts"):
        for f in files:
            if f.lower().endswith(".ttf") and ("sans" in f.lower() or "noto" in f.lower()):
                return os.path.join(root, f)
    return None


def wrap_text(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.ImageFont, max_width: int) -> list[str]:
    words = text.split()
    lines = []
    current = ""
    for w in words:
        test = f"{current} {w}".strip()
        bbox = draw.textbbox((0, 0), test, font=font)
        if bbox[2] - bbox[0] <= max_width:
            current = test
        else:
            if current:
                lines.append(current)
            current = w
    if current:
        lines.append(current)
    return lines


def compose_vertical_frame(img_path: Path, hook: str, cta: str, out_frame: Path) -> None:
    """Tạo khung hình 1080x1920 sắc nét với banner Hook ở trên và CTA ở dưới."""
    w, h = 1080, 1920
    canvas = Image.new("RGB", (w, h), (16, 56, 63))  # Xanh ngọc đậm đồng bộ TaiThu
    draw = ImageDraw.Draw(canvas)

    font_path = find_unicode_font()
    font_hook = ImageFont.truetype(font_path, 46) if font_path else ImageFont.load_default()
    font_cta = ImageFont.truetype(font_path, 38) if font_path else ImageFont.load_default()

    # Vẽ ảnh chính vào giữa (chừa lề trên 230px cho Hook, lề dưới 170px cho CTA)
    src = Image.open(img_path).convert("RGB")
    avail_w = w - 60
    avail_h = h - 420
    src.thumbnail((avail_w, avail_h), Image.Resampling.LANCZOS)
    x_offset = (w - src.width) // 2
    y_offset = 230 + (avail_h - src.height) // 2
    canvas.paste(src, (x_offset, y_offset))

    # Vẽ chữ Hook ở trên
    hook_lines = wrap_text(draw, hook, font_hook, w - 100)
    y_text = 55
    for line in hook_lines[:3]:
        bbox = draw.textbbox((0, 0), line, font=font_hook)
        tw = bbox[2] - bbox[0]
        draw.text(((w - tw) // 2, y_text), line, fill=(245, 214, 146), font=font_hook)
        y_text += 58

    # Vẽ thanh CTA ở dưới
    draw.rectangle([(40, h - 150), (w - 40, h - 45)], fill=(214, 175, 102), outline=(255, 240, 200), width=3)
    cta_lines = wrap_text(draw, cta, font_cta, w - 120)
    y_cta = h - 125 if len(cta_lines) == 1 else h - 140
    for line in cta_lines[:2]:
        bbox = draw.textbbox((0, 0), line, font=font_cta)
        tw = bbox[2] - bbox[0]
        draw.text(((w - tw) // 2, y_cta), line, fill=(16, 56, 63), font=font_cta)
        y_cta += 44

    canvas.save(out_frame, quality=95)


def build_video_from_frames(frames: list[Path], out_mp4: Path, duration_per_frame: int = 8) -> None:
    """Dùng FFmpeg ghép các frame thành video MP4 1080x1920 chuẩn TikTok/Reels."""
    with tempfile.TemporaryDirectory() as tmpdir:
        concat_file = Path(tmpdir) / "concat.txt"
        lines = []
        for f in frames:
            filename = f.as_posix().replace("'", "'\\''")
            lines.append(f"file '{filename}'")
            lines.append(f"duration {duration_per_frame}")
        last_filename = frames[-1].as_posix().replace("'", "'\\''")
        lines.append(f"file '{last_filename}'")
        concat_file.write_text("\n".join(lines), encoding="utf-8")

        cmd = [
            "ffmpeg",
            "-y",
            "-f", "concat",
            "-safe", "0",
            "-i", str(concat_file),
            "-vf", "fps=30,format=yuv420p",
            "-c:v", "mpeg4",
            "-q:v", "3",
            "-movflags", "+faststart",
            str(out_mp4),
        ]
        subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)


def generate_all_videos() -> list[str]:
    config = load_config()
    assets_dir = Path(config["assets_dir"])
    out_dir = Path(config["output_videos_dir"])
    out_dir.mkdir(parents=True, exist_ok=True)

    created = []
    with tempfile.TemporaryDirectory() as tmpdir:
        for preset in VIDEO_PRESETS:
            frame_paths = []
            for idx, img_name in enumerate(preset["images"]):
                img_path = assets_dir / img_name
                if not img_path.exists():
                    continue
                frame_out = Path(tmpdir) / f"{preset['filename']}_{idx}.jpg"
                compose_vertical_frame(img_path, preset["hook"], preset["cta"], frame_out)
                frame_paths.append(frame_out)

            if frame_paths:
                out_mp4 = out_dir / preset["filename"]
                dur = 15 if len(frame_paths) == 1 else 8
                build_video_from_frames(frame_paths, out_mp4, duration_per_frame=dur)
                created.append(str(out_mp4))
    return created


if __name__ == "__main__":
    videos = generate_all_videos()
    print(f"Đã tạo {len(videos)} video:")
    for v in videos:
        print(" -", v)
