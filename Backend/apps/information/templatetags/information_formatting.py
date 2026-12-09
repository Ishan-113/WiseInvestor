from django import template

from apps.information.editor import format_inline_text_html

register = template.Library()


@register.filter(name="format_info_text")
def format_info_text(value: str, preserve_breaks: bool = True) -> str:
    return format_inline_text_html(value or "", preserve_breaks=bool(preserve_breaks))
