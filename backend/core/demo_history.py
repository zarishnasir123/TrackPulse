"""Writes several weeks of believable delivery history for demos and for developing the dashboards.

Every account it creates starts with demo_ and cannot sign in. Nothing that exists is changed, apart
from the daily totals: these grow by the demo orders, because all charts read the same totals.
No Kafka events are written, so the analytics consumer can never count a demo order a second time.
"""
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta
from itertools import pairwise
from random import Random

from django.db.models import F
from django.utils import timezone

from accounts.models import RiderProfile, User
from analytics.models import DailyAnalytics
from dispatch.models import DeliveryOffer, DispatchAttempt, DispatchIntervention, DispatchJob, RiderReservation
from orders.models import Delivery, DeliveryAssignmentHistory, DeliveryException, DeliveryStatusHistory, Order
from tracking.geo_distance import GeoDistanceService
from tracking.models import LatestRiderLocation, RiderLocation
from tracking.routing import GraphUnavailable, OutsideServiceArea, RouteNotFound, RoutingService

PREFIX = "demo_"
# Real places in Gujranwala that the road network reaches. Positions: © OpenStreetMap contributors.
PLACES = {
    "Model Town": (32.174270, 74.178840), "Peoples Colony": (32.137610, 74.209000),
    "Civil Lines": (32.174200, 74.191710), "Jinnah Stadium": (32.163560, 74.191130),
    "Gulshan Iqbal Park": (32.189860, 74.177950), "Sheranwala Bagh": (32.156090, 74.189180),
    "Gujranwala Medical College": (32.158290, 74.206320), "DHQ Hospital": (32.168780, 74.192110),
    "Shaheenabad": (32.191480, 74.176710), "GIFT University": (32.204180, 74.192680),
    "Khiali Road": (32.139220, 74.178800), "AIOU Campus": (32.135540, 74.205120),
    "Kashmir Road": (32.145970, 74.205750), "Nowshera Sansi Road": (32.137740, 74.170500),
    "Hafizabad Road": (32.156850, 74.175730), "Samnabad": (32.203100, 74.190100),
}
CUSTOMERS = ("ayesha", "bilal", "daniyal", "fatima", "hira", "maryam", "omar", "sana", "usman", "zainab")
# Name, vehicle, how long this rider needs compared with the road network, and how often an offer is accepted.
RIDERS = (
    ("adeel", "MOTORCYCLE", 1.05, 0.92), ("farhan", "MOTORCYCLE", 0.95, 0.86), ("imran", "CAR", 1.10, 0.78),
    ("kashif", "MOTORCYCLE", 1.25, 0.70), ("noman", "BICYCLE", 1.90, 0.82), ("rizwan", "MOTORCYCLE", 1.00, 0.95),
    ("shahid", "CAR", 1.20, 0.60), ("waqas", "MOTORCYCLE", 1.15, 0.88),
)
PARCELS = ("Documents", "Groceries", "Medicine", "Electronics", "Clothes", "Books", "Bakery box", "Spare parts")
# How many orders come in per hour of the day, compared with each other.
HOURLY_DEMAND = (0, 0, 0, 0, 0, 0, 0, 0, 1, 2, 3, 5, 8, 9, 6, 4, 4, 6, 9, 11, 10, 7, 4, 2)
SEARCH_PAUSE = timedelta(seconds=15)
OFFER_TIME = timedelta(seconds=30)
GPS_INTERVAL = 30


@dataclass(eq=False)
class DemoRider:
    profile: RiderProfile
    pace: float
    agrees: float
    place: str
    free_at: datetime


@dataclass
class Search:
    """One dispatch attempt, with the offer it led to, if any."""

    started_at: datetime
    rider: DemoRider | None = None
    answer: str = ""
    answered_at: datetime | None = None


@dataclass
class Story:
    """Everything that happened to one order. It is complete before anything is written."""

    placed_at: datetime
    pickup: str
    dropoff: str
    outcome: str
    searches: list[Search] = field(default_factory=list)
    retried_at: datetime | None = None
    rider: DemoRider | None = None
    # Status and moment, in order. The first entry is the placed order itself.
    steps: list[tuple[str, datetime]] = field(default_factory=list)

    def at(self, status):
        return next((moment for name, moment in self.steps if name == status), None)

    @property
    def ended_at(self):
        return self.steps[-1][1]


class DemoHistory:
    def __init__(self, *, days, orders_per_day, seed):
        self.days, self.orders_per_day, self.random = days, orders_per_day, Random(seed)
        self.now = timezone.now()
        self.totals = Counter()
        self.roads = {}
        try:
            self.router = RoutingService()
        except GraphUnavailable:
            self.router = None

    def write(self):
        """Create everything and return how many rows of each kind there are. Call it in a transaction."""
        first_day = timezone.localdate(self.now) - timedelta(days=self.days - 1)
        start = timezone.make_aware(datetime.combine(first_day, time.min))
        self.customers = [self._user(name, User.Role.CUSTOMER) for name in CUSTOMERS]
        self.dispatcher = self._user("dispatcher", User.Role.DISPATCHER)
        self.riders = [
            DemoRider(
                RiderProfile.objects.create(user=self._user(f"rider_{name}", User.Role.RIDER), vehicle_type=vehicle),
                pace, agrees, self.random.choice(list(PLACES)), start,
            )
            for name, vehicle, pace, agrees in RIDERS
        ]
        stories = [story for moment in self._order_times(first_day) if (story := self._tell(moment)) is not None]
        stories += [self._waiting_story(minutes) for minutes in (38, 14)]
        self._save(sorted(stories, key=lambda story: story.placed_at))
        return {
            "orders": len(stories),
            "deliveries completed": sum(story.outcome == "DELIVERED" for story in stories),
            "cancelled": sum(story.outcome == "CANCELLED" for story in stories),
            "returned": sum(story.outcome == "RETURNED" for story in stories),
            "escalated and still open": sum(story.outcome == "ESCALATED" for story in stories),
            "GPS samples": self.gps_samples,
        }

    def _user(self, name, role):
        user = User(username=f"{PREFIX}{name}", email=f"{PREFIX}{name}@example.com", role=role)
        user.set_unusable_password()
        user.save()
        return user

    # ---- what happens ------------------------------------------------------------------------------

    def _order_times(self, first_day):
        """Busy lunch times and evenings, busier weekends, and slowly growing demand."""
        moments = []
        for number in range(self.days):
            day = first_day + timedelta(days=number)
            growth = 0.75 + 0.5 * number / self.days
            weekend = 1.3 if day.isoweekday() >= 5 else 1
            count = round(self.orders_per_day * growth * weekend * self.random.uniform(0.8, 1.2))
            for hour in self.random.choices(range(24), weights=HOURLY_DEMAND, k=count):
                moment = time(hour, self.random.randrange(60), self.random.randrange(60))
                moments.append(timezone.make_aware(datetime.combine(day, moment)))
        return sorted(moments)

    def _tell(self, placed_at):
        """Invent one order from beginning to end, or return None if it would not be over yet."""
        pickup, dropoff = self.random.sample(list(PLACES), 2)
        outcome = self.random.choices(("DELIVERED", "IMPATIENT", "CANCELLED", "RETURNED"), weights=(88, 5, 4, 2))[0]
        story = Story(placed_at, pickup, dropoff, outcome, steps=[("PLACED", placed_at)])
        moment = placed_at + self._seconds(1, 3)
        if outcome == "IMPATIENT":
            # Nobody is found, and the customer gives up.
            for _ in range(self.random.randint(2, 6)):
                story.searches.append(Search(moment))
                moment += SEARCH_PAUSE
            story.outcome = "CANCELLED"
            story.steps.append(("CANCELLED", moment + self._seconds(5, 40)))
            return self._if_over(story)

        failures = self.random.choices((0, 1, 2, 4, 8), weights=(76, 12, 6, 3, 3))[0]
        for number in range(failures):
            story.searches.append(Search(moment))
            moment += SEARCH_PAUSE
        if failures == 8:
            # After two minutes the job is escalated, and a dispatcher starts the search again.
            story.retried_at = moment = moment + self._seconds(60, 420)
        while story.rider is None:
            rider = self._nearest_free_rider(pickup, moment, {search.rider for search in story.searches if search.rider})
            if rider is None:
                return None
            answer = "ACCEPTED" if self.random.random() < rider.agrees else self.random.choices(("REJECTED", "EXPIRED"), (3, 2))[0]
            answered_at = moment + (OFFER_TIME if answer == "EXPIRED" else self._seconds(4, 26))
            story.searches.append(Search(moment, rider, answer, answered_at))
            if answer == "ACCEPTED":
                story.rider = rider
            moment = answered_at + self._seconds(1, 3)

        to_pickup, to_dropoff = self._road(story.rider.place, pickup), self._road(pickup, dropoff)
        moment = story.searches[-1].answered_at
        pace = story.rider.pace * self.random.uniform(0.85, 1.3)
        plan = [
            ("ASSIGNED", timedelta()), ("EN_ROUTE_TO_PICKUP", self._seconds(10, 90)),
            ("ARRIVED_AT_PICKUP", timedelta(seconds=to_pickup[1] * pace + 30)), ("PICKED_UP", self._seconds(90, 420)),
            ("IN_TRANSIT", self._seconds(10, 60)), ("ARRIVED_AT_DROPOFF", timedelta(seconds=to_dropoff[1] * pace + 30)),
        ]
        if outcome == "CANCELLED":
            plan = [*plan[:self.random.randint(1, 3)], ("CANCELLED", self._seconds(20, 200))]
        elif outcome == "RETURNED":
            plan += [
                ("DELIVERY_EXCEPTION", self._seconds(240, 600)), ("RETURN_REQUIRED", self._seconds(60, 400)),
                ("RETURNING", self._seconds(20, 90)), ("RETURNED", timedelta(seconds=to_dropoff[1] * pace + 60)),
            ]
        else:
            plan.append(("DELIVERED", self._seconds(60, 240)))
        for status, duration in plan:
            moment += duration
            story.steps.append((status, moment))
        if self._if_over(story) is None:
            return None
        story.rider.free_at = story.ended_at
        if story.at("ARRIVED_AT_PICKUP"):
            story.rider.place = pickup if outcome == "RETURNED" else dropoff
        return story

    def _waiting_story(self, minutes):
        """An escalated order from just now, so that there is something to do in the dispatch queue."""
        placed_at = self.now - timedelta(minutes=minutes)
        pickup, dropoff = self.random.sample(list(PLACES), 2)
        searches = [Search(placed_at + timedelta(seconds=2) + number * SEARCH_PAUSE) for number in range(8)]
        return Story(placed_at, pickup, dropoff, "ESCALATED", searches, steps=[("PLACED", placed_at)])

    def _if_over(self, story):
        return story if story.ended_at < self.now - timedelta(minutes=1) else None

    def _nearest_free_rider(self, pickup, moment, asked):
        free = [rider for rider in self.riders if rider.free_at <= moment and rider not in asked]
        return min(free, default=None, key=lambda rider: self._road(rider.place, pickup)[0] * self.random.uniform(0.6, 1.4))

    def _seconds(self, least, most):
        return timedelta(seconds=self.random.randint(least, most))

    def _road(self, origin, destination):
        """Return kilometres, seconds and the points of the way, along real roads if the road network is there."""
        if (origin, destination) not in self.roads:
            start, end = PLACES[origin], PLACES[destination]
            try:
                if self.router is None or origin == destination:
                    raise RouteNotFound
                route = self.router.route(start, end)
                way = (route.distance_m / 1000, route.duration_seconds, [(y, x) for x, y in route.coordinates])
            except (RouteNotFound, OutsideServiceArea):
                distance = GeoDistanceService.distance_km(start, end) * 1.35
                way = (distance, distance / 25 * 3600, [start, end])
            self.roads[origin, destination] = way
        return self.roads[origin, destination]

    # ---- what is stored ----------------------------------------------------------------------------

    def _save(self, stories):
        gps = {}
        history, attempts, reservations, offers, assignments, retries = [], [], [], [], [], []
        orders, deliveries, jobs = [], [], []
        for story in stories:
            order, delivery = self._save_order(story)
            job = self._save_job(story, delivery)
            orders.append(order)
            deliveries.append(delivery)
            jobs.append(job)
            self._count("total_orders", story.placed_at)
            self._count("cancelled_orders", story.at("CANCELLED"))
            self._count("assigned_deliveries", story.at("ASSIGNED"))
            self._count("completed_deliveries", story.at("DELIVERED"))

            history += self._history(story, order, delivery)
            for number, search in enumerate(story.searches, 1):
                attempts.append(self._attempt(job, number, story, search))
                if search.rider is not None:
                    reservation = self._reservation(job, search)
                    reservations.append(reservation)
                    offers.append(self._offer(reservation, story, search))
            if story.retried_at is not None:
                retries.append(DispatchIntervention(
                    dispatch_job=job, actor=self.dispatcher, reason="Asked more riders to come online.",
                ))
            if story.rider is not None:
                reason = {"DELIVERED": "COMPLETED", "CANCELLED": "CANCELLED", "RETURNED": "RETURNED"}[story.outcome]
                assignments.append(DeliveryAssignmentHistory(
                    delivery=delivery, rider=story.rider.profile, dispatch_job=job, assigned_at=story.at("ASSIGNED"),
                    ended_at=story.ended_at, end_reason=reason,
                ))
                self._drive(story, gps)
            if story.outcome == "RETURNED":
                DeliveryException.objects.create(
                    delivery=delivery, reported_by=story.rider.profile.user, reason_code="CUSTOMER_UNAVAILABLE",
                    description="Nobody opened the door.", status_at_report="ARRIVED_AT_DROPOFF",
                    reported_at=story.at("DELIVERY_EXCEPTION"), resolution_status="RESOLVED", resolution_action="RETURN",
                    resolution_reason="Return the parcel to the sender.", resolved_by=self.dispatcher,
                    resolved_at=story.at("RETURN_REQUIRED"),
                )

        # These columns fill themselves with the current time, so the real moment is written afterwards.
        for model, rows, columns in (
            (Order, orders, ("created_at", "updated_at")), (Delivery, deliveries, ("created_at",)),
            (DispatchJob, jobs, ("created_at", "updated_at")),
        ):
            model.objects.bulk_update(rows, columns, batch_size=200)
        for model, rows in (
            (DeliveryStatusHistory, history), (DispatchAttempt, attempts), (RiderReservation, reservations),
            (DeliveryOffer, offers), (DeliveryAssignmentHistory, assignments),
        ):
            model.objects.bulk_create(rows, batch_size=1000)
        retried = [story.retried_at for story in stories if story.retried_at is not None]
        saved = DispatchIntervention.objects.bulk_create(retries)
        for intervention, moment in zip(saved, retried):
            intervention.created_at = moment
        DispatchIntervention.objects.bulk_update(saved, ["created_at"])
        self._save_gps(gps)
        for (day, column), count in self.totals.items():
            DailyAnalytics.objects.get_or_create(date=day)
            DailyAnalytics.objects.filter(date=day).update(**{column: F(column) + count})

    def _count(self, column, moment):
        if moment is not None:
            self.totals[timezone.localdate(moment), column] += 1

    def _save_order(self, story):
        order = Order(
            customer=self.random.choice(self.customers), description=self.random.choice(PARCELS),
            delivery_instructions=self.random.choice(("", "", "Please call on arrival", "Leave at reception")),
            **_place("pickup", story.pickup), **_place("dropoff", story.dropoff),
        )
        order.save()
        order.created_at = order.updated_at = story.placed_at
        delivery = Delivery.objects.create(
            order=order, status="PLACED" if story.outcome == "ESCALATED" else story.outcome,
            assigned_rider=story.rider.profile if story.rider else None, assigned_at=story.at("ASSIGNED"),
            picked_up_at=story.at("PICKED_UP"), delivered_at=story.at("DELIVERED"),
            cancelled_at=story.at("CANCELLED"), returned_at=story.at("RETURNED"),
        )
        delivery.created_at = story.placed_at
        return order, delivery

    def _save_job(self, story, delivery):
        status = "ASSIGNED" if story.rider else story.outcome
        job = DispatchJob.objects.create(
            delivery=delivery, status=status, attempt_count=len(story.searches),
            deadline_at=(story.retried_at or story.placed_at) + timedelta(minutes=2),
        )
        job.created_at = story.placed_at
        job.updated_at = story.at("ASSIGNED") or story.at("CANCELLED") or story.searches[-1].started_at
        return job

    def _attempt(self, job, number, story, search):
        found = search.rider is not None
        return DispatchAttempt(
            dispatch_job=job, attempt_number=number, started_at=search.started_at,
            completed_at=search.started_at + timedelta(seconds=1),
            outcome="CANDIDATE_READY" if found else "NO_CANDIDATES",
            failure_reason="" if found else "no_routable_candidates",
            search_radius_km=3 if found else 10, candidates_found=self.random.randint(1, 4) if found else 0,
            search_history=[{"radius": radius, "candidates_found": int(found)} for radius in ((3,) if found else (3, 6, 10))],
            selected_rider=search.rider.profile if found else None,
            estimated_pickup_seconds=round(self._road(search.rider.place, story.pickup)[1]) if found else None,
        )

    def _reservation(self, job, search):
        status = {"ACCEPTED": "CONSUMED", "REJECTED": "RELEASED", "EXPIRED": "EXPIRED"}[search.answer]
        return RiderReservation(
            rider=search.rider.profile, dispatch_job=job, status=status, reserved_at=search.started_at,
            expires_at=search.started_at + OFFER_TIME, released_at=search.answered_at,
            release_reason={"REJECTED": "RIDER_REJECTED", "EXPIRED": "OFFER_EXPIRED"}.get(search.answer, ""),
        )

    def _offer(self, reservation, story, search):
        distance, seconds, _ = self._road(search.rider.place, story.pickup)
        return DeliveryOffer(
            reservation=reservation, status=search.answer, pickup_distance_km=round(distance, 3),
            estimated_duration_seconds=round(seconds), offered_at=search.started_at,
            expires_at=search.started_at + OFFER_TIME,
            responded_at=None if search.answer == "EXPIRED" else search.answered_at,
            rejection_reason="Too far away" if search.answer == "REJECTED" else "",
        )

    def _history(self, story, order, delivery):
        customer_steps, dispatcher_steps = ("PLACED", "CANCELLED"), ("RETURN_REQUIRED",)
        places = {
            "ARRIVED_AT_PICKUP": PLACES[story.pickup], "RETURNED": PLACES[story.pickup],
            "ARRIVED_AT_DROPOFF": PLACES[story.dropoff], "DELIVERED": PLACES[story.dropoff],
        }
        previous = None
        for status, moment in story.steps:
            if status in customer_steps:
                source, actor = "CUSTOMER", order.customer
            elif status in dispatcher_steps:
                source, actor = "DISPATCHER", self.dispatcher
            else:
                source, actor = "RIDER", story.rider.profile.user
            latitude, longitude = places.get(status, (None, None))
            yield DeliveryStatusHistory(
                delivery=delivery, previous_status=previous, new_status=status, source=source, actor=actor,
                latitude=latitude, longitude=longitude, created_at=moment,
            )
            previous = status

    def _drive(self, story, gps):
        """Remember a GPS sample every 30 seconds on the way from the pickup to the drop-off."""
        start, end = story.at("PICKED_UP"), story.at("ARRIVED_AT_DROPOFF")
        if start is None or end is None:
            return
        way = self._road(story.pickup, story.dropoff)[2]
        duration = (end - start).total_seconds()
        for elapsed in range(0, int(duration) + 1, GPS_INTERVAL):
            gps[story.rider.profile.pk, start + timedelta(seconds=elapsed)] = _along(way, elapsed / duration)

    def _save_gps(self, gps):
        newest = {}
        rows = []
        for (rider_id, moment), (latitude, longitude) in sorted(gps.items()):
            values = {
                "rider_id": rider_id, "latitude": round(latitude, 6), "longitude": round(longitude, 6),
                "recorded_at": moment, "received_at": moment, "accuracy_meters": float(self.random.randint(4, 18)),
            }
            rows.append(RiderLocation(**values))
            newest[rider_id] = values
        RiderLocation.objects.bulk_create(rows, batch_size=2000)
        LatestRiderLocation.objects.bulk_create(LatestRiderLocation(**values) for values in newest.values())
        for rider_id, values in newest.items():
            RiderProfile.objects.filter(pk=rider_id).update(last_seen_at=values["recorded_at"])
        self.gps_samples = len(rows)


def _place(kind, name):
    latitude, longitude = PLACES[name]
    return {f"{kind}_address": f"{name}, Gujranwala", f"{kind}_latitude": latitude, f"{kind}_longitude": longitude}


def _along(way, part):
    """Return the point after this part of the way, between 0 and 1."""
    lengths = [GeoDistanceService.distance_km(start, end) for start, end in pairwise(way)]
    remaining = sum(lengths) * min(part, 1)
    for (start, end), length in zip(pairwise(way), lengths):
        if length and remaining <= length:
            return tuple(a + (b - a) * remaining / length for a, b in zip(start, end))
        remaining -= length
    return way[-1]
