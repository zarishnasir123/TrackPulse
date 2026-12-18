import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('dispatch', '0003_rider_reservations_and_offers'),
        ('orders', '0006_delivery_verification'),
    ]

    operations = [
        migrations.AlterField(
            model_name='dispatchjob',
            name='delivery',
            field=models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='dispatch_jobs', to='orders.delivery'),
        ),
        migrations.AddConstraint(
            model_name='dispatchjob',
            constraint=models.UniqueConstraint(condition=models.Q(('status__in', ('ASSIGNED', 'CANCELLED')), _negated=True), fields=('delivery',), name='dispatch_one_open_job_per_delivery'),
        ),
    ]
