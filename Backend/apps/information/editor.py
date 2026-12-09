"""Safe conversion between Organization Portal rich-text editor and content_blocks."""
from html import escape
from html.parser import HTMLParser
import json
import re

from django.core.exceptions import ValidationError
from django.utils.safestring import mark_safe

from apps.information.content_blocks import validate_content_blocks

PROSE_BLOCK_TYPES = frozenset({"heading", "paragraph", "bullet_list", "numbered_list"})
SUPPLEMENTAL_BLOCK_TYPES = frozenset({"image", "link", "call_to_action"})

_IGNORED_TAGS = frozenset(
    {
        "script",
        "style",
        "iframe",
        "object",
        "embed",
        "svg",
        "noscript",
        "template",
        "textarea",
        "select",
        "option",
        "button",
        "form",
        "head",
    }
)
_HEADING_TAGS = {"h1": 1, "h2": 2, "h3": 3, "h4": 4, "h5": 5, "h6": 6}
_BOLD_TAGS = frozenset({"strong", "b"})
_ITALIC_TAGS = frozenset({"em", "i"})

# Only match non-whitespace-bounded markers so arithmetic like "2 * 3" stays literal.
_BOLD_ITALIC_RE = re.compile(r"\*\*\*([^\*\n](?:[^\n]*?[^\*\n])?)\*\*\*")
_BOLD_RE = re.compile(r"\*\*([^\*\n](?:[^\n]*?[^\*\n])?)\*\*")
_ITALIC_RE = re.compile(r"(?<!\*)\*([^\*\s](?:[^\n]*?[^\*\s])?)\*(?!\*)")


def _wrap_inline_formatting(text: str, *, bold: bool, italic: bool) -> str:
    if not text or (not bold and not italic):
        return text
    leading = text[: len(text) - len(text.lstrip(" \t"))]
    trailing = text[len(text.rstrip(" \t")) :]
    core = text.strip(" \t")
    if not core:
        return text
    if bold and italic:
        return f"{leading}***{core}***{trailing}"
    if bold:
        return f"{leading}**{core}**{trailing}"
    return f"{leading}*{core}*{trailing}"


def _clean_multiline_text(chunks: list[str]) -> str:
    joined = "".join(chunks).replace("\r\n", "\n").replace("\r", "\n")
    # Remove spaces immediately before/after explicit line breaks.
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in joined.split("\n")]
    while lines and not lines[0]:
        lines.pop(0)
    while lines and not lines[-1]:
        lines.pop()
    return "\n".join(lines)


def _clean_heading_text(chunks: list[str]) -> str:
    joined = "".join(chunks).replace("\r\n", " ").replace("\r", " ").replace("\n", " ")
    return re.sub(r"[ \t]+", " ", joined).strip()


class _RichTextToBlocksParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.blocks: list[dict] = []
        self.ignored_depth = 0
        self.bold_depth = 0
        self.italic_depth = 0

        self.heading_level: int | None = None
        self.heading_chunks: list[str] = []

        self.paragraph_chunks: list[str] = []

        self.list_stack: list[dict] = []
        self.in_list_item = False
        self.list_item_chunks: list[str] = []

    def _flush_paragraph(self):
        text = _clean_multiline_text(self.paragraph_chunks)
        self.paragraph_chunks = []
        if text:
            self.blocks.append({"type": "paragraph", "text": text})

    def _flush_heading(self):
        if self.heading_level is None:
            return
        text = _clean_heading_text(self.heading_chunks)
        level = self.heading_level
        self.heading_level = None
        self.heading_chunks = []
        if text:
            self.blocks.append({"type": "heading", "level": level, "text": text})

    def _flush_list_item(self):
        if not self.in_list_item:
            return
        self.in_list_item = False
        text = _clean_multiline_text(self.list_item_chunks)
        self.list_item_chunks = []
        if text and self.list_stack:
            self.list_stack[-1]["items"].append(text)

    def _close_top_list(self):
        self._flush_list_item()
        if not self.list_stack:
            return
        current = self.list_stack.pop()
        if current["items"]:
            self.blocks.append({"type": current["type"], "items": current["items"]})

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        if self.ignored_depth > 0:
            if tag in _IGNORED_TAGS:
                self.ignored_depth += 1
            return
        if tag in _IGNORED_TAGS:
            self.ignored_depth = 1
            return

        if tag in _BOLD_TAGS:
            self.bold_depth += 1
            return
        if tag in _ITALIC_TAGS:
            self.italic_depth += 1
            return

        if tag == "br":
            if self.heading_level is not None:
                self.heading_chunks.append(" ")
            elif self.in_list_item:
                self.list_item_chunks.append("\n")
            else:
                self.paragraph_chunks.append("\n")
            return

        if tag in _HEADING_TAGS:
            self._flush_paragraph()
            while self.list_stack:
                self._close_top_list()
            self._flush_heading()
            self.heading_level = _HEADING_TAGS[tag]
            self.heading_chunks = []
            return

        if tag in {"p", "div", "blockquote"}:
            if self.in_list_item:
                if self.list_item_chunks and not "".join(self.list_item_chunks).endswith("\n"):
                    self.list_item_chunks.append("\n")
                return
            self._flush_heading()
            while self.list_stack:
                self._close_top_list()
            self._flush_paragraph()
            return

        if tag in {"ul", "ol"}:
            self._flush_heading()
            self._flush_paragraph()
            self._flush_list_item()
            list_type = "bullet_list" if tag == "ul" else "numbered_list"
            self.list_stack.append({"type": list_type, "items": []})
            return

        if tag == "li":
            if not self.list_stack:
                self._flush_heading()
                self._flush_paragraph()
                self.list_stack.append({"type": "bullet_list", "items": []})
            self._flush_list_item()
            self.in_list_item = True
            self.list_item_chunks = []
            return

    def handle_endtag(self, tag):
        tag = tag.lower()
        if self.ignored_depth > 0:
            if tag in _IGNORED_TAGS:
                self.ignored_depth -= 1
            return

        if tag in _BOLD_TAGS:
            if self.bold_depth > 0:
                self.bold_depth -= 1
            return
        if tag in _ITALIC_TAGS:
            if self.italic_depth > 0:
                self.italic_depth -= 1
            return

        if tag in _HEADING_TAGS:
            self._flush_heading()
            return

        if tag in {"p", "div", "blockquote"}:
            if self.in_list_item:
                if self.list_item_chunks and not "".join(self.list_item_chunks).endswith("\n"):
                    self.list_item_chunks.append("\n")
                return
            self._flush_paragraph()
            return

        if tag == "li":
            self._flush_list_item()
            return

        if tag in {"ul", "ol"}:
            self._close_top_list()
            return

    def handle_data(self, data):
        if self.ignored_depth > 0 or not data:
            return
        # Collapse raw HTML source indentation/newlines inside tags unless <br> was used.
        normalized = data.replace("\r\n", " ").replace("\r", " ").replace("\n", " ")
        formatted = _wrap_inline_formatting(
            normalized,
            bold=self.bold_depth > 0,
            italic=self.italic_depth > 0,
        )
        if self.heading_level is not None:
            self.heading_chunks.append(formatted)
        elif self.in_list_item:
            self.list_item_chunks.append(formatted)
        elif self.list_stack:
            # Loose text directly inside ul/ol outside li: ignore whitespace, otherwise keep item
            if normalized.strip():
                self.list_stack[-1]["items"].append(formatted.strip())
        else:
            self.paragraph_chunks.append(formatted)

    def finalize(self) -> list[dict]:
        self._flush_heading()
        self._flush_paragraph()
        while self.list_stack:
            self._close_top_list()
        return self.blocks


def html_to_content_blocks(raw_html: str) -> list[dict]:
    """Convert sanitized rich-text editor HTML into validated content_blocks JSON."""
    if not isinstance(raw_html, str) or not raw_html.strip():
        return []

    text = raw_html.strip()
    # If plain text (no angle-bracket markup) was submitted directly (e.g. non-JS),
    # split blank lines into separate paragraphs while preserving single line breaks.
    if "<" not in text and ">" not in text:
        blocks = []
        for chunk in re.split(r"(?:\r?\n){2,}", text):
            cleaned = _clean_multiline_text([chunk])
            if cleaned:
                blocks.append({"type": "paragraph", "text": cleaned})
        validate_content_blocks(blocks)
        return blocks

    parser = _RichTextToBlocksParser()
    parser.feed(text)
    parser.close()
    blocks = parser.finalize()
    validate_content_blocks(blocks)
    return blocks


def format_inline_text_html(text: str, *, preserve_breaks: bool = True) -> str:
    """Escape plain text first, then render safe inline **bold**, *italic*, and line breaks."""
    escaped = escape(text or "")
    escaped = _BOLD_ITALIC_RE.sub(r"<strong><em>\1</em></strong>", escaped)
    escaped = _BOLD_RE.sub(r"<strong>\1</strong>", escaped)
    escaped = _ITALIC_RE.sub(r"<em>\1</em>", escaped)
    if preserve_breaks:
        escaped = escaped.replace("\r\n", "\n").replace("\r", "\n").replace("\n", "<br>")
    return mark_safe(escaped)


def content_blocks_to_editor_html(blocks: list[dict] | None) -> str:
    """Convert existing JSON content_blocks prose into safe HTML for the rich-text editor."""
    if not isinstance(blocks, list):
        return ""
    parts: list[str] = []
    for block in blocks:
        if not isinstance(block, dict):
            continue
        block_type = block.get("type")
        if block_type == "heading":
            level = block.get("level")
            if not isinstance(level, int) or isinstance(level, bool) or not 1 <= level <= 6:
                level = 2
            text_html = format_inline_text_html(block.get("text") or "", preserve_breaks=False)
            parts.append(f"<h{level}>{text_html}</h{level}>")
        elif block_type == "paragraph":
            text_html = format_inline_text_html(block.get("text") or "", preserve_breaks=True)
            parts.append(f"<p>{text_html}</p>")
        elif block_type == "bullet_list":
            items = block.get("items") or []
            li_html = "".join(
                f"<li>{format_inline_text_html(str(item), preserve_breaks=True)}</li>"
                for item in items
                if isinstance(item, str) and item.strip()
            )
            if li_html:
                parts.append(f"<ul>{li_html}</ul>")
        elif block_type == "numbered_list":
            items = block.get("items") or []
            li_html = "".join(
                f"<li>{format_inline_text_html(str(item), preserve_breaks=True)}</li>"
                for item in items
                if isinstance(item, str) and item.strip()
            )
            if li_html:
                parts.append(f"<ol>{li_html}</ol>")
    return "".join(parts)


def extract_supplemental_blocks(blocks: list[dict] | None) -> list[dict]:
    """Extract existing non-prose blocks (image, link, call_to_action) with prose anchor positions."""
    if not isinstance(blocks, list):
        return []
    supplemental: list[dict] = []
    prose_count = 0
    for block in blocks:
        if not isinstance(block, dict):
            continue
        block_type = block.get("type")
        if block_type in PROSE_BLOCK_TYPES:
            prose_count += 1
        elif block_type in SUPPLEMENTAL_BLOCK_TYPES:
            item = dict(block)
            item["anchor"] = prose_count
            supplemental.append(item)
    return supplemental


def parse_supplemental_blocks_json(raw_json: str) -> list[dict]:
    """Parse and validate supplemental blocks (image, link, call_to_action) from editor form."""
    if not raw_json or not raw_json.strip():
        return []
    try:
        parsed = json.loads(raw_json)
    except (TypeError, ValueError) as exc:
        raise ValidationError("Links, buttons, or images payload is invalid.") from exc
    if not isinstance(parsed, list):
        raise ValidationError("Links, buttons, or images payload must be a list.")

    cleaned: list[dict] = []
    anchors: list[int | None] = []
    for raw_item in parsed:
        if not isinstance(raw_item, dict):
            raise ValidationError("Each supplemental block must be an object.")
        anchor = raw_item.get("anchor")
        item = {k: v for k, v in raw_item.items() if k != "anchor"}
        if item.get("type") not in SUPPLEMENTAL_BLOCK_TYPES:
            raise ValidationError("Unsupported supplemental block type.")
        if item.get("type") == "image" and not item.get("caption"):
            item.pop("caption", None)
        cleaned.append(item)
        anchors.append(anchor if isinstance(anchor, int) and not isinstance(anchor, bool) and anchor >= 0 else None)

    validate_content_blocks(cleaned)
    result: list[dict] = []
    for item, anchor in zip(cleaned, anchors):
        with_anchor = dict(item)
        if anchor is not None:
            with_anchor["anchor"] = anchor
        result.append(with_anchor)
    return result


def merge_editor_and_supplemental_blocks(
    prose_blocks: list[dict], supplemental_blocks: list[dict]
) -> list[dict]:
    """Combine rich-text prose blocks with supplemental blocks preserving order."""
    if not supplemental_blocks:
        validate_content_blocks(prose_blocks)
        return prose_blocks

    by_anchor: dict[int, list[dict]] = {}
    tail: list[dict] = []
    prose_len = len(prose_blocks)

    for raw in supplemental_blocks:
        anchor = raw.get("anchor")
        clean_block = {k: v for k, v in raw.items() if k != "anchor"}
        if isinstance(anchor, int) and not isinstance(anchor, bool) and 0 <= anchor <= prose_len:
            by_anchor.setdefault(anchor, []).append(clean_block)
        else:
            tail.append(clean_block)

    merged: list[dict] = []
    for index, block in enumerate(prose_blocks):
        merged.extend(by_anchor.get(index, ()))
        merged.append(block)
    merged.extend(by_anchor.get(prose_len, ()))
    merged.extend(tail)

    validate_content_blocks(merged)
    return merged
