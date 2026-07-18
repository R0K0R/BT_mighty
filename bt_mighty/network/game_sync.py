"""GameSync: each peer's local mirror of GameState, kept in sync with every
other peer purely by replaying the same deterministic actions in the same
order — no authority anywhere.

All five action kinds (including the dealer's DealAction) ride one uniform
`game_action` envelope, stamped with a monotonic `step_seq`. A peer only
*originates* a step when it believes it's the current actor; it validates
locally first (so an illegal attempt is never even broadcast), then floods
it and applies it via the exact same path a remote peer's action would go
through — there is only one code path for state mutation, whether the actor
was local or remote.

Turn-based causality means a peer can't construct step N+1 before it has
applied step N (validate_and_apply enforces whose turn it is), but a
topologically distant *third* peer can still see N+1's flood copy arrive
before N's (different originators, different hop distances) — so a small
out-of-order buffer is real, not paranoia. A step that never arrives
(instead of merely arriving late) is handled by a resend_request; a peer
that's been disconnected far longer than that can bridge gets a full
state_snapshot instead of a backlog replay.
"""

from __future__ import annotations

import time
from typing import Callable, Dict, Optional

from bt_mighty import game
from bt_mighty.game import GameState
from bt_mighty.network.envelope import Envelope
from bt_mighty.network.mesh_peer import MeshPeer

RESEND_TIMEOUT_SECONDS = 3.0


class GameSync:
    def __init__(self, mesh_peer: MeshPeer, seat_for_peer: Dict[str, int]):
        self.mesh = mesh_peer
        self.seat_for_peer = dict(seat_for_peer)  # only the 5 PLAYER peer_ids — never the observer(s)
        self.peer_for_seat = {seat: pid for pid, seat in self.seat_for_peer.items()}

        self.state: Optional[GameState] = None
        self._next_expected_step = 0
        self._pending: Dict[int, Envelope] = {}
        self._applied_log: Dict[int, Envelope] = {}
        self._resend_deadlines: Dict[int, float] = {}

        self.on_state_changed: Optional[Callable[[GameState], None]] = None

        mesh_peer.register_handler("game_action", self._on_game_action)
        mesh_peer.register_handler("resend_request", self._on_resend_request)
        mesh_peer.register_handler("state_snapshot_request", self._on_snapshot_request)
        mesh_peer.register_handler("state_snapshot", self._on_snapshot)

    @property
    def my_seat(self) -> Optional[int]:
        """None for an observer — they hold no seat and can never propose an action."""
        return self.seat_for_peer.get(self.mesh.my_peer_id)

    def start_new_game(self, player_names_by_seat) -> None:
        """Every peer calls this independently with the identical
        `player_names_by_seat` derived from the converged vote tally — no
        broadcast needed for this bootstrap step since the input is already
        replicated (see voting.py's VoteTally)."""
        self.state = GameState.new_game(player_names_by_seat)
        self._next_expected_step = 0
        self._pending.clear()
        self._applied_log.clear()
        self._resend_deadlines.clear()
        if self.on_state_changed is not None:
            self.on_state_changed(self.state)

    def propose_action(self, action) -> None:
        """Call when the GUI believes it's this peer's turn. Raises
        game.ActionError immediately (nothing sent) if it isn't actually
        legal — illegal attempts never reach the wire."""
        if self.state is None:
            raise RuntimeError("Game has not started yet")
        seat = self.my_seat
        if seat is None:
            raise RuntimeError("Observers cannot propose game actions")
        game.validate_and_apply(self.state, seat, action)  # fail-fast check only; result discarded
        step_seq = self._next_expected_step
        self.mesh.send_new("game_action", {"step_seq": step_seq, "action": game.encode_action(action)})

    def check_timeouts(self) -> None:
        """Call periodically (e.g. once per GUI poll tick) to escalate any
        buffered gap that's been open too long into a flooded resend_request."""
        now = time.time()
        for step, deadline in list(self._resend_deadlines.items()):
            if now >= deadline:
                self.mesh.send_new("resend_request", {"want_step_seq": step})
                self._resend_deadlines[step] = now + RESEND_TIMEOUT_SECONDS

    def request_snapshot(self) -> None:
        """Call after reconnecting following an extended outage, instead of
        waiting for the (much smaller) reorder buffer to bridge the gap."""
        self.mesh.send_new("state_snapshot_request", {})

    # -- internal --

    def _on_game_action(self, from_peer_id: str, env: Envelope) -> None:
        step = env.payload["step_seq"]
        if self.state is None:
            return  # game hasn't started locally yet; nothing to apply against
        if step < self._next_expected_step:
            return  # stale duplicate flood copy
        if step > self._next_expected_step:
            self._pending[step] = env
            # The gap we're actually blocked on is _next_expected_step, not the
            # (already-in-hand) step that arrived early — that's what a
            # resend_request must ask for.
            self._resend_deadlines.setdefault(self._next_expected_step, time.time() + RESEND_TIMEOUT_SECONDS)
            return
        self._apply_step(env)
        while self._next_expected_step in self._pending:
            self._apply_step(self._pending.pop(self._next_expected_step))

    def _apply_step(self, env: Envelope) -> None:
        step = env.payload["step_seq"]
        action = game.decode_action(env.payload["action"])
        seat = self.seat_for_peer.get(env.origin_peer_id)
        if seat is None:
            return  # an observer (or unknown peer) cannot originate a game action — structurally dropped
        try:
            new_state = game.validate_and_apply(self.state, seat, action)
        except game.ActionError:
            return  # illegal for the current state — drop rather than raise
        self.state = new_state
        self._applied_log[step] = env
        self._resend_deadlines.pop(step, None)
        self._next_expected_step += 1
        if self.on_state_changed is not None:
            self.on_state_changed(self.state)

    def _on_resend_request(self, from_peer_id: str, env: Envelope) -> None:
        want = env.payload["want_step_seq"]
        original = self._applied_log.get(want)
        if original is not None:
            self.mesh.send_new("game_action", original.payload)

    def _on_snapshot_request(self, from_peer_id: str, env: Envelope) -> None:
        if self.state is None:
            return
        self.mesh.send_new("state_snapshot", {"step_seq": self._next_expected_step, "state": self.state.to_dict()})

    def _on_snapshot(self, from_peer_id: str, env: Envelope) -> None:
        incoming_step = env.payload["step_seq"]
        if self.state is not None and incoming_step <= self._next_expected_step:
            return  # not newer than what we already have — ignore
        self.state = GameState.from_dict(env.payload["state"])
        self._next_expected_step = incoming_step
        self._pending.clear()
        self._resend_deadlines.clear()
        if self.on_state_changed is not None:
            self.on_state_changed(self.state)
