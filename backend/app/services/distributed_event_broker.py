"""Distributed Redis Streams & Pub/Sub Event Broker for Multi-Instance SSE Streaming."""

import asyncio
import json
import logging
import time
from typing import Any, Dict, List, Optional, Set
from uuid import UUID

from app.core.config import settings
from app.schemas.events import RootGuardEventEnvelope, RootGuardEventType

try:
    import redis.asyncio as aioredis
except ImportError:
    aioredis = None

logger = logging.getLogger(__name__)


class DistributedEventBroker:
    """Manages Redis Streams for persistent replay and Redis Pub/Sub for multi-instance SSE fan-out."""

    def __init__(self):
        self.redis_url = getattr(settings, "REDIS_URL", "redis://localhost:6379/0")
        self._local_subscribers: Dict[str, Set[asyncio.Queue]] = {}
        self._local_replay_buffer: Dict[str, List[RootGuardEventEnvelope]] = {}
        self._redis_client: Optional[Any] = None
        self._seq_counter: int = 0

    async def _get_redis(self) -> Optional[Any]:
        if aioredis is None:
            return None
        if self._redis_client is None:
            try:
                client = aioredis.from_url(self.redis_url, decode_responses=True)
                await client.ping()
                self._redis_client = client
            except Exception:
                self._redis_client = None
        return self._redis_client

    async def publish_event(self, event: RootGuardEventEnvelope) -> str:
        """Publish event via Redis Streams (replay) and Redis Pub/Sub (fan-out) with local fallback."""
        org_id = event.organizationId or "org-enterprise-default"
        stream_key = f"rootguard:events:stream:{org_id}"
        channel_key = f"rootguard:events:channel:{org_id}"

        redis = await self._get_redis()
        if redis:
            try:
                event_json = json.dumps(event.model_dump(mode="json"))
                entry_id = await redis.xadd(
                    stream_key,
                    fields={"eventId": str(event.eventId), "payload": event_json},
                    maxlen=1000,
                    approximate=True,
                )
                str_entry_id = str(entry_id)
                event_with_stream = event.model_copy(update={"stream_id": str_entry_id})
                pub_payload = json.dumps(event_with_stream.model_dump(mode="json"))
                await redis.publish(channel_key, pub_payload)
                return str_entry_id
            except Exception as e:
                logger.warning(f"Redis publish failed, falling back to local memory: {str(e)}")

        # Fallback to Local In-Memory Queue & Replay Buffer
        self._seq_counter += 1
        entry_id = f"{int(time.time() * 1000)}-{self._seq_counter}"
        event_with_stream = event.model_copy(update={"stream_id": entry_id})

        if org_id not in self._local_replay_buffer:
            self._local_replay_buffer[org_id] = []
        self._local_replay_buffer[org_id].append(event_with_stream)
        if len(self._local_replay_buffer[org_id]) > 100:
            self._local_replay_buffer[org_id].pop(0)

        if org_id in self._local_subscribers:
            for q in list(self._local_subscribers[org_id]):
                try:
                    q.put_nowait(event_with_stream)
                except asyncio.QueueFull:
                    pass

        return entry_id

    async def subscribe(self, organization_id: str) -> asyncio.Queue:
        """Subscribe to organization real-time event channel."""
        queue: asyncio.Queue[RootGuardEventEnvelope] = asyncio.Queue()
        if organization_id not in self._local_subscribers:
            self._local_subscribers[organization_id] = set()
        self._local_subscribers[organization_id].add(queue)

        redis = await self._get_redis()
        if redis:
            asyncio.create_task(self._listen_redis_pubsub(organization_id, queue))

        return queue

    def unsubscribe(self, organization_id: str, queue: asyncio.Queue) -> None:
        """Unsubscribe SSE client queue."""
        if organization_id in self._local_subscribers:
            self._local_subscribers[organization_id].discard(queue)

    async def _listen_redis_pubsub(self, organization_id: str, queue: asyncio.Queue) -> None:
        """Background listener subscribing to Redis Pub/Sub channel for organization."""
        try:
            redis = await self._get_redis()
            if not redis:
                return
            pubsub = redis.pubsub()
            channel_key = f"rootguard:events:channel:{organization_id}"
            await pubsub.subscribe(channel_key)

            async for message in pubsub.listen():
                if message and message.get("type") == "message":
                    data_str = message.get("data")
                    if data_str:
                        try:
                            data_dict = json.loads(data_str)
                            evt = RootGuardEventEnvelope.model_validate(data_dict)
                            await queue.put(evt)
                        except Exception:
                            pass
        except Exception:
            pass

    async def get_replay_events_after(
        self, organization_id: str, last_event_id: str
    ) -> List[RootGuardEventEnvelope]:
        """Fetch historical events published strictly after Last-Event-ID (Redis Stream ID cursor)."""
        redis = await self._get_redis()
        if redis:
            try:
                stream_key = f"rootguard:events:stream:{organization_id}"
                min_id = f"({last_event_id}" if last_event_id and last_event_id != "-" else "-"
                entries = await redis.xrange(stream_key, min=min_id, max="+")
                replayed: List[RootGuardEventEnvelope] = []
                for entry_id, fields in entries:
                    evt_json = fields.get("payload")
                    if evt_json:
                        evt = RootGuardEventEnvelope.model_validate(json.loads(evt_json))
                        evt = evt.model_copy(update={"stream_id": str(entry_id)})
                        replayed.append(evt)
                return replayed
            except Exception:
                try:
                    entries = await redis.xrange(stream_key, min="-", max="+")
                    replayed = []
                    found_last = False
                    for entry_id, fields in entries:
                        evt_id = fields.get("eventId")
                        evt_json = fields.get("payload")
                        if found_last and evt_json:
                            evt = RootGuardEventEnvelope.model_validate(json.loads(evt_json))
                            evt = evt.model_copy(update={"stream_id": str(entry_id)})
                            replayed.append(evt)
                        if str(entry_id) == last_event_id or evt_id == last_event_id:
                            found_last = True
                    return replayed
                except Exception:
                    pass

        # Fallback to Local In-Memory Replay Buffer
        local_buf = self._local_replay_buffer.get(organization_id, [])
        found_idx = -1
        for idx, evt in enumerate(local_buf):
            if evt.stream_id == last_event_id or str(evt.eventId) == last_event_id:
                found_idx = idx
                break

        if found_idx != -1 and found_idx < len(local_buf) - 1:
            return local_buf[found_idx + 1 :]
        elif found_idx == -1 and (last_event_id is None or last_event_id == "-"):
            return local_buf
        return []


_broker_instance: Optional[DistributedEventBroker] = None


def get_distributed_broker() -> DistributedEventBroker:
    global _broker_instance
    if _broker_instance is None:
        _broker_instance = DistributedEventBroker()
    return _broker_instance
