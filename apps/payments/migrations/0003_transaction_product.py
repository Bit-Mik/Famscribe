import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('payments', '0002_transaction_transaction_type'),
        ('products', '0004_digitalproduct_preview_image_and_more'),
    ]

    operations = [
        migrations.AddField(
            model_name='transaction',
            name='product',
            field=models.ForeignKey(
                blank=True,
                help_text='The digital product purchased. Nullable for membership transactions or if product is deleted.',
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name='transactions',
                to='products.digitalproduct'
            ),
        ),
    ]

