"""Pure, DB-free RSS/Atom & YouTube feed parsing helpers shared across suite apps."""

from __future__ import annotations

from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import html
import re
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import parse_qs, urlparse

from defusedxml import ElementTree as ET
import requests
from youtube_transcript_api import YouTubeTranscriptApi

from .url_safety import validate_outbound_url

_HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
_HTML_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")
_VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
_CHANNEL_ID_RE = re.compile(r"^UC[A-Za-z0-9_-]{20,}$")
_HTML_CHANNEL_ID_RE = re.compile(r'"(?:externalId|channelId|browseId)"\s*:\s*"(UC[A-Za-z0-9_-]{20,})"')
_OG_TITLE_RE = re.compile(r'<meta\s+property="og:title"\s+content="([^"]+)"', re.IGNORECASE)


def _strip_html(raw: Optional[str]) -> Optional[str]:
    if not raw:
        return None
    cleaned = html.unescape(_HTML_TAG_RE.sub(" ", raw))
    cleaned = _WS_RE.sub(" ", cleaned).strip()
    return cleaned or None


def _parse_pubdate(raw: Optional[str]) -> Optional[str]:
    if not raw:
        return None
    s = raw.strip()
    if not s:
        return None
    try:
        dt = parsedate_to_datetime(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        else:
            dt = dt.astimezone(timezone.utc)
        return dt.isoformat()
    except Exception:
        pass
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        else:
            dt = dt.astimezone(timezone.utc)
        return dt.isoformat()
    except Exception:
        return None


def _local_tag(tag: str) -> str:
    if "}" in tag:
        return tag.split("}", 1)[1]
    return tag


def parse_feed_xml(xml_text: str, publisher: str, category: str) -> List[Dict[str, Any]]:
    if not xml_text or not xml_text.strip():
        return []
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return []

    articles: List[Dict[str, Any]] = []
    for elem in root.iter():
        tag_name = _local_tag(elem.tag)
        if tag_name not in ("item", "entry"):
            continue

        title_raw: Optional[str] = None
        link_url: str = ""
        fallback_href: str = ""
        summary_raw: Optional[str] = None
        pubdate_raw: Optional[str] = None

        for child in elem:
            t = _local_tag(child.tag)
            text = (child.text or "").strip()

            if t == "title" and not title_raw and text:
                title_raw = text
            elif t == "link":
                href = (child.attrib.get("href") or "").strip()
                rel = (child.attrib.get("rel") or "").strip().lower()
                if href:
                    if not fallback_href:
                        fallback_href = href
                    if rel in ("", "alternate") and not link_url:
                        link_url = href
                elif text and not link_url:
                    link_url = text
            elif t in ("description", "summary", "content") and not summary_raw and text:
                summary_raw = text
            elif t in ("pubDate", "published", "updated") and not pubdate_raw and text:
                pubdate_raw = text

        title = _strip_html(title_raw)
        link = link_url or fallback_href
        if not title or not link:
            continue

        articles.append(
            {
                "title": title,
                "link": link,
                "summary": _strip_html(summary_raw),
                "published_at": _parse_pubdate(pubdate_raw),
                "category": category,
                "publisher": publisher,
                "tickers": [],
            }
        )
    return articles


def extract_video_id(url_or_id: str) -> Optional[str]:
    raw = (url_or_id or "").strip()
    if not raw:
        return None
    if _VIDEO_ID_RE.match(raw):
        return raw

    if not raw.startswith(("http://", "https://")):
        raw = "https://" + raw
    parsed = urlparse(raw)
    host = (parsed.netloc or "").lower()
    path = parsed.path or ""

    if "youtu.be" in host:
        seg = path.strip("/").split("/")[0]
        if _VIDEO_ID_RE.match(seg):
            return seg

    if "youtube.com" in host or "youtube-nocookie.com" in host:
        qs = parse_qs(parsed.query)
        v = (qs.get("v") or [None])[0]
        if v and _VIDEO_ID_RE.match(v):
            return v
        parts = [p for p in path.strip("/").split("/") if p]
        if len(parts) >= 2 and parts[0] in ("shorts", "live", "embed", "v"):
            if _VIDEO_ID_RE.match(parts[1]):
                return parts[1]
    return None


def resolve_youtube_channel(raw_input: str) -> Tuple[str, str, Optional[str]]:
    raw = (raw_input or "").strip()
    if not raw:
        raise ValueError("Channel handle, URL, or channel ID is required")

    if _CHANNEL_ID_RE.match(raw):
        cid = raw
        handle = None
    elif "/channel/" in raw:
        m = re.search(r"/channel/(UC[A-Za-z0-9_-]{20,})", raw)
        if not m:
            raise ValueError("Could not extract channel ID from URL")
        cid = m.group(1)
        handle = None
    else:
        if raw.startswith(("http://", "https://")):
            url = validate_outbound_url(
                raw, allowed_hosts={"youtube.com", "youtu.be"}, allow_subdomains=True
            )
            m = re.search(r"/@([A-Za-z0-9._-]+)", raw)
            handle = f"@{m.group(1)}" if m else None
        else:
            clean_handle = raw if raw.startswith("@") else f"@{raw}"
            handle = clean_handle
            url = f"https://www.youtube.com/{clean_handle}"

        try:
            resp = requests.get(url, headers=_HEADERS, timeout=12)
            resp.encoding = "utf-8"
        except requests.RequestException as exc:
            raise ValueError(f"Could not reach YouTube to resolve '{raw_input}': {exc}") from exc
        if resp.status_code != 200 or not resp.text:
            raise ValueError(f"Could not resolve YouTube channel from '{raw_input}'")
        m_cid = _HTML_CHANNEL_ID_RE.search(resp.text)
        if not m_cid:
            raise ValueError(f"Channel ID not found for '{raw_input}'")
        cid = m_cid.group(1)
        m_title = _OG_TITLE_RE.search(resp.text)
        name = html.unescape(m_title.group(1)).strip() if m_title else (handle or cid)
        return cid, name, handle

    # Fetch Atom feed to get the friendly channel name
    name = cid
    try:
        feed_resp = requests.get(
            f"https://www.youtube.com/feeds/videos.xml?channel_id={cid}",
            headers=_HEADERS,
            timeout=10,
        )
        feed_resp.encoding = "utf-8"
        if feed_resp.status_code == 200 and feed_resp.text:
            root = ET.fromstring(feed_resp.text)
            for child in root:
                if _local_tag(child.tag) == "title" and child.text:
                    name = child.text.strip()
                    break
    except Exception:
        pass
    return cid, name, handle


def parse_youtube_atom(
    xml_text: str,
    channel_id: str,
    channel_name: str,
    category: str,
) -> List[Dict[str, Any]]:
    if not xml_text or not xml_text.strip():
        return []
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return []

    videos: List[Dict[str, Any]] = []
    for elem in root:
        if _local_tag(elem.tag) != "entry":
            continue

        video_id: Optional[str] = None
        title: Optional[str] = None
        link_url: Optional[str] = None
        published_raw: Optional[str] = None
        description: Optional[str] = None
        thumbnail_url: Optional[str] = None

        for child in elem:
            t = _local_tag(child.tag)
            text = (child.text or "").strip()
            if t == "videoId" and text:
                video_id = text
            elif t == "title" and text and not title:
                title = html.unescape(_WS_RE.sub(" ", text)).strip()
            elif t == "link":
                href = (child.attrib.get("href") or "").strip()
                if href and not link_url:
                    link_url = href
            elif t in ("published", "updated") and text and not published_raw:
                published_raw = text
            elif t == "group":
                for sub in child:
                    st = _local_tag(sub.tag)
                    sub_text = (sub.text or "").strip()
                    if st == "description" and sub_text and not description:
                        desc_clean = _WS_RE.sub(" ", html.unescape(sub_text)).strip()
                        description = desc_clean[:500]
                    elif st == "thumbnail":
                        turl = (sub.attrib.get("url") or "").strip()
                        if turl and not thumbnail_url:
                            thumbnail_url = turl

        if not video_id and link_url:
            video_id = extract_video_id(link_url)
        if not video_id or not title:
            continue

        videos.append(
            {
                "video_id": video_id,
                "title": title,
                "channel_id": channel_id,
                "channel_name": channel_name,
                "category": category,
                "published_at": _parse_pubdate(published_raw),
                "thumbnail_url": thumbnail_url or f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg",
                "video_url": link_url or f"https://www.youtube.com/watch?v={video_id}",
                "description": description,
                "tickers": [],
            }
        )
    return videos


def _fetch_transcript_text(video_id: str) -> str:
    # Supports both youtube-transcript-api >= 1.0 (instance.fetch) and legacy get_transcript
    if hasattr(YouTubeTranscriptApi, "fetch"):
        api = YouTubeTranscriptApi()
        fetched = api.fetch(video_id, languages=["en", "en-US", "en-GB"])
        segments = [
            (getattr(snippet, "text", None) or (snippet.get("text") if isinstance(snippet, dict) else "") or "")
            for snippet in fetched
        ]
    else:
        raw_list = YouTubeTranscriptApi.get_transcript(video_id, languages=["en", "en-US", "en-GB"])
        segments = [str(item.get("text") or "") for item in raw_list]

    joined = _WS_RE.sub(" ", " ".join(segments)).strip()
    if not joined:
        raise ValueError("Transcript was empty for this video.")
    return joined


def _fetch_video_oembed(video_id: str) -> Dict[str, Any]:
    url = f"https://www.youtube.com/oembed?url=https://www.youtube.com/watch?v={video_id}&format=json"
    try:
        resp = requests.get(url, headers=_HEADERS, timeout=8)
        resp.encoding = "utf-8"
        if resp.status_code == 200:
            data = resp.json()
            return {
                "title": data.get("title") or f"YouTube Video {video_id}",
                "channel_name": data.get("author_name") or "YouTube",
                "thumbnail_url": data.get("thumbnail_url") or f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg",
            }
    except Exception:
        pass
    return {
        "title": f"YouTube Video {video_id}",
        "channel_name": "YouTube",
        "thumbnail_url": f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg",
    }
