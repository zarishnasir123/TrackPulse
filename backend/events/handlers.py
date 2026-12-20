import logging

logger = logging.getLogger(__name__)


def log_order_created(event):
    logger.info("debug_order_created", extra={
        "order_id": event.payload["order_id"], "customer_id": event.payload["customer_id"],
    })


def log_order_cancelled(event):
    logger.info("debug_order_cancelled", extra={
        "order_id": event.payload["order_id"], "customer_id": event.payload["customer_id"],
    })
