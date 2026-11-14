from django.db import migrations
from django.contrib.auth.hashers import check_password, make_password


def disable_demo_passwords(apps, schema_editor):
    User = apps.get_model('auth', 'User')
    for username, email in [('creator_alice', 'alice@example.com'), ('creator_bob', 'bob@example.com'),
                            ('creator_charlie', 'charlie@example.com'), ('creator_diana', 'diana@example.com')]:
        user = User.objects.filter(username=username, email__iexact=email).first()
        if user and check_password('password123', user.password):
            user.password = make_password(None)
            user.save(update_fields=['password'])


class Migration(migrations.Migration):
    dependencies = [('accounts', '0009_creator_closed_at_creator_signup_pending')]
    operations = [migrations.RunPython(disable_demo_passwords, migrations.RunPython.noop)]
