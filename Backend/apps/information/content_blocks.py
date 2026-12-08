"""Validation for the shared, non-HTML public content block contract."""
from urllib.parse import urlsplit

from django.core.exceptions import ValidationError


_BLOCK_FIELDS = {
    "heading": ({"text", "level"}, set()),
    "paragraph": ({"text"}, set()),
    "image": ({"url", "alt"}, {"caption"}),
    "bullet_list": ({"items"}, set()),
    "numbered_list": ({"items"}, set()),
    "link": ({"label", "url"}, set()),
    "call_to_action": ({"label", "url"}, set()),
}


def _non_empty_text(value):
    return isinstance(value, str) and bool(value.strip())


def is_safe_content_url(value):
    if not _non_empty_text(value) or "\\" in value:
        return False
    if any(ord(char) < 32 for char in value):
        return False
    if value.startswith("/") and not value.startswith("//"):
        return True
    parsed = urlsplit(value)
    return (
        parsed.scheme == "https"
        and bool(parsed.netloc)
        and parsed.username is None
        and parsed.password is None
    )


def validate_content_blocks(blocks):
    if not isinstance(blocks, list):
        raise ValidationError("Content blocks must be a JSON list.")

    for index, block in enumerate(blocks):
        label = f"Block {index + 1}"
        if not isinstance(block, dict):
            raise ValidationError(f"{label} must be a JSON object.")

        block_type = block.get("type")
        if block_type not in _BLOCK_FIELDS:
            raise ValidationError(f"{label} has an unsupported type.")

        required, optional = _BLOCK_FIELDS[block_type]
        keys = set(block)
        missing = required - keys
        extra = keys - required - optional - {"type"}
        if missing:
            raise ValidationError(
                f"{label} is missing required fields: {', '.join(sorted(missing))}."
            )
        if extra:
            raise ValidationError(
                f"{label} has unsupported fields: {', '.join(sorted(extra))}."
            )

        if block_type in {"heading", "paragraph"}:
            if not _non_empty_text(block.get("text")):
                raise ValidationError(f"{label} requires non-empty text.")

        if block_type == "heading":
            level = block.get("level")
            if isinstance(level, bool) or not isinstance(level, int) or not 1 <= level <= 6:
                raise ValidationError(f"{label} heading level must be an integer from 1 to 6.")
        elif block_type == "image":
            if not is_safe_content_url(block.get("url")):
                raise ValidationError(f"{label} image URL must be HTTPS or a root-relative path.")
            if not _non_empty_text(block.get("alt")):
                raise ValidationError(f"{label} requires alternative text.")
            caption = block.get("caption")
            if caption is not None and not isinstance(caption, str):
                raise ValidationError(f"{label} caption must be text.")
        elif block_type in {"bullet_list", "numbered_list"}:
            items = block.get("items")
            if (
                not isinstance(items, list)
                or not items
                or any(not _non_empty_text(item) for item in items)
            ):
                raise ValidationError(f"{label} requires a list of non-empty text items.")
        elif block_type in {"link", "call_to_action"}:
            if not _non_empty_text(block.get("label")):
                raise ValidationError(f"{label} requires a non-empty label.")
            if not is_safe_content_url(block.get("url")):
                raise ValidationError(f"{label} URL must be HTTPS or a root-relative path.")
