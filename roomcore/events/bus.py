"""Small synchronous publish/subscribe event bus."""

from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Mapping

EventHandler = Callable[["Event"], None]


@dataclass(frozen=True)
class Event:
    """An event name and an optional read-only-by-convention payload."""

    name: str
    payload: Mapping[str, Any] = field(default_factory=dict)


class EventBus:
    """Deliver events synchronously to subscribers in registration order."""

    def __init__(self) -> None:
        self._handlers: Dict[str, List[EventHandler]] = {}

    def subscribe(self, event_name: str, handler: EventHandler) -> Callable[[], None]:
        """Register *handler* for *event_name* and return an unsubscribe callable."""
        handlers = self._handlers.setdefault(event_name, [])
        handlers.append(handler)

        def unsubscribe() -> None:
            try:
                handlers.remove(handler)
            except ValueError:
                pass

        return unsubscribe

    def publish(self, event: Event) -> None:
        """Notify a snapshot of subscribers for *event.name*."""
        for handler in tuple(self._handlers.get(event.name, ())):
            handler(event)
