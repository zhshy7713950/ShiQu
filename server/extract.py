"""URL canonicalization, RSS/Atom parsing, and safe article block extraction."""

from __future__ import annotations

import html
import json
import re
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit
from xml.etree.ElementTree import ParseError, tostring

from defusedxml.common import DefusedXmlException
from defusedxml.ElementTree import fromstring

LIMIT = 2_000_000

TRACKING_PARAMS = {
    "fbclid",
    "gclid",
    "dclid",
    "yclid",
    "msclkid",
    "mc_cid",
    "mc_eid",
    "igshid",
    "spm",
    "ref",
    "ref_src",
    "ref_url",
    "_hsenc",
    "_hsmi",
    "mkt_tok",
}

SKIP_TAGS = {
    "script",
    "style",
    "noscript",
    "iframe",
    "object",
    "embed",
    "svg",
    "nav",
    "header",
    "footer",
    "aside",
    "form",
    "button",
    "input",
    "select",
    "textarea",
    "template",
}

NOISE_PATTERN = re.compile(
    r"(?:^|[\s_-])(ad|ads|advert|advertisement|banner|sponsor|promo|nav|navbar|menu|"
    r"sidebar|footer|header|share|social|comment|comments|related|recommend|subscribe|"
    r"newsletter|cookie|modal|popup|breadcrumb)(?:$|[\s_-])",
    re.IGNORECASE,
)

VOID_TAGS = {
    "area",
    "base",
    "br",
    "col",
    "embed",
    "hr",
    "img",
    "input",
    "link",
    "meta",
    "param",
    "source",
    "track",
    "wbr",
}

ATOM_NS = "{http://www.w3.org/2005/Atom}"
CONTENT_NS = "{http://purl.org/rss/1.0/modules/content/}"
MEDIA_NS = "{http://search.yahoo.com/mrss/}"
DC_NS = "{http://purl.org/dc/elements/1.1/}"
SLASH_NS = "{http://purl.org/rss/1.0/modules/slash/}"
THR_NS = "{http://purl.org/syndication/thread/1.0}"
RDF_NS = "{http://www.w3.org/1999/02/22-rdf-syntax-ns#}"
RSS1_NS = "{http://purl.org/rss/1.0/}"


_EMOJI_URL_MARKERS = ("/images/core/emoji/", "/twemoji/")
_INLINE_EM_STYLE_RE = re.compile(r"(?:width|height)\s*:\s*1(?:\.0+)?em", re.IGNORECASE)
_EMOJI_CLASS_TOKENS = {"wp-smiley", "emoji", "twemoji"}


def is_emoji_image_url(url: str) -> bool:
    low = (url or "").lower()
    return any(marker in low for marker in _EMOJI_URL_MARKERS)


def _is_inline_emoji_or_icon(attr_map: dict[str, str | None], url: str) -> bool:
    if is_emoji_image_url(url):
        return True
    cls_tokens = set((attr_map.get("class") or "").lower().split())
    if cls_tokens & _EMOJI_CLASS_TOKENS:
        return True
    style = attr_map.get("style") or ""
    if _INLINE_EM_STYLE_RE.search(style):
        return True
    w = _parse_non_negative_int(attr_map.get("width"))
    h = _parse_non_negative_int(attr_map.get("height"))
    if w is not None and h is not None and 0 < max(w, h) <= 48:
        return True
    return False


def _parse_non_negative_int(value) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if value >= 0 else None
    if isinstance(value, str):
        text = value.strip()
        if text.isdigit():
            return int(text)
    return None


def canonicalize_url(raw: str) -> str:
    url = (raw or "").strip()
    if not url:
        return ""
    parts = urlsplit(url)
    if parts.scheme.lower() not in ("http", "https") or not parts.hostname:
        return ""
    host = parts.hostname.rstrip(".").lower()
    if host.startswith("www.") and host.count(".") >= 2:
        host = host[4:]
    port = parts.port
    netloc = host if (port is None or port in (80, 443)) else f"{host}:{port}"
    path = re.sub(r"/{2,}", "/", parts.path or "/")
    if path != "/" and path.endswith("/"):
        path = path.rstrip("/")
    kept = [
        (k, v)
        for k, v in parse_qsl(parts.query, keep_blank_values=True)
        if not k.lower().startswith("utm_") and k.lower() not in TRACKING_PARAMS
    ]
    kept.sort()
    query = urlencode(kept, doseq=True)
    return urlunsplit(("https", netloc, path, query, ""))


def _safe_http_url(raw: str, base_url: str = "") -> str | None:
    text = (raw or "").strip()
    if not text:
        return None
    resolved = urljoin(base_url, text) if base_url else text
    parts = urlsplit(resolved)
    if parts.scheme.lower() in ("http", "https") and parts.hostname:
        return resolved
    return None


def _parse_timestamp(value: str | None, fallback: int) -> int:
    if not value:
        return fallback
    text = value.strip()
    try:
        dt = parsedate_to_datetime(text)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return int(dt.timestamp())
    except (TypeError, ValueError, OverflowError):
        pass
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return int(dt.timestamp())
    except (TypeError, ValueError, OverflowError):
        return fallback


def _plain_text(fragment: str) -> str:
    if not fragment:
        return ""
    parser = _PlainTextParser()
    parser.feed(fragment)
    parser.close()
    return " ".join("".join(parser.parts).split())


class _PlainTextParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skip_depth = 0

    def handle_starttag(self, tag, attrs):
        tag_l = tag.lower()
        if tag_l in SKIP_TAGS:
            self._skip_depth += 1
        elif self._skip_depth == 0 and tag_l in ("p", "br", "div", "li", "h1", "h2", "h3", "h4"):
            self.parts.append(" ")

    def handle_endtag(self, tag):
        if tag.lower() in SKIP_TAGS and self._skip_depth > 0:
            self._skip_depth -= 1

    def handle_data(self, data):
        if self._skip_depth == 0:
            self.parts.append(data)


class _BlockParser(HTMLParser):
    def __init__(self, base_url: str, title: str):
        super().__init__(convert_charrefs=True)
        self.base_url = base_url
        self.title_norm = " ".join(title.lower().split())
        self.blocks: list[dict] = []
        self._stack: list[tuple[str, bool]] = []
        self._skip_depth = 0
        self._in_block_tag: str | None = None
        self._buf: list[str] = []
        self._main_depth = 0
        self._seen_main = False
        self._main_blocks: list[dict] = []
        self._in_pre = False
        self._pre_buf: list[str] = []
        self._pre_lang = ""
        self._current_links: list[dict[str, str]] = []
        self._link_url: str | None = None
        self._link_buf: list[str] = []

    def _target(self) -> list[dict]:
        return self._main_blocks if self._main_depth > 0 else self.blocks

    def _flush_link(self):
        if self._link_url is None:
            return
        label = " ".join("".join(self._link_buf).split())
        url = self._link_url
        self._link_url = None
        self._link_buf.clear()
        if url:
            self._current_links.append({"text": label or url, "url": url})

    def _dedup_links(self, raw_links: list[dict[str, str]]) -> list[dict[str, str]]:
        seen: set[tuple[str, str]] = set()
        out: list[dict[str, str]] = []
        for lnk in raw_links:
            key = (lnk["text"], lnk["url"])
            if key in seen:
                continue
            seen.add(key)
            out.append(lnk)
        return out

    def _flush_pre(self):
        if not self._in_pre:
            return
        raw_code = "".join(self._pre_buf)
        lang = self._pre_lang
        self._in_pre = False
        self._pre_buf.clear()
        self._pre_lang = ""
        code_text = raw_code.strip("\r\n")
        if not code_text.strip():
            return
        self._target().append({"type": "code", "text": code_text, "language": lang})

    def _flush(self):
        self._flush_link()
        if not self._in_block_tag:
            self._current_links.clear()
            return
        text = " ".join("".join(self._buf).split())
        tag = self._in_block_tag
        links = self._dedup_links(self._current_links)
        self._buf.clear()
        self._current_links.clear()
        self._in_block_tag = None
        if not text:
            return
        if tag in ("h1", "h2", "h3", "h4"):
            norm = " ".join(text.lower().split())
            if self.title_norm and norm == self.title_norm:
                return
            level = 2 if tag in ("h1", "h2") else 3
            blk = {"type": "heading", "level": level, "text": text}
        elif tag == "li":
            blk = {"type": "list_item", "text": text}
        else:
            blk = {"type": "paragraph", "text": text}
        if links:
            blk["links"] = links
        self._target().append(blk)

    def _is_noisy(self, attrs: list[tuple[str, str | None]]) -> bool:
        for key, value in attrs:
            if key in ("class", "id") and value and NOISE_PATTERN.search(value):
                return True
        return False

    def handle_starttag(self, tag, attrs):
        tag_l = tag.lower()
        attr_map = dict(attrs)

        if self._in_pre:
            if tag_l == "code" and not self._pre_lang:
                cls = attr_map.get("class") or ""
                m = re.search(r"(?:language|lang)-([a-zA-Z0-9_+#.-]+)", cls)
                if m:
                    self._pre_lang = m.group(1).lower()
            elif tag_l == "br":
                self._pre_buf.append("\n")
            return

        if tag_l == "img":
            if self._skip_depth > 0:
                return
            src = attr_map.get("src") or attr_map.get("data-src") or ""
            img_url = _safe_http_url(src, self.base_url)
            if img_url:
                alt = (attr_map.get("alt") or "").strip()
                if _is_inline_emoji_or_icon(attr_map, img_url):
                    if alt:
                        if not self._in_block_tag:
                            self._in_block_tag = "p"
                        self._buf.append(alt + " ")
                    return
                self._flush()
                self._target().append(
                    {
                        "type": "image",
                        "url": img_url,
                        "alt": alt,
                    }
                )
            return

        if tag_l == "a" and self._skip_depth == 0:
            href = _safe_http_url(attr_map.get("href") or "", self.base_url)
            if href:
                self._flush_link()
                if not self._in_block_tag:
                    self._in_block_tag = "p"
                self._link_url = href
            return

        if tag_l == "pre" and self._skip_depth == 0:
            self._flush()
            self._in_pre = True
            self._pre_buf.clear()
            self._pre_lang = ""
            self._stack.append((tag_l, False))
            return

        if tag_l in VOID_TAGS:
            if tag_l == "br" and self._skip_depth == 0 and self._in_block_tag:
                self._buf.append("\n")
            return

        noisy = tag_l in SKIP_TAGS or (
            tag_l in ("div", "section", "ul", "ol") and self._is_noisy(attrs)
        )
        if self._skip_depth > 0 or noisy:
            self._skip_depth += 1
            self._stack.append((tag_l, True))
            return

        self._stack.append((tag_l, False))
        if tag_l in ("article", "main"):
            self._flush()
            self._main_depth += 1
            self._seen_main = True
            return

        if tag_l in ("h1", "h2", "h3", "h4", "p", "li", "blockquote"):
            self._flush()
            self._in_block_tag = tag_l

    def handle_endtag(self, tag):
        tag_l = tag.lower()
        if self._in_pre:
            if tag_l == "pre":
                self._flush_pre()
                for idx in range(len(self._stack) - 1, -1, -1):
                    if self._stack[idx][0] == "pre":
                        del self._stack[idx:]
                        break
            return
        if tag_l == "a":
            self._flush_link()
            return
        if not self._stack:
            return
        for idx in range(len(self._stack) - 1, -1, -1):
            if self._stack[idx][0] == tag_l:
                popped = self._stack[idx:]
                del self._stack[idx:]
                for popped_tag, was_skip in reversed(popped):
                    if was_skip:
                        if self._skip_depth > 0:
                            self._skip_depth -= 1
                    else:
                        if popped_tag == self._in_block_tag:
                            self._flush()
                        if popped_tag in ("article", "main") and self._main_depth > 0:
                            self._flush()
                            self._main_depth -= 1
                break

    def handle_data(self, data):
        if self._skip_depth > 0:
            return
        if self._in_pre:
            self._pre_buf.append(data)
            return
        if self._link_url is not None:
            self._link_buf.append(data)
        if self._in_block_tag:
            self._buf.append(data)
        elif data.strip():
            # Wrap bare text inside fragments (e.g. RSS summary without <p>)
            self._in_block_tag = "p"
            self._buf.append(data)

    def result(self) -> list[dict]:
        self._flush_pre()
        self._flush()
        chosen = self._main_blocks if (self._seen_main and self._main_blocks) else self.blocks
        deduped: list[dict] = []
        seen_imgs: set[str] = set()
        for blk in chosen:
            if blk["type"] == "image":
                if blk["url"] in seen_imgs:
                    continue
                seen_imgs.add(blk["url"])
            deduped.append(blk)
        return deduped


def extract_blocks(html_text: str, base_url: str = "", title: str = "") -> list[dict]:
    if not html_text:
        return []
    parser = _BlockParser(base_url, title)
    parser.feed(html_text)
    parser.close()
    return parser.result()


def blocks_to_text(blocks: list[dict]) -> str:
    lines: list[str] = []
    for blk in blocks:
        kind = blk.get("type")
        if kind == "heading":
            lines.append(blk["text"])
        elif kind == "list_item":
            lines.append(f"• {blk['text']}")
        elif kind == "paragraph":
            lines.append(blk["text"])
        elif kind == "code":
            lines.append(blk["text"])
    return "\n\n".join(lines).strip()


def make_excerpt(blocks: list[dict], fallback: str = "", limit: int = 120) -> str:
    for blk in blocks:
        if blk.get("type") == "paragraph" and blk.get("text"):
            text = " ".join(blk["text"].split())
            return text[:limit] + ("…" if len(text) > limit else "")
    text = " ".join((fallback or "").split())
    return text[:limit] + ("…" if len(text) > limit else "")


def _is_full_html(fragment: str) -> bool:
    if not fragment:
        return False
    plain = _plain_text(fragment)
    return len(plain) >= 120 or "<h2" in fragment.lower() or "<li" in fragment.lower() or fragment.lower().count("<p") >= 2


def feed_size_limit(url: str) -> int:
    # Wechat2RSS includes the formatted HTML of twenty articles in each feed.
    if re.fullmatch(r"https://wechat2rss\.xlab\.app/feed/[0-9a-f]{40}\.xml", url):
        return 5_000_000
    return LIMIT


def parse_feed(
    data: bytes, collected: int, source_name: str, base_url: str = ""
) -> list[dict]:
    if len(data) > feed_size_limit(base_url):
        raise ValueError("订阅内容超出大小限制")
    stripped = data.lstrip(b"\xef\xbb\xbf \t\r\n")
    if stripped.startswith(b"{"):
        return _parse_hn_json(stripped, collected, source_name)
    if stripped.startswith(b"["):
        return _parse_community_json_list(stripped, collected, source_name)
    try:
        root = fromstring(stripped, forbid_dtd=True)
    except (ParseError, DefusedXmlException) as exc:
        raise ValueError("订阅 XML 格式无效") from exc

    tag = root.tag
    if tag == "rss" or root.find("channel") is not None:
        return _parse_rss(root, collected, source_name, base_url)
    if tag == f"{RDF_NS}RDF" or root.find(f"{RSS1_NS}item") is not None:
        return _parse_rss1(root, collected, source_name, base_url)
    if tag == f"{ATOM_NS}feed" or tag == "feed":
        return _parse_atom(root, collected, source_name, base_url)
    raise ValueError("不支持的订阅格式（需要 RSS、Atom 或获准 JSON）")


def _parse_community_json_list(data: bytes, collected: int, source_name: str) -> list[dict]:
    try:
        rows = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise ValueError("社区 JSON 格式无效") from exc
    if not isinstance(rows, list):
        raise ValueError("不支持的 JSON 列表格式")
    items: list[dict] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        title = html.unescape(str(row.get("title") or "").strip())
        if not title:
            continue
        if "short_id" in row and "comments_url" in row:
            guid = str(row.get("short_id") or "").strip()
            discussion_url = _safe_http_url(str(row.get("comments_url") or "").strip())
            ext_url = _safe_http_url(str(row.get("url") or "").strip())
            if not guid or not discussion_url:
                continue
            if ext_url and canonicalize_url(ext_url) != canonicalize_url(discussion_url):
                link, post_kind = ext_url, "article"
            else:
                link, post_kind = discussion_url, "discussion"
            sub = row.get("submitter_user")
            if isinstance(sub, dict):
                author = str(sub.get("username") or source_name).strip() or source_name
            else:
                author = str(sub or source_name).strip() or source_name
            body_html = str(row.get("description") or "")
            items.append(
                {
                    "title": title,
                    "link": link,
                    "canonical_url": canonicalize_url(link),
                    "guid": guid,
                    "published": _parse_timestamp(row.get("created_at"), collected),
                    "author": author,
                    "summary_html": body_html,
                    "full_html": body_html if _is_full_html(body_html) else "",
                    "is_full": _is_full_html(body_html),
                    "cover": None,
                    "discussion_url": discussion_url,
                    "post_kind": post_kind,
                    "reply_count": _parse_non_negative_int(row.get("comment_count")),
                    "score": _parse_non_negative_int(row.get("score")),
                }
            )
        elif "id" in row and "url" in row and "replies" in row:
            guid = str(row.get("id") or "").strip()
            topic_url = _safe_http_url(str(row.get("url") or "").strip())
            if not guid or not topic_url:
                continue
            member = row.get("member")
            author = (
                str(member.get("username") or source_name).strip()
                if isinstance(member, dict)
                else source_name
            ) or source_name
            body_html = str(row.get("content_rendered") or row.get("content") or "")
            created = row.get("created")
            published = (
                int(created)
                if isinstance(created, (int, float)) and not isinstance(created, bool)
                else collected
            )
            items.append(
                {
                    "title": title,
                    "link": topic_url,
                    "canonical_url": canonicalize_url(topic_url),
                    "guid": guid,
                    "published": published,
                    "author": author,
                    "summary_html": body_html,
                    "full_html": body_html if body_html.strip() else "",
                    "is_full": bool(body_html.strip()),
                    "cover": None,
                    "discussion_url": topic_url,
                    "post_kind": "discussion",
                    "reply_count": _parse_non_negative_int(row.get("replies")),
                    "score": None,
                }
            )
    if rows and not items:
        raise ValueError("不支持的 JSON 列表格式")
    return items


def _parse_rss1(root, collected: int, source_name: str, base_url: str) -> list[dict]:
    items: list[dict] = []
    for item in root.findall(f"{RSS1_NS}item"):
        title = html.unescape((item.findtext(f"{RSS1_NS}title") or "").strip())
        link = _safe_http_url((item.findtext(f"{RSS1_NS}link") or "").strip(), base_url)
        if not title or not link:
            continue
        guid = (item.attrib.get(f"{RDF_NS}about") or "").strip() or link
        published = _parse_timestamp(item.findtext(f"{DC_NS}date"), collected)
        author = (item.findtext(f"{DC_NS}creator") or source_name).strip() or source_name
        summary_html = item.findtext(f"{RSS1_NS}description") or ""
        content_encoded = item.findtext(f"{CONTENT_NS}encoded") or ""
        full_html = content_encoded or (summary_html if _is_full_html(summary_html) else "")
        items.append(
            {
                "title": title,
                "link": link,
                "canonical_url": canonicalize_url(link),
                "guid": guid,
                "published": published,
                "author": author,
                "summary_html": summary_html,
                "full_html": full_html,
                "is_full": _is_full_html(full_html),
                "cover": None,
                "discussion_url": None,
                "post_kind": "article",
                "reply_count": None,
                "score": None,
            }
        )
    return items


def _parse_hn_json(data: bytes, collected: int, source_name: str) -> list[dict]:
    try:
        payload = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise ValueError("论坛 JSON 格式无效") from exc
    hits = payload.get("hits") if isinstance(payload, dict) else None
    if not isinstance(hits, list):
        raise ValueError("不支持的 JSON 订阅格式")
    items: list[dict] = []
    for hit in hits:
        if not isinstance(hit, dict):
            continue
        object_id = str(hit.get("objectID") or "").strip()
        title = html.unescape(str(hit.get("title") or hit.get("story_title") or "").strip())
        if not object_id or not title:
            continue
        discussion_url = f"https://news.ycombinator.com/item?id={object_id}"
        ext_url = _safe_http_url(str(hit.get("url") or "").strip())
        if ext_url and canonicalize_url(ext_url) != canonicalize_url(discussion_url):
            link = ext_url
            post_kind = "article"
        else:
            link = discussion_url
            post_kind = "discussion"
        story_text = hit.get("story_text") or ""
        if not isinstance(story_text, str):
            story_text = ""
        published_raw = hit.get("created_at_i")
        if isinstance(published_raw, (int, float)) and not isinstance(published_raw, bool):
            published = int(published_raw)
        else:
            published = _parse_timestamp(hit.get("created_at"), collected)
        author = str(hit.get("author") or source_name).strip() or source_name
        reply_count = _parse_non_negative_int(hit.get("num_comments"))
        score = _parse_non_negative_int(hit.get("points"))
        items.append(
            {
                "title": title,
                "link": link,
                "canonical_url": canonicalize_url(link),
                "guid": object_id,
                "published": published,
                "author": author,
                "summary_html": story_text,
                "full_html": story_text if post_kind == "discussion" and story_text.strip() else "",
                "is_full": bool(post_kind == "discussion" and story_text.strip()),
                "cover": None,
                "discussion_url": discussion_url,
                "post_kind": post_kind,
                "reply_count": reply_count,
                "score": score,
            }
        )
    return items


def _parse_rss(root, collected: int, source_name: str, base_url: str) -> list[dict]:
    items: list[dict] = []
    for item in root.findall("channel/item"):
        title = html.unescape((item.findtext("title") or "").strip())
        link = _safe_http_url((item.findtext("link") or "").strip(), base_url)
        if not title or not link:
            continue
        guid = (item.findtext("guid") or "").strip() or link
        published = _parse_timestamp(item.findtext("pubDate"), collected)
        author = (
            item.findtext(f"{DC_NS}creator")
            or item.findtext("author")
            or source_name
        ).strip() or source_name
        summary_html = item.findtext("description") or ""
        content_encoded = item.findtext(f"{CONTENT_NS}encoded") or ""
        full_html = content_encoded or (summary_html if _is_full_html(summary_html) else "")
        discussion = _safe_http_url((item.findtext("comments") or "").strip(), base_url)
        reply_count = _parse_non_negative_int(item.findtext(f"{SLASH_NS}comments"))
        post_kind = (
            "discussion"
            if discussion and canonicalize_url(discussion) == canonicalize_url(link)
            else "article"
        )
        cover = None
        enclosure = item.find("enclosure")
        if enclosure is not None and (enclosure.attrib.get("type") or "").startswith(
            "image/"
        ):
            cover = _safe_http_url(enclosure.attrib.get("url") or "", base_url)
        if not cover:
            media = item.find(f"{MEDIA_NS}content")
            if media is not None:
                cover = _safe_http_url(media.attrib.get("url") or "", base_url)
        items.append(
            {
                "title": title,
                "link": link,
                "canonical_url": canonicalize_url(link),
                "guid": guid,
                "published": published,
                "author": author,
                "summary_html": summary_html,
                "full_html": full_html,
                "is_full": _is_full_html(full_html),
                "cover": cover,
                "discussion_url": discussion,
                "post_kind": post_kind,
                "reply_count": reply_count,
                "score": None,
            }
        )
    return items


def _atom_findtext(el, name: str) -> str:
    return (el.findtext(f"{ATOM_NS}{name}") or el.findtext(name) or "").strip()


def _parse_atom(root, collected: int, source_name: str, base_url: str) -> list[dict]:
    items: list[dict] = []
    entries = root.findall(f"{ATOM_NS}entry") or root.findall("entry")
    for entry in entries:
        title = html.unescape(_atom_findtext(entry, "title"))
        link = None
        discussion = None
        cover = None
        links = entry.findall(f"{ATOM_NS}link") or entry.findall("link")
        for l_el in links:
            rel = (l_el.attrib.get("rel") or "alternate").lower()
            href = _safe_http_url(l_el.attrib.get("href") or "", base_url)
            if not href:
                continue
            if rel == "alternate" and not link:
                link = href
            elif rel == "replies" and not discussion:
                discussion = href
            elif rel == "enclosure" and (l_el.attrib.get("type") or "").startswith(
                "image/"
            ):
                cover = cover or href
        if not title or not link:
            continue
        guid = _atom_findtext(entry, "id") or link
        published = _parse_timestamp(
            _atom_findtext(entry, "published") or _atom_findtext(entry, "updated"),
            collected,
        )
        author_el = entry.find(f"{ATOM_NS}author")
        if author_el is None:
            author_el = entry.find("author")
        author = (
            _atom_findtext(author_el, "name") if author_el is not None else ""
        ) or source_name
        summary_html = _atom_findtext(entry, "summary")
        content_el = entry.find(f"{ATOM_NS}content")
        if content_el is None:
            content_el = entry.find("content")
        full_html = ""
        if content_el is not None:
            if content_el.attrib.get("type", "").lower() == "xhtml":
                full_html = "".join(
                    tostring(c, encoding="unicode", method="html") for c in content_el
                )
            else:
                full_html = content_el.text or ""
        reply_count = _parse_non_negative_int(_atom_findtext(entry, f"{THR_NS}total"))
        post_kind = (
            "discussion"
            if discussion and canonicalize_url(discussion) == canonicalize_url(link)
            else "article"
        )
        items.append(
            {
                "title": title,
                "link": link,
                "canonical_url": canonicalize_url(link),
                "guid": guid,
                "published": published,
                "author": author,
                "summary_html": summary_html,
                "full_html": full_html,
                "is_full": _is_full_html(full_html),
                "cover": cover,
                "discussion_url": discussion,
                "post_kind": post_kind,
                "reply_count": reply_count,
                "score": None,
            }
        )
    return items
