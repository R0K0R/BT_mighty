"""The one message envelope every mesh payload rides in: membership gossip,
votes, game actions, chat. Transport-agnostic — this module has no socket
imports, it's just the wire-format data shape."""

from __future__ import annotations

from dataclasses import dataclass

# Enough hops for any topology a handful of peers could form (a straight-line
# "path graph" of 8 peers needs 7 hops worst case); generous margin over the
# 6-peer scenarios this project was designed around.
MAX_TTL = 8

# Payload kinds that are flooded to the whole mesh (forwarded by every peer).
FLOODED_KINDS = frozenset({
    "membership_announce",
    "lock_roster",
    "vote_observer",
    "vote_first_bidder",
    "vote_result",
    "deal_result",
    "game_action",
    "resend_request",
    "state_snapshot_request",
    "state_snapshot",
    "chat",
})

# Payload kinds exchanged only with the immediate neighbor on a freshly
# opened link — never flooded further by the recipient.
DIRECT_ONLY_KINDS = frozenset({"hello", "roster_sync"})


@dataclass(frozen=True)
class Envelope:
    origin_peer_id: str
    origin_seq: int
    ttl: int
    payload_kind: str
    payload: dict

    @property
    def msg_id(self):
        return (self.origin_peer_id, self.origin_seq)

    def to_dict(self) -> dict:
        return {
            "origin_peer_id": self.origin_peer_id,
            "origin_seq": self.origin_seq,
            "ttl": self.ttl,
            "payload_kind": self.payload_kind,
            "payload": self.payload,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "Envelope":
        return cls(
            origin_peer_id=d["origin_peer_id"],
            origin_seq=d["origin_seq"],
            ttl=d["ttl"],
            payload_kind=d["payload_kind"],
            payload=d["payload"],
        )

    def with_ttl(self, ttl: int) -> "Envelope":
        return Envelope(self.origin_peer_id, self.origin_seq, ttl, self.payload_kind, self.payload)
