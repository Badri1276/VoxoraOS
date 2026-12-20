"""Shared room, agent-dispatch, and LiveKit SIP participant creation."""

from __future__ import annotations

import inspect


class LiveKitSIPDispatchError(RuntimeError):
    """Failure annotated with whether a SIP request may have reached LiveKit."""

    def __init__(self, phase: str):
        super().__init__(f"LiveKit SIP dispatch failed during {phase} phase")
        self.phase = phase


async def dispatch_sip_participant(
    *,
    livekit_api,
    agent_name: str,
    deployment: str = "",
    room_name: str,
    metadata: str,
    trunk_id: str,
    caller_id: str,
    destination: str,
    participant_identity: str,
    participant_name: str = "Customer",
    participant_metadata: str | None = None,
    wait_until_answered: bool = False,
    before_sip=None,
):
    """Create a room, dispatch its agent, then add one SIP participant.

    The phase on an exception is conservative: once the SIP request starts, the
    caller must treat a lost response as an unknown outcome and must not redial.
    """
    from livekit import api

    phase = "room"
    try:
        await livekit_api.room.create_room(api.CreateRoomRequest(
            name=room_name, empty_timeout=300, max_participants=2,
        ))
        await livekit_api.agent_dispatch.create_dispatch(api.CreateAgentDispatchRequest(
            agent_name=agent_name,
            deployment=deployment,
            room=room_name,
            metadata=metadata,
        ))
        if before_sip is not None:
            result = before_sip()
            if inspect.isawaitable(result):
                await result
        phase = "sip"
        return await livekit_api.sip.create_sip_participant(api.CreateSIPParticipantRequest(
            sip_trunk_id=trunk_id,
            sip_call_to=destination,
            sip_number=caller_id,
            room_name=room_name,
            participant_identity=participant_identity,
            participant_name=participant_name,
            participant_metadata=participant_metadata if participant_metadata is not None else metadata,
            # Keep the dial bounded. Lead-form calls can wait for answer while
            # recovery calls retain their existing fire-and-return behavior.
            ringing_timeout={"seconds": 30},
            wait_until_answered=wait_until_answered,
        ))
    except Exception as exc:
        raise LiveKitSIPDispatchError(phase) from exc
