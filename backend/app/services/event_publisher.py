"""Event Publisher Service delegating to DistributedEventBroker (Sprint F5.11)."""

import asyncio
from typing import List, Optional
from app.schemas.events import RootGuardEventEnvelope
from app.services.distributed_event_broker import get_distributed_broker


class EventPublisher:
    """Delegates event publishing and SSE subscription to DistributedEventBroker."""

    _instance: Optional["EventPublisher"] = None

    @classmethod
    def get_instance(cls) -> "EventPublisher":
        if cls._instance is None:
            cls._instance = EventPublisher()
        return cls._instance

    async def subscribe(self, org_id: str) -> asyncio.Queue:
        broker = get_distributed_broker()
        return await broker.subscribe(org_id)

    def unsubscribe(self, org_id: str, queue: asyncio.Queue):
        broker = get_distributed_broker()
        broker.unsubscribe(org_id, queue)

    async def publish_event(self, event: RootGuardEventEnvelope) -> str:
        broker = get_distributed_broker()
        return await broker.publish_event(event)

    async def get_replay_events_after(self, org_id: str, last_event_id: str) -> List[RootGuardEventEnvelope]:
        broker = get_distributed_broker()
        return await broker.get_replay_events_after(org_id, last_event_id)


def get_event_publisher() -> EventPublisher:
    return EventPublisher.get_instance()
