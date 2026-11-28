"""Markdown sanitisation.

Rich text is stored as Markdown and a sanitised HTML rendering. Only this
allow-list may survive; scripts, styles, iframes, event attributes and
javascript: URLs never do. The SPA renders the sanitised HTML.
"""

import markdown as markdown_lib
import nh3

ALLOWED_TAGS = {
    "a",
    "b",
    "blockquote",
    "br",
    "code",
    "em",
    "h2",
    "h3",
    "h4",
    "hr",
    "i",
    "li",
    "ol",
    "p",
    "pre",
    "s",
    "strong",
    "table",
    "tbody",
    "td",
    "th",
    "thead",
    "tr",
    "u",
    "ul",
}

ALLOWED_ATTRIBUTES = {"a": {"href", "title"}}

LINK_REL = "noopener noreferrer nofollow"


def render_markdown(source: str | None, *, max_chars: int = 20000) -> str:
    if not source:
        return ""
    text = source[:max_chars]
    html = markdown_lib.markdown(text, extensions=["extra", "sane_lists"])
    return nh3.clean(
        html,
        tags=ALLOWED_TAGS,
        attributes=ALLOWED_ATTRIBUTES,
        link_rel=LINK_REL,
        url_schemes={"http", "https", "mailto"},
    )


def safe_filename(value: str | None, *, fallback: str = "document.bin") -> str:
    """Strip characters that can break or inject into Content-Disposition."""
    cleaned = "".join(
        ch for ch in (value or "") if ch.isprintable() and ch not in '";\\/\r\n'
    ).strip()
    return (cleaned or fallback)[:160]


def safe_link_url(value: str | None) -> str | None:
    """Validate a staff-entered URL that will be rendered as a link target.

    Only https, http and site-relative paths survive. Anything else -
    `javascript:`, `data:`, `vbscript:` and friends - is rejected at write time
    so the invariant does not depend on every rendering framework staying
    alert (React already blocks javascript: URLs; email templates and future
    native consumers may not).
    """
    if value is None:
        return None
    raw = str(value).strip()
    if not raw:
        return None
    lowered = raw.lower()
    # Control characters can smuggle a scheme past naive checks; refuse them.
    if any(ord(ch) < 0x20 for ch in raw):
        raise ValueError("URLs cannot contain control characters.")
    if lowered.startswith(("https://", "http://")):
        return raw
    if raw.startswith("/") and not raw.startswith("//"):
        return raw
    raise ValueError("Use an https:// or http:// URL, or a site-relative path starting with /.")

