from django.db import migrations


def keep(apps, schema_editor):
    """A school that already wrote pages or news keeps its website. The others start closed, until they switch it on."""
    Website, Page, Post = (apps.get_model("connect", m) for m in ("Website", "WebPage", "WebPost"))
    for school in set(Page.objects.values_list("school_id", flat=True)) | set(Post.objects.values_list("school_id", flat=True)):
        Website.objects.get_or_create(school_id=school, defaults={"on": True})


class Migration(migrations.Migration):
    dependencies = [("connect", "0004_website")]
    operations = [migrations.RunPython(keep, migrations.RunPython.noop)]
