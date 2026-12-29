"""Rebrand the current platform About Us page as a new immutable version."""
from copy import deepcopy

from django.db import migrations
from django.db.models import Max
from django.utils import timezone


def rename_about_us(apps, schema_editor):
    Page = apps.get_model("information", "InformationPage")
    pages = Page.objects.using(schema_editor.connection.alias).filter(
        organization__isnull=True, slug="about-us"
    )
    current = pages.select_for_update().filter(is_current=True, status="PUBLISHED").first()
    if current is None:
        return

    def branded(value):
        return value.replace("WiseInvestor", "Intuvane") if isinstance(value, str) else value

    blocks = deepcopy(current.content_blocks)
    for block in blocks:
        for key in ("text", "alt", "caption", "label"):
            if isinstance(block.get(key), str):
                block[key] = branded(block[key])
        if isinstance(block.get("items"), list):
            block["items"] = [branded(item) for item in block["items"]]
    title, summary = branded(current.title), branded(current.summary)
    if (title, summary, blocks) == (current.title, current.summary, current.content_blocks):
        return
    next_version = pages.aggregate(latest=Max("version"))["latest"] + 1
    now = timezone.now()
    pages.filter(pk=current.pk).update(is_current=False, updated_at=now)
    pages.create(
        slug=current.slug, version=next_version, title=title, summary=summary,
        content_blocks=blocks, status="PUBLISHED", is_current=True,
        published_at=now, effective_from=current.effective_from,
        display_order=current.display_order,
    )


class Migration(migrations.Migration):
    dependencies = [("information", "0002_remove_informationpage_uq_info_page_slug_version_and_more")]
    operations = [migrations.RunPython(rename_about_us, migrations.RunPython.noop)]
