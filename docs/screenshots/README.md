# Screenshots

All pictures come from the running system. The dark app pictures follow one real order (#37), driven by the GPS simulator in the rider app. The light app pictures use the demo data from `python manage.py seed_demo_data`.

## Customer

| New order with route and drive time | Order placed, the nearest free rider is asked |
|---|---|
| ![New order](02-customer-new-order.png) | ![Searching for a rider](02b-customer-searching-for-rider.jpg) |
| **Following the rider live** | **Handover code at the door** |
| ![Live tracking](01-hero-live-tracking.jpg) | ![Handover code](04-customer-handover-code.jpg) |
| **Delivered, with the time of every step** | **Overview with the live order** |
| ![Delivered order](05b-customer-order-delivered.jpg) | ![Overview](03-customer-overview.png) |
| **Order details and history** | |
| ![Order details](05-customer-order-details.png) | |

## Rider

| New offer with a 30-second countdown | On the way to the pickup |
|---|---|
| ![Offer](07-rider-offer.png) | ![On the way to the pickup](08-rider-active-delivery.jpg) |
| **Too far from the pickup** | **On the way to the drop-off** |
| ![Too far from the pickup](09-rider-geofence.jpg) | ![On the way to the drop-off](08b-rider-in-transit.jpg) |
| **Too far from the drop-off** | **Delivered, free for the next offer** |
| ![Too far from the drop-off](09b-rider-geofence-destination.jpg) | ![Delivered](10-rider-delivered.png) |
| **Own numbers, on a phone** | |
| ![Performance](12-rider-performance.png) | |

## Dispatcher

| Command center | Live fleet |
|---|---|
| ![Command center](13-dispatch-command-center.png) | ![Live fleet](14-dispatch-live-fleet.jpg) |
| **Every search and offer of a dispatch job** | **Nobody found: the dispatcher decides** |
| ![Job details](15-dispatch-job-details.png) | ![Escalated job](15b-dispatch-escalated-job.png) |
| **Reported problems and decisions** | **Analytics** |
| ![Exceptions](16-dispatch-exceptions.png) | ![Analytics](17-dispatch-analytics.png) |

## Maps

| Map type menu | Standard |
|---|---|
| ![Map type menu](18-map-type-picker.png) | ![Standard map](19-map-standard.png) |
| **Satellite** | **Dark** |
| ![Satellite map](20-map-satellite.png) | ![Dark map](21-map-dark.png) |

## Under the hood

| Kafka topics | Kafka consumer groups |
|---|---|
| ![Kafka topics](23-kafka-ui-topics.png) | ![Kafka consumer groups](24-kafka-ui-consumers.png) |
| **API docs (Swagger)** | |
| ![Swagger](22-swagger.png) | |
