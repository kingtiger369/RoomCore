import unittest

from roomcore.events.bus import Event, EventBus


class EventBusTests(unittest.TestCase):
    def test_subscribers_receive_events_in_registration_order(self) -> None:
        bus = EventBus()
        received = []
        bus.subscribe("mode.activated", lambda event: received.append(("first", event)))
        bus.subscribe("other", lambda event: received.append(("other", event)))
        bus.subscribe("mode.activated", lambda event: received.append(("second", event)))
        event = Event("mode.activated", {"mode": "sleep"})

        bus.publish(event)

        self.assertEqual([label for label, _ in received], ["first", "second"])
        self.assertIs(received[0][1], event)
        self.assertEqual(event.payload["mode"], "sleep")

    def test_unsubscribe_is_idempotent_and_stops_delivery(self) -> None:
        bus = EventBus()
        received = []
        unsubscribe = bus.subscribe("ping", received.append)

        bus.publish(Event("ping"))
        unsubscribe()
        unsubscribe()
        bus.publish(Event("ping"))

        self.assertEqual(len(received), 1)

    def test_event_payload_defaults_to_empty_mapping(self) -> None:
        event = Event("ping")

        self.assertEqual(event.payload, {})


if __name__ == "__main__":
    unittest.main()
