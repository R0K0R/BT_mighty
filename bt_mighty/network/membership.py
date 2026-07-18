"""Mesh membership bootstrap: gossip presence, converge on a shared roster,
and lock it in once at least 5 peers are visible (5 = everyone plays, 6+ =
5 players + (N-5) observers — the exact observer count is decided later by
BallotManager, see voting.py).

No peer is ever told the "answer" by an authority — every peer accumulates
the same roster from the same flooded announcements and computes identical
results locally.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Dict, List, Optional

from bt_mighty.network.envelope import Envelope
from bt_mighty.network.mesh_peer import MeshPeer

MIN_PEERS = 5


@dataclass
class RosterEntry:
    peer_id: str
    display_name: str


class MembershipManager:
    def __init__(self, mesh_peer: MeshPeer):
        self.mesh = mesh_peer
        self.roster: Dict[str, RosterEntry] = {
            mesh_peer.my_peer_id: RosterEntry(mesh_peer.my_peer_id, mesh_peer.display_name)
        }
        self.locked_peer_ids: Optional[List[str]] = None

        self.on_roster_changed: Optional[Callable[[], None]] = None
        self.on_locked: Optional[Callable[[List[str]], None]] = None
        self.on_error: Optional[Callable[[str], None]] = None

        mesh_peer.register_handler("hello", self._on_hello)
        mesh_peer.register_handler("roster_sync", self._on_roster_sync)
        mesh_peer.register_handler("membership_announce", self._on_announce)
        mesh_peer.register_handler("lock_roster", self._on_lock_roster)
        mesh_peer.on_peer_connected = self._on_peer_connected

    @property
    def peer_count(self) -> int:
        return len(self.roster)

    def can_lock(self) -> bool:
        return len(self.roster) >= MIN_PEERS

    def lock_roster(self) -> None:
        """Any peer may call this once enough people are visible to them —
        there's no host, so whoever clicks first proposes the snapshot and
        everyone else adopts it (see _on_lock_roster)."""
        if not self.can_lock():
            raise ValueError(f"Need at least {MIN_PEERS} peers before locking the roster, have {len(self.roster)}")
        self.mesh.send_new("lock_roster", {"locked_peer_ids": sorted(self.roster.keys())})

    # -- internal --

    def _entry_dict(self, entry: RosterEntry) -> dict:
        return {"peer_id": entry.peer_id, "display_name": entry.display_name}

    def _add_entry(self, peer_id: str, display_name: str) -> bool:
        is_new = peer_id not in self.roster
        self.roster[peer_id] = RosterEntry(peer_id, display_name)
        if is_new and self.on_roster_changed is not None:
            self.on_roster_changed()
        return is_new

    def _on_peer_connected(self, peer_id: str) -> None:
        # 1-hop catch-up: hand the new neighbor our whole roster directly,
        # and re-announce ourselves so the flood reaches into whatever
        # component we've just been bridged into.
        self.mesh._relay.send_direct(
            peer_id, "roster_sync", {"entries": [self._entry_dict(e) for e in self.roster.values()]}
        )
        self.mesh.send_new("membership_announce", {"peer_id": self.mesh.my_peer_id, "display_name": self.mesh.display_name})

    def _on_hello(self, from_peer_id: str, env: Envelope) -> None:
        self._add_entry(env.payload["peer_id"], env.payload["display_name"])

    def _on_roster_sync(self, from_peer_id: str, env: Envelope) -> None:
        for entry in env.payload["entries"]:
            is_new = self._add_entry(entry["peer_id"], entry["display_name"])
            if is_new:
                # Re-inject as a flooded announce so it reaches our *other*
                # neighbors too, not just this one 1-hop link.
                self.mesh.send_new("membership_announce", {"peer_id": entry["peer_id"], "display_name": entry["display_name"]})

    def _on_announce(self, from_peer_id: str, env: Envelope) -> None:
        self._add_entry(env.payload["peer_id"], env.payload["display_name"])

    def _on_lock_roster(self, from_peer_id: str, env: Envelope) -> None:
        locked = env.payload["locked_peer_ids"]
        unknown = [pid for pid in locked if pid not in self.roster]
        if unknown:
            if self.on_error is not None:
                self.on_error(f"lock_roster names peers we've never seen ({unknown}) — check connectivity")
            return
        if len(locked) < MIN_PEERS:
            if self.on_error is not None:
                self.on_error(f"lock_roster proposed only {len(locked)} peers, need at least {MIN_PEERS}")
            return
        self.locked_peer_ids = sorted(locked)
        if self.on_locked is not None:
            self.on_locked(self.locked_peer_ids)
