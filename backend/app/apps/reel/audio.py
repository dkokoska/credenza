from __future__ import annotations

import asyncio
import logging
import re
import threading
import time
from typing import Any, Dict, Optional

import httpx
from fastapi import HTTPException
from fastapi.responses import Response, StreamingResponse

logger = logging.getLogger(__name__)

_VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
_RANGE_RE = re.compile(r"^bytes=(\d+)-(\d*)$", re.IGNORECASE)
_CACHE_TTL_SEC = 1800  # 30 minutes
_CACHE_MAX_ENTRIES = 64
_MAX_RANGE_CHUNK_BYTES = 2 * 1024 * 1024  # 2 MiB — avoids GoogleVideo open-ended throttling/502


def _normalize_range_header(
    range_header: Optional[str],
    total_length: Optional[int],
    max_chunk: int = _MAX_RANGE_CHUNK_BYTES,
) -> Optional[str]:
    """Clamp open-ended or oversized Range requests to bounded chunks for fast mobile playback."""
    if not range_header:
        return None
    m = _RANGE_RE.match(range_header.strip())
    if not m:
        return range_header.strip()
    start = int(m.group(1))
    raw_end = m.group(2)
    if total_length is not None and total_length > 0:
        if start >= total_length:
            return range_header.strip()
        max_end = min(start + max_chunk - 1, total_length - 1)
        if raw_end:
            end = min(int(raw_end), max_end, total_length - 1)
        else:
            end = max_end
    else:
        max_end = start + max_chunk - 1
        end = min(int(raw_end), max_end) if raw_end else max_end
    if end < start:
        end = start
    return f"bytes={start}-{end}"

_CACHE_LOCK = threading.Lock()
_AUDIO_CACHE: Dict[str, Dict[str, Any]] = {}

_PREFERRED_FORMAT = "bestaudio[ext=m4a]/bestaudio[acodec^=mp4a]/bestaudio/best"


def validate_video_id(video_id: str) -> str:
    vid = (video_id or "").strip()
    if not _VIDEO_ID_RE.fullmatch(vid):
        raise ValueError(f"Invalid YouTube video ID: {video_id!r}")
    return vid


def _infer_content_type(fmt: Dict[str, Any]) -> str:
    ext = str(fmt.get("ext") or "").strip().lower()
    acodec = str(fmt.get("acodec") or "").strip().lower()
    if ext in ("m4a", "mp4") or acodec.startswith("mp4a") or acodec.startswith("aac"):
        return "audio/mp4"
    if ext == "mp3":
        return "audio/mpeg"
    if ext in ("ogg", "opus") and ext != "webm":
        return "audio/ogg"
    if ext == "webm" or "opus" in acodec or "vorbis" in acodec:
        return "audio/webm"
    return "audio/mp4"


def _prune_cache_locked(now: float) -> None:
    expired = [k for k, v in _AUDIO_CACHE.items() if float(v.get("expires_at") or 0) <= now]
    for k in expired:
        _AUDIO_CACHE.pop(k, None)
    if len(_AUDIO_CACHE) > _CACHE_MAX_ENTRIES:
        ordered = sorted(_AUDIO_CACHE.items(), key=lambda item: float(item[1].get("expires_at") or 0))
        for k, _ in ordered[: len(_AUDIO_CACHE) - _CACHE_MAX_ENTRIES]:
            _AUDIO_CACHE.pop(k, None)


def clear_audio_cache(video_id: Optional[str] = None) -> None:
    with _CACHE_LOCK:
        if video_id is None:
            _AUDIO_CACHE.clear()
        else:
            _AUDIO_CACHE.pop(video_id, None)


def _extract_with_ytdlp(video_id: str) -> Dict[str, Any]:
    import yt_dlp

    yt_url = f"https://www.youtube.com/watch?v={video_id}"
    last_exc: Optional[Exception] = None
    # Prefer default extractor; fall back across mobile clients if needed.
    client_attempts: list[Optional[list[str]]] = [
        None,
        ["ios", "android"],
        ["tv", "web"],
    ]
    info: Optional[Dict[str, Any]] = None
    for clients in client_attempts:
        ydl_opts: Dict[str, Any] = {
            "quiet": True,
            "no_warnings": True,
            "noplaylist": True,
            "skip_download": True,
            "format": _PREFERRED_FORMAT,
            "socket_timeout": 15,
            "retries": 1,
        }
        if clients:
            ydl_opts["extractor_args"] = {"youtube": {"player_client": clients}}
        try:
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                extracted = ydl.extract_info(yt_url, download=False)
                if isinstance(extracted, dict) and extracted.get("url"):
                    info = extracted
                    break
                if isinstance(extracted, dict) and extracted.get("requested_formats"):
                    for rf in extracted["requested_formats"]:
                        if rf.get("vcodec") in (None, "none") and rf.get("url"):
                            merged = dict(extracted)
                            merged.update(rf)
                            info = merged
                            break
                    if info:
                        break
        except Exception as exc:
            last_exc = exc
            logger.debug("yt-dlp audio extract attempt (%s) failed for %s: %s", clients, video_id, exc)
            continue

    if not info or not info.get("url"):
        raise RuntimeError(f"Could not extract audio stream for {video_id}: {last_exc or 'no audio URL returned'}")

    content_length = info.get("filesize") or info.get("filesize_approx")
    try:
        content_length_int = int(content_length) if content_length else None
    except (TypeError, ValueError):
        content_length_int = None

    raw_headers = info.get("http_headers") or {}
    clean_headers = {
        str(k): str(v)
        for k, v in raw_headers.items()
        if str(k).lower() in ("user-agent", "accept", "accept-language", "referer", "origin")
    }

    duration_raw = info.get("duration")
    try:
        duration_sec = int(round(float(duration_raw))) if duration_raw is not None else None
    except (TypeError, ValueError):
        duration_sec = None

    return {
        "video_id": video_id,
        "url": str(info["url"]),
        "content_type": _infer_content_type(info),
        "content_length": content_length_int,
        "duration_sec": duration_sec,
        "title": str(info.get("title") or video_id),
        "channel_title": str(info.get("channel") or info.get("uploader") or "YouTube"),
        "thumbnail_url": str(info.get("thumbnail") or f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg"),
        "http_headers": clean_headers,
        "expires_at": time.monotonic() + _CACHE_TTL_SEC,
    }


def resolve_audio_stream(video_id: str, force: bool = False) -> Dict[str, Any]:
    vid = validate_video_id(video_id)
    now = time.monotonic()
    if not force:
        with _CACHE_LOCK:
            cached = _AUDIO_CACHE.get(vid)
            if cached and float(cached.get("expires_at") or 0) > now:
                return dict(cached)

    meta = _extract_with_ytdlp(vid)
    with _CACHE_LOCK:
        _AUDIO_CACHE[vid] = dict(meta)
        _prune_cache_locked(time.monotonic())
    return dict(meta)


async def build_audio_stream_response(
    video_id: str,
    range_header: Optional[str] = None,
    head_only: bool = False,
) -> Response:
    try:
        vid = validate_video_id(video_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    meta: Optional[Dict[str, Any]] = None
    upstream_resp: Optional[httpx.Response] = None
    client: Optional[httpx.AsyncClient] = None

    for attempt in range(2):
        force = attempt == 1
        try:
            meta = await asyncio.to_thread(resolve_audio_stream, vid, force)
        except Exception as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc

        req_headers = dict(meta.get("http_headers") or {})
        req_headers.setdefault(
            "User-Agent",
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
        )
        effective_range = (
            _normalize_range_header(range_header, meta.get("content_length"))
            if range_header
            else None
        )
        if effective_range:
            req_headers["Range"] = effective_range

        timeout = httpx.Timeout(connect=10.0, read=60.0, write=15.0, pool=10.0)
        client = httpx.AsyncClient(follow_redirects=True, timeout=timeout)
        try:
            if head_only:
                resp = await client.head(meta["url"], headers=req_headers)
                if resp.status_code in (403, 410, 503) and attempt == 0:
                    await client.aclose()
                    client = None
                    continue
                if resp.status_code >= 400:
                    # Some CDN endpoints reject HEAD; probe 1 byte via Range GET
                    probe_headers = dict(req_headers)
                    probe_headers["Range"] = effective_range or "bytes=0-0"
                    resp = await client.get(meta["url"], headers=probe_headers)
                out_headers = _build_proxy_headers(
                    resp,
                    meta,
                    force_head_range=True,
                    head_has_range=bool(effective_range),
                )
                status_code = 206 if (effective_range and resp.status_code == 206) else 200
                await client.aclose()
                client = None
                return Response(status_code=status_code, headers=out_headers)

            req = client.build_request("GET", meta["url"], headers=req_headers)
            resp = await client.send(req, stream=True)
            if resp.status_code in (403, 410, 503) and attempt == 0:
                await resp.aclose()
                await client.aclose()
                client = None
                continue
            if resp.status_code >= 400:
                status = resp.status_code
                await resp.aclose()
                await client.aclose()
                client = None
                raise HTTPException(status_code=502, detail=f"Upstream audio returned HTTP {status}")
            upstream_resp = resp
            break
        except HTTPException:
            if client is not None:
                await client.aclose()
                client = None
            raise
        except Exception as exc:
            if client is not None:
                await client.aclose()
                client = None
            if attempt == 0:
                continue
            raise HTTPException(status_code=502, detail=f"Upstream audio stream failed: {exc}") from exc

    if upstream_resp is None or client is None or meta is None:
        raise HTTPException(status_code=502, detail="Could not establish audio stream.")

    out_headers = _build_proxy_headers(upstream_resp, meta)
    status_code = upstream_resp.status_code if upstream_resp.status_code in (200, 206) else 200

    async def _stream_body():
        try:
            async for chunk in upstream_resp.aiter_bytes(chunk_size=65536):
                if chunk:
                    yield chunk
        except (asyncio.CancelledError, httpx.HTTPError):
            pass
        finally:
            try:
                await upstream_resp.aclose()
            except Exception:
                pass
            try:
                await client.aclose()
            except Exception:
                pass

    return StreamingResponse(
        _stream_body(),
        status_code=status_code,
        headers=out_headers,
        media_type=out_headers.get("Content-Type", meta.get("content_type") or "audio/mp4"),
    )


def _build_proxy_headers(
    resp: httpx.Response,
    meta: Dict[str, Any],
    *,
    force_head_range: bool = False,
    head_has_range: bool = False,
) -> Dict[str, str]:
    ct = (resp.headers.get("content-type") or "").split(";")[0].strip().lower()
    if not ct.startswith("audio/"):
        ct = str(meta.get("content_type") or "audio/mp4")

    headers: Dict[str, str] = {
        "Content-Type": ct,
        "Accept-Ranges": "bytes",
        "Cache-Control": "private, max-age=1200",
    }

    content_range = resp.headers.get("content-range")
    if content_range:
        if force_head_range and "/" in content_range:
            rng_part, total = content_range.split("/", 1)
            total = total.strip()
            if resp.status_code == 206 and content_range.startswith("bytes "):
                headers["Content-Range"] = content_range
                if head_has_range:
                    m_span = re.match(r"bytes\s+(\d+)-(\d+)", rng_part.strip(), re.IGNORECASE)
                    if m_span:
                        s_val, e_val = int(m_span.group(1)), int(m_span.group(2))
                        if e_val >= s_val:
                            headers["Content-Length"] = str(e_val - s_val + 1)
                elif total.isdigit():
                    headers["Content-Length"] = total
            elif total.isdigit():
                headers["Content-Length"] = total
        else:
            headers["Content-Range"] = content_range

    if "Content-Length" not in headers:
        cl = resp.headers.get("content-length")
        if cl and cl.isdigit():
            headers["Content-Length"] = cl
        elif meta.get("content_length"):
            headers["Content-Length"] = str(int(meta["content_length"]))

    return headers
