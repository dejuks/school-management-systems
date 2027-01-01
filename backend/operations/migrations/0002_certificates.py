from django.db import migrations

TEMPLATES = [
    ("Transfer certificate", "Transfer certificate", "This is to certify that\n{name} ({student_no})\nwas a student of {school} in {section}, academic year {year}.\nLast yearly average: {average}. Status: {status}.\nThe student has our permission to continue at another school."),
    ("Character certificate", "Certificate of good conduct", "This is to certify that\n{name} ({student_no})\nof {section}, academic year {year}, has shown good conduct at {school}."),
    ("Completion certificate", "Certificate of completion", "This is to certify that\n{name}\nhas completed {grade} at {school} in {year}\nwith an average of {average}."),
]


def add(apps, schema_editor):
    if not apps.get_model("academics", "School").objects.exists():
        return  # a new database: each school gets these when it is created
    model = apps.get_model("operations", "CertificateTemplate")
    for name, title, text in TEMPLATES:
        model.objects.create(name=name, title=title, text=text)


class Migration(migrations.Migration):
    dependencies = [("academics", "0004_school_hidden_modules_school_late_after_and_more"), ("operations", "0001_initial")]
    operations = [migrations.RunPython(add, migrations.RunPython.noop)]
