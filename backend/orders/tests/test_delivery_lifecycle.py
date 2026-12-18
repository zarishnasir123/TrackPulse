from itertools import product

from django.test import SimpleTestCase

from orders.lifecycle import DeliveryStatus, InvalidDeliveryTransition, validate_transition


EXECUTION_PATH = (
    "ASSIGNED",
    "EN_ROUTE_TO_PICKUP",
    "ARRIVED_AT_PICKUP",
    "PICKED_UP",
    "IN_TRANSIT",
    "ARRIVED_AT_DROPOFF",
    "DELIVERED",
)


class DeliveryLifecycleTests(SimpleTestCase):
    def test_each_adjacent_execution_transition_is_allowed(self):
        for current, new in zip(EXECUTION_PATH, EXECUTION_PATH[1:]):
            with self.subTest(current=current, new=new):
                validate_transition(current, new)

    def test_other_transitions_are_rejected(self):
        allowed = set(zip(EXECUTION_PATH, EXECUTION_PATH[1:]))
        for current, new in product(DeliveryStatus.values, repeat=2):
            if (current, new) in allowed:
                continue
            with self.subTest(current=current, new=new):
                with self.assertRaises(InvalidDeliveryTransition):
                    validate_transition(current, new)

    def test_invalid_transition_identifies_the_requested_states(self):
        with self.assertRaises(InvalidDeliveryTransition) as caught:
            validate_transition(DeliveryStatus.ASSIGNED, "UNKNOWN")

        self.assertEqual(caught.exception.current_status, DeliveryStatus.ASSIGNED)
        self.assertEqual(caught.exception.new_status, "UNKNOWN")
