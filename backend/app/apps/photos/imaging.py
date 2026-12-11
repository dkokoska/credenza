from __future__ import annotations

from datetime import datetime, timezone
import io
import math
from pathlib import Path
import shutil
import struct
import subprocess
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageOps

try:
    import pillow_heif

    pillow_heif.register_heif_opener()
    HEIF_SUPPORTED = True
except Exception:
    HEIF_SUPPORTED = False

from .geocoder import reverse_geocode_offline

PHOTO_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp", ".tif", ".tiff", ".heic", ".heif"}
RAW_EXTS = {".cr2", ".cr3", ".nef", ".arw", ".dng", ".raf", ".orf", ".rw2"}
VIDEO_EXTS = {".mp4", ".mov", ".m4v", ".webm"}
ALL_MEDIA_EXTS = PHOTO_EXTS | RAW_EXTS | VIDEO_EXTS


def classify_media_type(ext: str) -> Optional[str]:
    low = (ext or "").lower()
    if low in RAW_EXTS:
        return "raw"
    if low in VIDEO_EXTS:
        return "video"
    if low in PHOTO_EXTS:
        return "photo"
    return None


def extract_embedded_jpeg_from_raw(file_path: Path) -> Optional[bytes]:
    """Scan camera RAW container for its largest embedded JPEG preview (CR2/CR3/NEF/ARW/DNG)."""
    try:
        data = file_path.read_bytes()
    except OSError:
        return None

    best_bytes: Optional[bytes] = None
    best_size = 0
    pos = 0
    limit = len(data)

    while pos < limit - 4:
        start = data.find(b"\xff\xd8\xff", pos)
        if start < 0:
            break
        end = data.find(b"\xff\xd9", start + 4)
        if end < 0:
            break
        seg_len = end + 2 - start
        if seg_len >= 16_384 and seg_len > best_size:
            candidate = data[start : end + 2]
            try:
                with Image.open(io.BytesIO(candidate)) as im:
                    im.verify()
                best_bytes = candidate
                best_size = seg_len
            except Exception:
                pass
        pos = start + 3

    return best_bytes


def _open_display_image(source_path: Path, media_type: str) -> Image.Image:
    if media_type == "raw":
        try:
            with Image.open(source_path) as im:
                im = ImageOps.exif_transpose(im)
                return im.convert("RGB")
        except Exception:
            preview = extract_embedded_jpeg_from_raw(source_path)
            if preview:
                with Image.open(io.BytesIO(preview)) as im:
                    im = ImageOps.exif_transpose(im)
                    return im.convert("RGB")
            return _render_placeholder_image(source_path.name, badge="RAW PREVIEW UNAVAILABLE")

    with Image.open(source_path) as im:
        im = ImageOps.exif_transpose(im)
        return im.convert("RGB")


def _render_placeholder_image(title: str, badge: str = "MEDIA", subtitle: str = "") -> Image.Image:
    img = Image.new("RGB", (640, 420), (15, 23, 42))
    draw = ImageDraw.Draw(img)
    draw.rectangle([20, 20, 620, 400], outline=(51, 65, 85), width=3)
    draw.rectangle([36, 36, 180, 70], fill=(16, 185, 129))
    draw.text((48, 46), badge[:18], fill=(10, 15, 25))
    draw.text((40, 175), title[:48], fill=(226, 232, 240))
    if subtitle:
        draw.text((40, 210), subtitle[:54], fill=(148, 163, 184))
    return img


def _dms_to_decimal(coords: Any, ref: str) -> Optional[float]:
    try:
        vals = list(coords)
        if len(vals) < 3:
            return None
        d = float(vals[0])
        m = float(vals[1])
        s = float(vals[2])
        dec = d + m / 60.0 + s / 3600.0
        if str(ref or "").strip().upper() in ("S", "W"):
            dec = -abs(dec)
        if math.isnan(dec) or math.isinf(dec):
            return None
        return round(dec, 6)
    except Exception:
        return None


def _parse_exif_datetime(raw: Any) -> Optional[str]:
    text = str(raw or "").strip().replace("\x00", "")
    if not text:
        return None
    for fmt in ("%Y:%m:%d %H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y:%m:%d %H:%M", "%Y-%m-%dT%H:%M:%S"):
        try:
            dt = datetime.strptime(text[:19], fmt).replace(tzinfo=timezone.utc)
            return dt.isoformat()
        except ValueError:
            continue
    return None


def _to_float_ratio(val: Any) -> Optional[float]:
    try:
        f = float(val)
        return round(f, 3) if not math.isnan(f) and f > 0 else None
    except Exception:
        return None


def _format_shutter(val: Any) -> str:
    try:
        sec = float(val)
        if sec <= 0 or math.isnan(sec):
            return ""
        if sec >= 1.0:
            return f"{sec:.1f}s".rstrip("0").rstrip(".") + ("s" if not f"{sec:.1f}".endswith("s") else "")
        denom = max(1, int(round(1.0 / sec)))
        return f"1/{denom}s"
    except Exception:
        return ""


def extract_exif_metadata(source_path: Path, media_type: str) -> Dict[str, Any]:
    out: Dict[str, Any] = {
        "captured_at": None,
        "camera_make": "",
        "camera_model": "",
        "lens_model": "",
        "focal_length_mm": None,
        "aperture": None,
        "shutter_speed": "",
        "iso": None,
        "gps_lat": None,
        "gps_lon": None,
        "location_label": "",
    }
    if media_type == "video":
        return out

    raw_source: Any = source_path
    if media_type == "raw":
        preview = extract_embedded_jpeg_from_raw(source_path)
        if preview:
            raw_source = io.BytesIO(preview)

    try:
        with Image.open(raw_source) as im:
            exif = im.getexif()
            if not exif:
                return out

            out["camera_make"] = str(exif.get(271) or "").strip()
            out["camera_model"] = str(exif.get(272) or "").strip()

            dt_str = _parse_exif_datetime(exif.get(306))
            try:
                ifd = exif.get_ifd(0x8769)
            except Exception:
                ifd = {}

            if isinstance(ifd, dict):
                dt_orig = _parse_exif_datetime(ifd.get(36867) or ifd.get(36868))
                if dt_orig:
                    dt_str = dt_orig
                out["lens_model"] = str(ifd.get(42036) or "").strip()
                out["focal_length_mm"] = _to_float_ratio(ifd.get(37386))
                out["aperture"] = _to_float_ratio(ifd.get(33437))
                out["shutter_speed"] = _format_shutter(ifd.get(33434))
                iso_raw = ifd.get(34855) or ifd.get(34867)
                if iso_raw is not None:
                    try:
                        if isinstance(iso_raw, (list, tuple)):
                            iso_raw = iso_raw[0]
                        out["iso"] = int(iso_raw)
                    except Exception:
                        pass

            out["captured_at"] = dt_str

            try:
                gps_ifd = exif.get_ifd(0x8825)
            except Exception:
                gps_ifd = {}
            if isinstance(gps_ifd, dict) and gps_ifd:
                lat = _dms_to_decimal(gps_ifd.get(2), str(gps_ifd.get(1) or "N"))
                lon = _dms_to_decimal(gps_ifd.get(4), str(gps_ifd.get(3) or "E"))
                if lat is not None and lon is not None:
                    out["gps_lat"] = lat
                    out["gps_lon"] = lon
                    out["location_label"] = reverse_geocode_offline(lat, lon)
    except Exception:
        pass

    return out


def compute_dhash_sharpness_palette(img: Image.Image) -> Tuple[str, float, List[str]]:
    """Compute 64-bit dHash hex, Laplacian-style gradient sharpness, and 5 dominant hex colors."""
    # 1. 64-bit horizontal gradient hash (9x8 grayscale)
    small = img.convert("L").resize((9, 8), Image.Resampling.BILINEAR)
    arr = np.asarray(small, dtype=np.int16)
    diff = arr[:, 1:] > arr[:, :-1]
    bits = 0
    for val in diff.flatten():
        bits = (bits << 1) | int(bool(val))
    dhash = f"{bits:016x}"

    # 2. Sharpness proxy via Sobel/difference gradient variance on 192px grayscale
    sharp_img = img.convert("L")
    sharp_img.thumbnail((192, 192), Image.Resampling.BILINEAR)
    g = np.asarray(sharp_img, dtype=np.float32)
    if g.shape[0] >= 3 and g.shape[1] >= 3:
        dx = np.diff(g, axis=1)
        dy = np.diff(g, axis=0)
        sharpness = round(float(np.var(dx) + np.var(dy)), 2)
    else:
        sharpness = 0.0

    # 3. 5-color palette using Pillow MEDIANCUT quantize
    pal_img = img.convert("RGB")
    pal_img.thumbnail((80, 80), Image.Resampling.BILINEAR)
    quant = pal_img.quantize(colors=5, method=Image.Quantize.MEDIANCUT)
    raw_pal = quant.getpalette() or []
    counts = sorted(quant.getcolors() or [], key=lambda x: x[0], reverse=True)
    palette_hex: List[str] = []
    for _, idx in counts[:5]:
        base = idx * 3
        if base + 2 < len(raw_pal):
            r, g_c, b = raw_pal[base], raw_pal[base + 1], raw_pal[base + 2]
            palette_hex.append(f"#{r:02x}{g_c:02x}{b:02x}")

    return dhash, sharpness, palette_hex


def _parse_mp4_duration_sec(file_path: Path) -> Optional[float]:
    """Parse ISO-BMFF mvhd box duration purely in Python when ffprobe is unavailable."""
    try:
        with open(file_path, "rb") as fp:
            head = fp.read(min(file_path.stat().st_size, 2_000_000))
    except OSError:
        return None
    idx = head.find(b"mvhd")
    if idx < 0 or idx + 24 >= len(head):
        return None
    version = head[idx + 4]
    try:
        if version == 0 and idx + 24 < len(head):
            timescale, duration = struct.unpack(">II", head[idx + 16 : idx + 24])
            if timescale > 0:
                return round(duration / timescale, 2)
        elif version == 1 and idx + 36 < len(head):
            timescale, duration = struct.unpack(">IQ", head[idx + 24 : idx + 36])
            if timescale > 0:
                return round(duration / timescale, 2)
    except Exception:
        return None
    return None


def extract_video_meta_and_poster(file_path: Path) -> Tuple[int, int, Optional[float], Image.Image]:
    duration_sec: Optional[float] = None
    width, height = 1280, 720
    poster: Optional[Image.Image] = None

    ffprobe = shutil.which("ffprobe")
    ffmpeg = shutil.which("ffmpeg")
    if ffprobe:
        try:
            proc = subprocess.run(
                [
                    ffprobe,
                    "-v",
                    "error",
                    "-select_streams",
                    "v:0",
                    "-show_entries",
                    "stream=width,height:format=duration",
                    "-of",
                    "default=noprint_wrappers=1",
                    str(file_path),
                ],
                capture_output=True,
                text=True,
                timeout=8,
            )
            if proc.returncode == 0:
                for line in proc.stdout.splitlines():
                    if line.startswith("width="):
                        width = int(float(line.split("=", 1)[1]))
                    elif line.startswith("height="):
                        height = int(float(line.split("=", 1)[1]))
                    elif line.startswith("duration="):
                        val = line.split("=", 1)[1].strip()
                        if val and val != "N/A":
                            duration_sec = round(float(val), 2)
        except Exception:
            pass

    if ffmpeg:
        try:
            proc = subprocess.run(
                [
                    ffmpeg,
                    "-y",
                    "-ss",
                    "0.5",
                    "-i",
                    str(file_path),
                    "-frames:v",
                    "1",
                    "-f",
                    "image2pipe",
                    "-vcodec",
                    "mjpeg",
                    "pipe:1",
                ],
                capture_output=True,
                timeout=10,
            )
            if proc.returncode == 0 and proc.stdout:
                with Image.open(io.BytesIO(proc.stdout)) as im:
                    poster = im.convert("RGB")
                    width, height = poster.size
        except Exception:
            poster = None

    if duration_sec is None:
        duration_sec = _parse_mp4_duration_sec(file_path)

    if poster is None:
        dur_str = f"Duration: {duration_sec:.1f}s" if duration_sec else "Video Clip"
        poster = _render_placeholder_image(file_path.name, badge="VIDEO REEL", subtitle=dur_str)

    return width, height, duration_sec, poster


def has_ffmpeg_video_support() -> bool:
    """Return True when ffmpeg is available on PATH to extract real video frames."""
    return bool(shutil.which("ffmpeg"))


def extract_video_sample_frames(
    file_path: Path,
    *,
    duration_sec: Optional[float] = None,
    count: int = 3,
    max_dim: int = 768,
) -> List[bytes]:
    """Sample evenly spaced JPEG frames across a video clip via ffmpeg for multimodal tagging."""
    if not file_path.exists():
        return []
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return []

    dur = duration_sec if (duration_sec and duration_sec > 0) else _parse_mp4_duration_sec(file_path)
    if not dur or dur <= 0:
        dur = 6.0

    n = max(1, min(4, int(count)))
    if dur < 1.5:
        timestamps = [0.2] if n == 1 else sorted({round(max(0.05, dur * 0.2), 2), round(max(0.1, dur * 0.65), 2)})
    else:
        fractions = [0.5] if n == 1 else [0.15 + (0.70 * i / (n - 1)) for i in range(n)]
        timestamps = []
        for frac in fractions:
            ts = round(max(0.1, min(dur - 0.15, dur * frac)), 2)
            if not timestamps or abs(ts - timestamps[-1]) >= 0.25:
                timestamps.append(ts)

    frames: List[bytes] = []
    for ts in timestamps:
        try:
            proc = subprocess.run(
                [
                    ffmpeg,
                    "-y",
                    "-ss",
                    f"{ts:.2f}",
                    "-i",
                    str(file_path),
                    "-frames:v",
                    "1",
                    "-f",
                    "image2pipe",
                    "-vcodec",
                    "mjpeg",
                    "pipe:1",
                ],
                capture_output=True,
                timeout=10,
            )
            if proc.returncode == 0 and proc.stdout:
                with Image.open(io.BytesIO(proc.stdout)) as im:
                    rgb = im.convert("RGB")
                    rgb.thumbnail((max_dim, max_dim), Image.Resampling.LANCZOS)
                    buf = io.BytesIO()
                    rgb.save(buf, format="JPEG", quality=82)
                    frames.append(buf.getvalue())
        except Exception:
            continue
    return frames


_FILM_PRESETS: Dict[str, Dict[str, float]] = {
    "kodak_gold": {"exposure": 0.12, "contrast": 10, "warmth": 22, "vibrance": 14, "vignette": 16},
    "ilford_hp5": {"contrast": 26, "saturation": -100, "sharpness": 18, "vignette": 28},
    "fuji_velvia": {"contrast": 18, "vibrance": 28, "saturation": 16, "shadows": -10, "vignette": 12},
    "cinematic_teal": {"contrast": 14, "warmth": -10, "tint": -8, "highlights": -15, "vignette": 26},
    "matte_fade": {"exposure": 0.08, "contrast": -14, "shadows": 24, "saturation": -12},
}


def apply_edit_recipe_pil(img: Image.Image, recipe: Optional[Dict[str, Any]]) -> Image.Image:
    if not recipe:
        return img.convert("RGB")

    out = img.convert("RGB")
    merged = dict(recipe)
    preset_name = str(merged.get("preset") or "original").strip().lower()
    if preset_name in _FILM_PRESETS:
        pvals = _FILM_PRESETS[preset_name]
        for k, v in pvals.items():
            if not merged.get(k):
                merged[k] = v

    # 1. Rotate / flip / straighten
    rot = int(merged.get("rotate_deg") or 0) % 360
    if rot:
        out = out.rotate(-rot, expand=True, resample=Image.Resampling.BICUBIC)
    if merged.get("flip_h"):
        out = ImageOps.mirror(out)
    straighten = float(merged.get("straighten_deg") or 0.0)
    if abs(straighten) > 0.05:
        out = out.rotate(-straighten, expand=False, resample=Image.Resampling.BICUBIC)

    # 2. Normalized crop
    crop = merged.get("crop")
    if isinstance(crop, dict):
        x = max(0.0, min(0.98, float(crop.get("x") or 0.0)))
        y = max(0.0, min(0.98, float(crop.get("y") or 0.0)))
        w = max(0.02, min(1.0 - x, float(crop.get("w") or 1.0)))
        h = max(0.02, min(1.0 - y, float(crop.get("h") or 1.0)))
        if not (x <= 0.001 and y <= 0.001 and w >= 0.999 and h >= 0.999):
            iw, ih = out.size
            box = (
                int(round(x * iw)),
                int(round(y * ih)),
                max(int(round(x * iw)) + 2, int(round((x + w) * iw))),
                max(int(round(y * ih)) + 2, int(round((y + h) * ih))),
            )
            out = out.crop(box)

    # 3. Tone, exposure, highlights/shadows, warmth/tint in float32 NumPy
    arr = np.asarray(out, dtype=np.float32) / 255.0

    exposure = float(merged.get("exposure") or 0.0)
    if abs(exposure) > 1e-3:
        arr = arr * (2.0 ** max(-2.0, min(2.0, exposure)))

    highlights = float(merged.get("highlights") or 0.0) / 100.0
    shadows = float(merged.get("shadows") or 0.0) / 100.0
    if abs(highlights) > 1e-3 or abs(shadows) > 1e-3:
        lum = 0.2126 * arr[:, :, 0] + 0.7152 * arr[:, :, 1] + 0.0722 * arr[:, :, 2]
        if abs(highlights) > 1e-3:
            hi_mask = np.clip((lum - 0.5) * 2.0, 0.0, 1.0)[:, :, None]
            arr = arr + hi_mask * (highlights * 0.35)
        if abs(shadows) > 1e-3:
            sh_mask = np.clip((0.5 - lum) * 2.0, 0.0, 1.0)[:, :, None]
            arr = arr + sh_mask * (shadows * 0.38)

    warmth = float(merged.get("warmth") or 0.0) / 100.0
    tint = float(merged.get("tint") or 0.0) / 100.0
    if abs(warmth) > 1e-3 or abs(tint) > 1e-3:
        arr[:, :, 0] *= 1.0 + warmth * 0.22 + tint * 0.08
        arr[:, :, 1] *= 1.0 - tint * 0.14
        arr[:, :, 2] *= 1.0 - warmth * 0.22 + tint * 0.08

    vignette = float(merged.get("vignette") or 0.0) / 100.0
    if vignette > 1e-3:
        h_px, w_px = arr.shape[:2]
        yy = np.linspace(-1.0, 1.0, h_px, dtype=np.float32)[:, None]
        xx = np.linspace(-1.0, 1.0, w_px, dtype=np.float32)[None, :]
        dist2 = np.clip((xx * xx + yy * yy) * 0.5, 0.0, 1.5)
        mask = np.clip(1.0 - dist2 * vignette * 0.75, 0.15, 1.0)[:, :, None]
        arr = arr * mask

    arr = np.clip(arr * 255.0, 0.0, 255.0).astype(np.uint8)
    out = Image.fromarray(arr, mode="RGB")

    # 4. Contrast, saturation/vibrance & sharpness
    contrast = float(merged.get("contrast") or 0.0)
    if abs(contrast) > 0.5:
        factor = max(0.2, 1.0 + (contrast / 100.0) * 0.85)
        out = ImageEnhance.Contrast(out).enhance(factor)

    sat = float(merged.get("saturation") or 0.0)
    vib = float(merged.get("vibrance") or 0.0) * 0.6
    combined_color = sat + vib
    if abs(combined_color) > 0.5:
        factor = max(0.0, 1.0 + (combined_color / 100.0))
        out = ImageEnhance.Color(out).enhance(factor)

    sharp = float(merged.get("sharpness") or 0.0)
    if sharp > 0.5:
        out = out.filter(ImageFilter.UnsharpMask(radius=1.5, percent=int(sharp * 1.4), threshold=2))

    return out


def render_thumbnails_to_bytes(
    source_path: Path,
    media_type: str,
    recipe: Optional[Dict[str, Any]] = None,
) -> Tuple[int, int, Optional[float], str, float, List[str], bytes, bytes]:
    """Thread-safe media decode & WebP encode into in-memory buffers (no DB writes)."""
    duration_sec: Optional[float] = None
    if media_type == "video":
        w, h, duration_sec, base_img = extract_video_meta_and_poster(source_path)
    else:
        base_img = _open_display_image(source_path, media_type)
        w, h = base_img.size

    dhash, sharpness, palette = compute_dhash_sharpness_palette(base_img)
    rendered = apply_edit_recipe_pil(base_img, recipe) if recipe and media_type != "video" else base_img

    lg_img = rendered.copy()
    lg_img.thumbnail((1600, 1600), Image.Resampling.LANCZOS)
    lg_buf = io.BytesIO()
    lg_img.save(lg_buf, format="WEBP", quality=88)

    sm_img = lg_img.copy()
    sm_img.thumbnail((320, 320), Image.Resampling.LANCZOS)
    sm_buf = io.BytesIO()
    sm_img.save(sm_buf, format="WEBP", quality=82)

    return w, h, duration_sec, dhash, sharpness, palette, sm_buf.getvalue(), lg_buf.getvalue()


def generate_thumbnails(
    source_path: Path,
    media_type: str,
    thumbs_dir: Path,
    photo_id: int,
    recipe: Optional[Dict[str, Any]] = None,
) -> Tuple[int, int, Optional[float], str, float, List[str]]:
    """Build sm (320px) & lg (1600px) WebP thumbnails and return metadata metrics."""
    w, h, duration_sec, dhash, sharpness, palette, sm_bytes, lg_bytes = render_thumbnails_to_bytes(
        source_path,
        media_type,
        recipe=recipe,
    )
    sm_dir = thumbs_dir / "sm"
    lg_dir = thumbs_dir / "lg"
    sm_dir.mkdir(parents=True, exist_ok=True)
    lg_dir.mkdir(parents=True, exist_ok=True)
    (lg_dir / f"{photo_id}.webp").write_bytes(lg_bytes)
    (sm_dir / f"{photo_id}.webp").write_bytes(sm_bytes)
    return w, h, duration_sec, dhash, sharpness, palette
