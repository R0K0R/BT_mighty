"""Flooded ballots that decide roles and turn order once the roster is
locked — no vote-counting authority: every peer tallies the same replicated
ballots and reaches the identical result independently.

Two ballots:
1. Observer nomination (skipped entirely if the locked roster is exactly 5
   peers): each peer nominates exactly `num_observers` candidates; the
   candidates with the most nominations become observers (tie-break by
   ascending peer_id).
2. First-bidder: each peer names one of the (now-decided) 5 players; the
   plurality winner is assigned seat 0 (bids/deals first for hand 1). The
   remaining 4 players fill seats 1-3 in ascending peer_id order.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Dict, List, Optional

from bt_mighty.network.envelope import Envelope
from bt_mighty.network.membership import MembershipManager
from bt_mighty.network.mesh_peer import MeshPeer

NUM_PLAYERS = 5


@dataclass
class VoteTally:
    observers: List[str]
    players: List[str]                 # ordered by seat, index == seat number
    seat_for_peer: Dict[str, int]       # only contains the 5 player peer_ids
    first_bidder_peer_id: str


class BallotManager:
    def __init__(self, mesh_peer: MeshPeer, membership: MembershipManager):
        self.mesh = mesh_peer
        self.membership = membership
        self._observer_ballots: Dict[str, List[str]] = {}
        self._first_bidder_ballots: Dict[str, str] = {}
        self.result: Optional[VoteTally] = None
        self.on_result: Optional[Callable[[VoteTally], None]] = None

        mesh_peer.register_handler("vote_observer", self._on_vote_observer)
        mesh_peer.register_handler("vote_first_bidder", self._on_vote_first_bidder)
        mesh_peer.register_handler("vote_result", self._on_vote_result)

    @property
    def locked_peer_ids(self) -> Optional[List[str]]:
        return self.membership.locked_peer_ids

    @property
    def num_observers(self) -> int:
        locked = self.locked_peer_ids
        if locked is None:
            return 0
        return max(0, len(locked) - NUM_PLAYERS)

    def cast_observer_vote(self, nominees: List[str]) -> None:
        expected = self.num_observers
        if len(set(nominees)) != expected:
            raise ValueError(f"Must nominate exactly {expected} distinct candidates, got {nominees}")
        self.mesh.send_new("vote_observer", {"voter_peer_id": self.mesh.my_peer_id, "nominees": list(nominees)})

    def cast_first_bidder_vote(self, candidate_peer_id: str) -> None:
        self.mesh.send_new("vote_first_bidder", {"voter_peer_id": self.mesh.my_peer_id, "candidate": candidate_peer_id})

    # -- internal --

    def _on_vote_observer(self, from_peer_id: str, env: Envelope) -> None:
        self._observer_ballots[env.payload["voter_peer_id"]] = env.payload["nominees"]
        self._maybe_resolve()

    def _on_vote_first_bidder(self, from_peer_id: str, env: Envelope) -> None:
        self._first_bidder_ballots[env.payload["voter_peer_id"]] = env.payload["candidate"]
        self._maybe_resolve()

    def _maybe_resolve(self) -> None:
        if self.result is not None:
            return
        locked = self.locked_peer_ids
        if locked is None:
            return
        if self.num_observers > 0 and len(self._observer_ballots) < len(locked):
            return
        if len(self._first_bidder_ballots) < len(locked):
            return

        tally = self._tally(locked)
        self.result = tally
        self.mesh.send_new("vote_result", {"observers": tally.observers, "seat_for_peer": tally.seat_for_peer})
        if self.on_result is not None:
            self.on_result(tally)

    def _tally(self, locked_peer_ids: List[str]) -> VoteTally:
        num_observers = self.num_observers
        if num_observers > 0:
            counts = {pid: 0 for pid in locked_peer_ids}
            for nominees in self._observer_ballots.values():
                for pid in nominees:
                    if pid in counts:
                        counts[pid] += 1
            ranked = sorted(counts.keys(), key=lambda pid: (-counts[pid], pid))
            observers = sorted(ranked[:num_observers])
        else:
            observers = []

        players = sorted(pid for pid in locked_peer_ids if pid not in observers)

        candidate_counts = {pid: 0 for pid in players}
        for candidate in self._first_bidder_ballots.values():
            if candidate in candidate_counts:
                candidate_counts[candidate] += 1
        ranked_candidates = sorted(candidate_counts.keys(), key=lambda pid: (-candidate_counts[pid], pid))
        first_bidder = ranked_candidates[0]

        ordered_players = [first_bidder] + sorted(p for p in players if p != first_bidder)
        seat_for_peer = {pid: seat for seat, pid in enumerate(ordered_players)}
        return VoteTally(observers=observers, players=ordered_players, seat_for_peer=seat_for_peer, first_bidder_peer_id=first_bidder)

    def _on_vote_result(self, from_peer_id: str, env: Envelope) -> None:
        if self.result is not None:
            return
        seat_for_peer = dict(env.payload["seat_for_peer"])
        observers = list(env.payload["observers"])
        players = sorted(seat_for_peer.keys(), key=lambda pid: seat_for_peer[pid])
        first_bidder = min(seat_for_peer, key=lambda pid: seat_for_peer[pid])
        tally = VoteTally(observers=observers, players=players, seat_for_peer=seat_for_peer, first_bidder_peer_id=first_bidder)
        self.result = tally
        if self.on_result is not None:
            self.on_result(tally)
