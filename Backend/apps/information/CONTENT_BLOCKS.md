# Public information content block contract

`content_blocks` is an ordered JSON array. Each entry is plain data; text is
rendered as escaped text by Django and as Flutter `Text`, never as HTML.
Unknown fields and block types are rejected.

Supported blocks:

```json
{"type": "heading", "level": 2, "text": "Section heading"}
{"type": "paragraph", "text": "Plain-text paragraph"}
{"type": "image", "url": "/media/information/diagram.png", "alt": "Diagram description", "caption": "Optional caption"}
{"type": "bullet_list", "items": ["First item", "Second item"]}
{"type": "numbered_list", "items": ["First step", "Second step"]}
{"type": "link", "label": "Read more", "url": "https://example.com/information"}
{"type": "call_to_action", "label": "Open the guide", "url": "/information/guide/"}
```

`heading.level` is an integer from 1 through 6. List items and labels must be
non-empty strings. Image alternative text is required. URLs may be HTTPS or a
single-slash root-relative path; protocol-relative URLs, credentials in URLs,
backslashes, and non-HTTPS external schemes are not accepted. Content is not
trusted markup and must not be passed to an HTML-safe renderer.
