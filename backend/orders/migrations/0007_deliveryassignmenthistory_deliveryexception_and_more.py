import django.db.models.deletion
import django.utils.timezone
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('accounts', '0004_rider_availability'),
        ('dispatch', '0004_alter_dispatchjob_delivery_and_more'),
        ('orders', '0006_delivery_verification'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='DeliveryAssignmentHistory',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('assigned_at', models.DateTimeField()),
                ('ended_at', models.DateTimeField(blank=True, null=True)),
                ('end_reason', models.CharField(blank=True, choices=[('COMPLETED', 'Completed'), ('CANCELLED', 'Cancelled'), ('REASSIGNED', 'Reassigned'), ('RETURNED', 'Returned')], max_length=10)),
            ],
            options={
                'ordering': ('assigned_at', 'id'),
            },
        ),
        migrations.CreateModel(
            name='DeliveryException',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('reason_code', models.CharField(choices=[('RIDER_BREAKDOWN', 'Rider breakdown'), ('CUSTOMER_UNAVAILABLE', 'Customer unavailable'), ('UNSAFE_LOCATION', 'Unsafe location'), ('DAMAGED_PARCEL', 'Damaged parcel'), ('OTHER', 'Other'), ('PICKUP_UNAVAILABLE', 'Pickup unavailable')], max_length=24)),
                ('description', models.CharField(blank=True, max_length=500)),
                ('status_at_report', models.CharField(choices=[('PLACED', 'Placed'), ('ASSIGNED', 'Assigned'), ('EN_ROUTE_TO_PICKUP', 'En route to pickup'), ('ARRIVED_AT_PICKUP', 'Arrived at pickup'), ('PICKED_UP', 'Picked up'), ('IN_TRANSIT', 'In transit'), ('ARRIVED_AT_DROPOFF', 'Arrived at drop-off'), ('DELIVERED', 'Delivered'), ('CANCELLED', 'Cancelled'), ('DELIVERY_EXCEPTION', 'Delivery exception'), ('RETURN_REQUIRED', 'Return required'), ('RETURNING', 'Returning to pickup'), ('RETURNED', 'Returned')], max_length=20)),
                ('resolution_status', models.CharField(choices=[('OPEN', 'Open'), ('RESOLVED', 'Resolved')], default='OPEN', max_length=8)),
                ('resolution_action', models.CharField(blank=True, choices=[('REDISPATCH', 'Redispatch'), ('RESUME', 'Resume'), ('RETURN', 'Authorize return'), ('CANCEL', 'Cancelled by customer')], max_length=10, null=True)),
                ('resolution_reason', models.CharField(blank=True, max_length=500)),
                ('reported_at', models.DateTimeField(default=django.utils.timezone.now, editable=False)),
                ('resolved_at', models.DateTimeField(blank=True, null=True)),
            ],
            options={
                'ordering': ('-reported_at', '-id'),
            },
        ),
        migrations.RemoveConstraint(
            model_name='delivery',
            name='delivery_status_valid',
        ),
        migrations.RemoveConstraint(
            model_name='delivery',
            name='unique_active_delivery_per_rider',
        ),
        migrations.RemoveConstraint(
            model_name='deliverystatushistory',
            name='delivery_history_new_valid',
        ),
        migrations.RemoveConstraint(
            model_name='deliverystatushistory',
            name='delivery_history_transition_valid',
        ),
        migrations.AddField(
            model_name='delivery',
            name='returned_at',
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AlterField(
            model_name='delivery',
            name='status',
            field=models.CharField(choices=[('PLACED', 'Placed'), ('ASSIGNED', 'Assigned'), ('EN_ROUTE_TO_PICKUP', 'En route to pickup'), ('ARRIVED_AT_PICKUP', 'Arrived at pickup'), ('PICKED_UP', 'Picked up'), ('IN_TRANSIT', 'In transit'), ('ARRIVED_AT_DROPOFF', 'Arrived at drop-off'), ('DELIVERED', 'Delivered'), ('CANCELLED', 'Cancelled'), ('DELIVERY_EXCEPTION', 'Delivery exception'), ('RETURN_REQUIRED', 'Return required'), ('RETURNING', 'Returning to pickup'), ('RETURNED', 'Returned')], db_index=True, default='PLACED', editable=False, max_length=20),
        ),
        migrations.AlterField(
            model_name='deliverystatushistory',
            name='new_status',
            field=models.CharField(choices=[('PLACED', 'Placed'), ('ASSIGNED', 'Assigned'), ('EN_ROUTE_TO_PICKUP', 'En route to pickup'), ('ARRIVED_AT_PICKUP', 'Arrived at pickup'), ('PICKED_UP', 'Picked up'), ('IN_TRANSIT', 'In transit'), ('ARRIVED_AT_DROPOFF', 'Arrived at drop-off'), ('DELIVERED', 'Delivered'), ('CANCELLED', 'Cancelled'), ('DELIVERY_EXCEPTION', 'Delivery exception'), ('RETURN_REQUIRED', 'Return required'), ('RETURNING', 'Returning to pickup'), ('RETURNED', 'Returned')], max_length=20),
        ),
        migrations.AlterField(
            model_name='deliverystatushistory',
            name='previous_status',
            field=models.CharField(blank=True, choices=[('PLACED', 'Placed'), ('ASSIGNED', 'Assigned'), ('EN_ROUTE_TO_PICKUP', 'En route to pickup'), ('ARRIVED_AT_PICKUP', 'Arrived at pickup'), ('PICKED_UP', 'Picked up'), ('IN_TRANSIT', 'In transit'), ('ARRIVED_AT_DROPOFF', 'Arrived at drop-off'), ('DELIVERED', 'Delivered'), ('CANCELLED', 'Cancelled'), ('DELIVERY_EXCEPTION', 'Delivery exception'), ('RETURN_REQUIRED', 'Return required'), ('RETURNING', 'Returning to pickup'), ('RETURNED', 'Returned')], max_length=20, null=True),
        ),
        migrations.AddConstraint(
            model_name='delivery',
            constraint=models.CheckConstraint(condition=models.Q(('status__in', ('PLACED', 'ASSIGNED', 'EN_ROUTE_TO_PICKUP', 'ARRIVED_AT_PICKUP', 'PICKED_UP', 'IN_TRANSIT', 'ARRIVED_AT_DROPOFF', 'DELIVERED', 'CANCELLED', 'DELIVERY_EXCEPTION', 'RETURN_REQUIRED', 'RETURNING', 'RETURNED'))), name='delivery_status_valid'),
        ),
        migrations.AddConstraint(
            model_name='delivery',
            constraint=models.UniqueConstraint(condition=models.Q(('assigned_rider__isnull', False), ('status__in', ('ASSIGNED', 'EN_ROUTE_TO_PICKUP', 'ARRIVED_AT_PICKUP', 'PICKED_UP', 'IN_TRANSIT', 'ARRIVED_AT_DROPOFF', 'DELIVERY_EXCEPTION', 'RETURN_REQUIRED', 'RETURNING'))), fields=('assigned_rider',), name='unique_active_delivery_per_rider'),
        ),
        migrations.AddConstraint(
            model_name='delivery',
            constraint=models.CheckConstraint(condition=models.Q(models.Q(('returned_at__isnull', False), ('status', 'RETURNED')), models.Q(models.Q(('status', 'RETURNED'), _negated=True), ('returned_at__isnull', True)), _connector='OR'), name='delivery_returned_timestamp'),
        ),
        migrations.AddConstraint(
            model_name='delivery',
            constraint=models.CheckConstraint(condition=models.Q(models.Q(('status__in', ('DELIVERY_EXCEPTION', 'RETURN_REQUIRED', 'RETURNING', 'RETURNED')), _negated=True), models.Q(('assigned_at__isnull', False), ('assigned_rider__isnull', False)), _connector='OR'), name='delivery_exception_requires_rider'),
        ),
        migrations.AddConstraint(
            model_name='delivery',
            constraint=models.CheckConstraint(condition=models.Q(models.Q(('status__in', ('RETURN_REQUIRED', 'RETURNING', 'RETURNED')), _negated=True), ('picked_up_at__isnull', False), _connector='OR'), name='delivery_return_requires_pickup'),
        ),
        migrations.AddConstraint(
            model_name='deliverystatushistory',
            constraint=models.CheckConstraint(condition=models.Q(('new_status__in', ['PLACED', 'ASSIGNED', 'EN_ROUTE_TO_PICKUP', 'ARRIVED_AT_PICKUP', 'PICKED_UP', 'IN_TRANSIT', 'ARRIVED_AT_DROPOFF', 'DELIVERED', 'CANCELLED', 'DELIVERY_EXCEPTION', 'RETURN_REQUIRED', 'RETURNING', 'RETURNED'])), name='delivery_history_new_valid'),
        ),
        migrations.AddConstraint(
            model_name='deliverystatushistory',
            constraint=models.CheckConstraint(condition=models.Q(models.Q(('new_status', 'PLACED'), ('previous_status__isnull', True)), models.Q(('previous_status__in', ['PLACED', 'ASSIGNED', 'EN_ROUTE_TO_PICKUP', 'ARRIVED_AT_PICKUP', 'PICKED_UP', 'IN_TRANSIT', 'ARRIVED_AT_DROPOFF', 'DELIVERED', 'CANCELLED', 'DELIVERY_EXCEPTION', 'RETURN_REQUIRED', 'RETURNING', 'RETURNED']), ('previous_status__isnull', False), models.Q(('previous_status', models.F('new_status')), _negated=True)), _connector='OR'), name='delivery_history_transition_valid'),
        ),
        migrations.AddField(
            model_name='deliveryassignmenthistory',
            name='assigned_by',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='assigned_delivery_history', to=settings.AUTH_USER_MODEL),
        ),
        migrations.AddField(
            model_name='deliveryassignmenthistory',
            name='delivery',
            field=models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='assignment_history', to='orders.delivery'),
        ),
        migrations.AddField(
            model_name='deliveryassignmenthistory',
            name='dispatch_job',
            field=models.OneToOneField(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='assignment', to='dispatch.dispatchjob'),
        ),
        migrations.AddField(
            model_name='deliveryassignmenthistory',
            name='rider',
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='delivery_assignment_history', to='accounts.riderprofile'),
        ),
        migrations.AddField(
            model_name='deliveryexception',
            name='delivery',
            field=models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='exceptions', to='orders.delivery'),
        ),
        migrations.AddField(
            model_name='deliveryexception',
            name='reported_by',
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='reported_delivery_exceptions', to=settings.AUTH_USER_MODEL),
        ),
        migrations.AddField(
            model_name='deliveryexception',
            name='resolved_by',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='resolved_delivery_exceptions', to=settings.AUTH_USER_MODEL),
        ),
        migrations.AddConstraint(
            model_name='deliveryassignmenthistory',
            constraint=models.UniqueConstraint(condition=models.Q(('ended_at__isnull', True)), fields=('delivery',), name='delivery_one_open_assignment'),
        ),
        migrations.AddConstraint(
            model_name='deliveryassignmenthistory',
            constraint=models.CheckConstraint(condition=models.Q(models.Q(('end_reason', ''), ('ended_at__isnull', True)), models.Q(('end_reason__in', ('COMPLETED', 'CANCELLED', 'REASSIGNED', 'RETURNED')), ('ended_at__gte', models.F('assigned_at')), ('ended_at__isnull', False)), _connector='OR'), name='delivery_assignment_end_valid'),
        ),
        migrations.AddIndex(
            model_name='deliveryexception',
            index=models.Index(fields=['resolution_status', '-reported_at', '-id'], name='delivery_exception_queue_idx'),
        ),
        migrations.AddConstraint(
            model_name='deliveryexception',
            constraint=models.UniqueConstraint(condition=models.Q(('resolution_status', 'OPEN')), fields=('delivery',), name='delivery_one_open_exception'),
        ),
        migrations.AddConstraint(
            model_name='deliveryexception',
            constraint=models.CheckConstraint(condition=models.Q(models.Q(('resolution_action__isnull', True), ('resolution_reason', ''), ('resolution_status', 'OPEN'), ('resolved_at__isnull', True), ('resolved_by__isnull', True)), models.Q(('resolution_action__in', ('REDISPATCH', 'RESUME', 'RETURN', 'CANCEL')), ('resolution_action__isnull', False), ('resolution_status', 'RESOLVED'), ('resolved_at__gte', models.F('reported_at')), ('resolved_at__isnull', False), ('resolved_by__isnull', False)), _connector='OR'), name='delivery_exception_resolution_valid'),
        ),
    ]
