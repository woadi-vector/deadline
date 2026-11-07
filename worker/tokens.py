"""Token minting for the two-room anonymous call.

Isolation rests on token grants (JWT-signed, unforgeable), not on caller-controlled
publisher permissions:

  - Ingest room:  callers  canPublish=true,  canSubscribe=false  (they publish their mic
                  but cannot subscribe to anything — so a modified caller cannot reach
                  the partner's raw track even if the partner loosens publication).
                  Worker:   canSubscribe=true  (the only subscriber to source tracks).

  - Playout room: callers  canSubscribe=true, canPublish=false (they hear only the
                  worker's cleaned tracks and cannot inject fake audio).
                  Worker:   canPublish=true    (publishes the cleaned tracks).

See .kiro/specs/anonymous-call/design.md section 3.
"""
from datetime import timedelta

from livekit import api

DEFAULT_TTL = timedelta(hours=2)


def _mint(api_key: str, api_secret: str, identity: str, name: str, ttl: timedelta, grants: api.VideoGrants) -> str:
    return (
        api.AccessToken(api_key, api_secret)
        .with_identity(identity)
        .with_name(name)
        .with_ttl(ttl)
        .with_grants(grants)
        .to_jwt()
    )


def caller_ingest_token(api_key, api_secret, *, room, identity, name, ttl=DEFAULT_TTL) -> str:
    return _mint(
        api_key, api_secret, identity, name, ttl,
        api.VideoGrants(room=room, room_join=True, can_publish=True, can_subscribe=False, can_publish_data=False),
    )


def caller_playout_token(api_key, api_secret, *, room, identity, name, ttl=DEFAULT_TTL) -> str:
    return _mint(
        api_key, api_secret, identity, name, ttl,
        api.VideoGrants(room=room, room_join=True, can_publish=False, can_subscribe=True, can_publish_data=False),
    )


def worker_ingest_token(api_key, api_secret, *, room, identity="relay", ttl=DEFAULT_TTL) -> str:
    return _mint(
        api_key, api_secret, identity, "relay", ttl,
        api.VideoGrants(room=room, room_join=True, can_publish=False, can_subscribe=True, can_publish_data=False),
    )


def worker_playout_token(api_key, api_secret, *, room, identity="relay", ttl=DEFAULT_TTL) -> str:
    # can_publish_data is only for the operator liveness heartbeat (no audio/content).
    # Callers' tokens keep can_publish_data=False.
    return _mint(
        api_key, api_secret, identity, "relay", ttl,
        api.VideoGrants(room=room, room_join=True, can_publish=True, can_subscribe=False, can_publish_data=True),
    )
