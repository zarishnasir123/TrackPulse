from .models import Notification

# The first part of the event type tells what a notification is about.
CATEGORIES = {"order": "Orders", "assignment": "Offers", "dispatch": "Dispatch", "delivery": "Deliveries"}


def notifications_for(user, *, unread=None, category=""):
    notifications = Notification.objects.filter(recipient=user).select_related("order__delivery")
    if unread is not None:
        notifications = notifications.filter(read_at__isnull=unread)
    if category:
        notifications = notifications.filter(event_type__startswith=f"{category}.")
    return notifications


def unread_count(user):
    return Notification.objects.filter(recipient=user, read_at__isnull=True).count()


def serialize_notification(notification):
    """Return plain strings only, because the same data also travels through the channel layer."""
    return {
        "id": notification.pk,
        "event_id": str(notification.event_id),
        "event_type": notification.event_type,
        "category": notification.event_type.partition(".")[0],
        "title": notification.title,
        "message": notification.message,
        "order_id": notification.order_id,
        "delivery_id": notification.order.delivery.pk,
        "occurred_at": notification.occurred_at.isoformat(),
        "read_at": notification.read_at.isoformat() if notification.read_at else None,
    }
