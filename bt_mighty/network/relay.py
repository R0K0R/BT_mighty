"""Flood/relay mesh core: dedup + forward. Transport-agnostic — RelayNode
knows nothing about Bluetooth, TCP, membership, votes, or game state; it just
moves Envelopes between whatever "links" (objects with a `.send(envelope)`
method) it's been given, and hands new ones to a single dispatch callback.
"""

from __future__ import annotations

import itertools
from collections import deque
from typing import Callable, Dict, Protocol

from bt_mighty.network.envelope import DIRECT_ONLY_KINDS, MAX_TTL, Envelope


class Link(Protocol):
    def send(self, envelope: Envelope) -> None: ...


class SeenCache:
    """Bounded FIFO dedup set for (origin_peer_id, origin_seq) message IDs."""

    def __init__(self, capacity: int = 4096):
        self._capacity = capacity
        self._seen: set = set()
        self._order: deque = deque()

    def seen(self, msg_id) -> bool:
        return msg_id in self._seen

    def mark(self, msg_id) -> None:
        if msg_id in self._seen:
            return
        self._seen.add(msg_id)
        self._order.append(msg_id)
        while len(self._order) > self._capacity:
            oldest = self._order.popleft()
            self._seen.discard(oldest)

    def __len__(self) -> int:
        return len(self._seen)


class RelayNode:
    """One peer's view of the mesh: its direct links, its own outgoing
    sequence counter, and the flood/dedup/forward algorithm.

    `on_deliver(from_peer_id, envelope)` is called for every envelope that's
    new to this node — including ones this node itself originated (from_peer_id
    == my_peer_id in that case), so there's exactly one code path whether a
    message came from the network or from the local player.
    """

    def __init__(self, my_peer_id: str, on_deliver: Callable[[str, Envelope], None], seen_capacity: int = 4096):
        self.my_peer_id = my_peer_id
        self._on_deliver = on_deliver
        self._links: Dict[str, Link] = {}
        self._seen = SeenCache(capacity=seen_capacity)
        self._seq_counter = itertools.count()

    @property
    def neighbor_peer_ids(self):
        return list(self._links.keys())

    def add_link(self, neighbor_peer_id: str, link: Link) -> None:
        self._links[neighbor_peer_id] = link

    def remove_link(self, neighbor_peer_id: str) -> None:
        self._links.pop(neighbor_peer_id, None)

    def send_new(self, payload_kind: str, payload: dict, ttl: int = MAX_TTL) -> Envelope:
        """Originate a new flooded message: send to every direct neighbor and
        deliver to ourselves via the same path everyone else uses."""
        env = Envelope(self.my_peer_id, next(self._seq_counter), ttl, payload_kind, payload)
        self._seen.mark(env.msg_id)
        for link in self._links.values():
            link.send(env)
        self._on_deliver(self.my_peer_id, env)
        return env

    def send_direct(self, neighbor_peer_id: str, payload_kind: str, payload: dict) -> Envelope:
        """1-hop-only message (hello / roster_sync) to one specific neighbor.
        Never forwarded further by the recipient, never deduped globally."""
        env = Envelope(self.my_peer_id, next(self._seq_counter), 1, payload_kind, payload)
        link = self._links.get(neighbor_peer_id)
        if link is not None:
            link.send(env)
        return env

    def on_receive(self, from_neighbor_peer_id: str, env: Envelope) -> None:
        """Called by a PeerLink's reader thread (via the main-thread event
        queue — see gui/event_queue.py) whenever a message arrives on a link."""
        if env.payload_kind in DIRECT_ONLY_KINDS:
            self._on_deliver(from_neighbor_peer_id, env)
            return

        if self._seen.seen(env.msg_id):
            return
        self._seen.mark(env.msg_id)
        self._on_deliver(from_neighbor_peer_id, env)

        if env.ttl > 0:
            forwarded = env.with_ttl(env.ttl - 1)
            for peer_id, link in self._links.items():
                if peer_id != from_neighbor_peer_id:
                    link.send(forwarded)
