from django.db import migrations


def add(apps, schema_editor):
    """Monthly employment income tax, Proclamation 1395/2025, in force since July 2025."""
    if not apps.get_model("academics", "School").objects.exists():
        return  # a new database: each school gets these when it is created
    band = apps.get_model("hr", "TaxBand")
    for above, rate in ((0, 0), (2000, 15), (4000, 20), (7000, 25), (10000, 30), (14000, 35)):
        band.objects.create(above=above, rate=rate)


class Migration(migrations.Migration):
    dependencies = [("academics", "0004_school_hidden_modules_school_late_after_and_more"), ("hr", "0001_initial")]
    operations = [migrations.RunPython(add, migrations.RunPython.noop)]
