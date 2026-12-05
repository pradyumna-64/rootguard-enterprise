"""Real-Time Event Streaming API Router (Sprint F5.9 & F5.11 Server-Sent Events)."""

import asyncio
import json
from typing import Optional
from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db
from app.models.identity import Organization, User
from app.schemas.events import RootGuardEventEnvelope
from app.services.event_publisher import get_event_publisher

router = APIRouter(prefix="/events", tags=["Real-Time Event Streaming"])

KEEPALIVE_INTERVAL_SEC = 15


@router.get(
    "/stream",
    response_class=StreamingResponse,
    status_code=status.HTTP_200_OK,
    summary="Subscribe to Organization Real-Time Operational State Event Stream",
)
async def stream_events(
    organization_id: Optional[str] = Query(None, description="Active Workspace Organization ID"),
    last_event_id: Optional[str] = Header(None, alias="Last-Event-ID"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Server-Sent Events endpoint producing real-time operational state updates."""
    user_org_ids = [str(m.organization_id) for m in current_user.memberships]
    if current_user.is_superuser:
        user_org_ids = [str(org.id) for org in db.query(Organization).all()]

    if not user_org_ids:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User has no workspace organization membership.",
        )

    if not organization_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="organization_id query parameter is required.",
        )

    if str(organization_id) not in user_org_ids:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not authorized for requested organization stream.",
        )

    org_id = str(organization_id)
    publisher = get_event_publisher()
    queue = await publisher.subscribe(org_id)

    async def event_generator():
        try:
            yield ": connected\n\n"
            # 1. Replay events after Last-Event-ID
            if last_event_id:
                replay_list = await publisher.get_replay_events_after(org_id, last_event_id)
                for re_evt in replay_list:
                    stream_id = re_evt.stream_id or str(re_evt.eventId)
                    evt_data = json.dumps(re_evt.model_dump(mode="json"))
                    yield f"id: {stream_id}\nevent: {re_evt.eventType.value}\ndata: {evt_data}\n\n"

            # 2. Main event loop with 15s keepalive ping
            while True:
                try:
                    event: RootGuardEventEnvelope = await asyncio.wait_for(
                        queue.get(), timeout=KEEPALIVE_INTERVAL_SEC
                    )
                    stream_id = event.stream_id or str(event.eventId)
                    evt_data = json.dumps(event.model_dump(mode="json"))
                    yield f"id: {stream_id}\nevent: {event.eventType.value}\ndata: {evt_data}\n\n"
                except asyncio.TimeoutError:
                    yield ":keepalive\n\n"
        except asyncio.CancelledError:
            pass
        finally:
            publisher.unsubscribe(org_id, queue)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
