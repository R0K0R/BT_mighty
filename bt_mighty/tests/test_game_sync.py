import unittest

from bt_mighty import game
from bt_mighty.cards import full_deck, deal_from
from bt_mighty.game import BidAction, DealAction, GameState, Phase
from bt_mighty.network.envelope import Envelope
from bt_mighty.network.game_sync import GameSync
from bt_mighty.network.mesh_peer import MeshPeer
from bt_mighty.tests.mesh_test_utils import build_tcp_mesh, full_mesh_adjacency, poll_until, shutdown_all


PEER_IDS = [f"p{i}" for i in range(5)]
SEAT_FOR_PEER = {pid: i for i, pid in enumerate(PEER_IDS)}
PLAYER_NAMES = [f"Player-{i}" for i in range(5)]


def build_synced_mesh():
    peers = build_tcp_mesh(PEER_IDS, full_mesh_adjacency(PEER_IDS))
    ok = poll_until(peers.values(), lambda: all(len(p.known_peer_ids) == 4 for p in peers.values()))
    assert ok, "mesh handshake never completed"
    syncs = {pid: GameSync(peers[pid], SEAT_FOR_PEER) for pid in PEER_IDS}
    for s in syncs.values():
        s.start_new_game(PLAYER_NAMES)
    return peers, syncs


class TestGameSyncPropagation(unittest.TestCase):
    def setUp(self):
        self.peers, self.syncs = build_synced_mesh()
        self.addCleanup(shutdown_all, self.peers)

    def test_deal_propagates_to_all_peers(self):
        dealer_pid = PEER_IDS[0]
        hands, kitty = deal_from(full_deck())
        self.syncs[dealer_pid].propose_action(DealAction(hands=hands, kitty=kitty))

        ok = poll_until(self.peers.values(), lambda: all(s.state.phase == Phase.BIDDING for s in self.syncs.values()))
        self.assertTrue(ok, "deal never converged across all peers")
        for pid in PEER_IDS:
            self.assertEqual(len(self.syncs[pid].state.players[SEAT_FOR_PEER[pid]].hand), 10)

    def test_bidding_round_converges_identically(self):
        dealer_pid = PEER_IDS[0]
        hands, kitty = deal_from(full_deck())
        self.syncs[dealer_pid].propose_action(DealAction(hands=hands, kitty=kitty))
        poll_until(self.peers.values(), lambda: all(s.state.phase == Phase.BIDDING for s in self.syncs.values()))

        # Seat 0 bids, everyone else passes, driven by whoever's turn it locally appears to be.
        bidder_pid = PEER_IDS[0]
        self.syncs[bidder_pid].propose_action(BidAction(number=14, trump=None))
        poll_until(self.peers.values(), lambda: all(s.state.current_bidder_seat == 1 for s in self.syncs.values()))

        for seat in (1, 2, 3, 4):
            actor_pid = PEER_IDS[seat]
            self.syncs[actor_pid].propose_action(BidAction(is_pass=True))
            poll_until(self.peers.values(), lambda seat=seat: all(
                s.state.phase != Phase.BIDDING or s.state.current_bidder_seat != seat for s in self.syncs.values()
            ))

        ok = poll_until(self.peers.values(), lambda: all(s.state.phase == Phase.KITTY_EXCHANGE for s in self.syncs.values()))
        self.assertTrue(ok, "bidding never resolved everywhere")
        for pid in PEER_IDS:
            s = self.syncs[pid].state
            self.assertEqual(s.declarer_seat, 0)
            self.assertEqual(s.final_bid.number, 14)

        # All 5 mirrors should be bit-identical.
        reference = self.syncs[PEER_IDS[0]].state.to_dict()
        for pid in PEER_IDS[1:]:
            self.assertEqual(self.syncs[pid].state.to_dict(), reference)

    def test_illegal_local_action_never_sent(self):
        # Nobody has dealt yet, so any bid is illegal (wrong phase) — should
        # raise locally without touching the network at all.
        with self.assertRaises(game.ActionError):
            self.syncs[PEER_IDS[1]].propose_action(BidAction(number=13, trump=None))
        # Confirm no step advanced anywhere.
        for s in self.syncs.values():
            self.assertEqual(s._next_expected_step, 0)


class TestGameSyncReorderBuffer(unittest.TestCase):
    """Exercises the out-of-order buffer directly (no real mesh needed) to
    prove a peer that sees step N+1 before step N still ends up correct."""

    def setUp(self):
        mesh = MeshPeer("solo", "Solo")
        self.addCleanup(mesh.shutdown)
        self.sync = GameSync(mesh, SEAT_FOR_PEER)
        self.sync.start_new_game(PLAYER_NAMES)

    def _action_envelope(self, step_seq, origin_pid, action):
        return Envelope(origin_pid, step_seq, ttl=4, payload_kind="game_action",
                         payload={"step_seq": step_seq, "action": game.encode_action(action)})

    def test_step_arriving_early_is_buffered_then_applied_in_order(self):
        hands, kitty = deal_from(full_deck())
        deal_env = self._action_envelope(0, "p0", DealAction(hands=hands, kitty=kitty))
        bid_env = self._action_envelope(1, "p0", BidAction(number=14, trump=None))

        # Step 1 arrives before step 0 (a topologically-distant third peer scenario).
        self.sync._on_game_action("p0", bid_env)
        self.assertEqual(self.sync.state.phase, Phase.DEALING)  # unchanged — step 0 hasn't landed yet
        self.assertEqual(self.sync._next_expected_step, 0)
        self.assertIn(1, self.sync._pending)

        # Now step 0 arrives; both should apply, draining the buffer.
        self.sync._on_game_action("p0", deal_env)
        self.assertEqual(self.sync._next_expected_step, 2)
        self.assertEqual(self.sync.state.phase, Phase.BIDDING)
        self.assertEqual(self.sync.state.bids[-1].number, 14)
        self.assertEqual(self.sync.state.current_bidder_seat, 1)
        self.assertEqual(self.sync._pending, {})

    def test_duplicate_step_is_dropped_silently(self):
        hands, kitty = deal_from(full_deck())
        deal_env = self._action_envelope(0, "p0", DealAction(hands=hands, kitty=kitty))
        self.sync._on_game_action("p0", deal_env)
        self.assertEqual(self.sync._next_expected_step, 1)
        self.sync._on_game_action("p0", deal_env)  # duplicate flood copy of the same step
        self.assertEqual(self.sync._next_expected_step, 1)  # unchanged


SEAT_FOR_PEER_KEEPER_VICTIM = {"keeper": 0, "victim": 1, "d2": 2, "d3": 3, "d4": 4}


class TestGameSyncResendOverRealMesh(unittest.TestCase):
    """Engineers a genuine 'this peer never received step 0' gap on a real,
    live TCP-loopback mesh link by dropping step 0 at victim's own handler
    dispatch (a real, deterministic loss — not a race against the live
    flood, which a fully-connected peer would otherwise just receive
    naturally), then verifies resend_request/response round-trips for real.
    """

    def setUp(self):
        self.peers = build_tcp_mesh(["keeper", "victim"], full_mesh_adjacency(["keeper", "victim"]))
        self.addCleanup(shutdown_all, self.peers)
        self.keeper_sync = GameSync(self.peers["keeper"], SEAT_FOR_PEER_KEEPER_VICTIM)
        self.victim_sync = GameSync(self.peers["victim"], SEAT_FOR_PEER_KEEPER_VICTIM)
        self.keeper_sync.start_new_game(PLAYER_NAMES)
        self.victim_sync.start_new_game(PLAYER_NAMES)
        ok = poll_until(self.peers.values(), lambda: all(len(p.known_peer_ids) == 1 for p in self.peers.values()))
        self.assertTrue(ok, "keeper/victim mesh handshake never completed")

    def test_resend_request_recovers_a_missing_step(self):
        hands, kitty = deal_from(full_deck())
        deal_action = DealAction(hands=hands, kitty=kitty)
        bid_action = BidAction(number=14, trump=None)

        # Deterministically drop step 0 for victim only: swap out its real
        # game_action handler for one that just records it saw the message,
        # while keeper's deal is in flight, so victim's RelayNode still
        # dedups/forwards normally (as it would on real hardware) but
        # GameSync itself never processes it. We wait for confirmation that
        # victim's dispatch actually fired before moving on — keeper's own
        # state reaching BIDDING is *not* such a signal, since that happens
        # via synchronous self-delivery and says nothing about whether the
        # message has crossed the wire to victim yet.
        dropped_steps = []
        self.peers["victim"].register_handler("game_action", lambda src, env: dropped_steps.append(env.payload["step_seq"]))
        self.keeper_sync.propose_action(deal_action)
        ok = poll_until(self.peers.values(), lambda: 0 in dropped_steps)
        self.assertTrue(ok, "victim never even attempted to process step 0")
        self.assertEqual(self.victim_sync._next_expected_step, 0)  # confirmed dropped, not just delayed

        # Restore the real handler before the next step, so victim sees step
        # 1 arrive (out of order — it's still missing step 0) and buffers it.
        self.peers["victim"].register_handler("game_action", self.victim_sync._on_game_action)
        self.keeper_sync.propose_action(bid_action)
        ok = poll_until(self.peers.values(), lambda: 1 in self.victim_sync._pending)
        self.assertTrue(ok, "step 1 never arrived/buffered on victim")
        self.assertEqual(self.victim_sync._next_expected_step, 0)
        self.assertIn(0, self.victim_sync._resend_deadlines)

        self.victim_sync._resend_deadlines[0] = 0  # force immediate expiry
        self.victim_sync.check_timeouts()  # sends a real resend_request over the wire

        ok = poll_until(self.peers.values(), lambda: self.victim_sync._next_expected_step == 2, timeout=5.0)
        self.assertTrue(ok, "resend_request never recovered the missing step 0")
        self.assertEqual(self.victim_sync.state.to_dict(), self.keeper_sync.state.to_dict())


class TestGameSyncSnapshotOverRealMesh(unittest.TestCase):
    def test_state_snapshot_catches_up_a_fresh_peer(self):
        peers = build_tcp_mesh(["keeper", "behind"], full_mesh_adjacency(["keeper", "behind"]))
        self.addCleanup(shutdown_all, peers)
        keeper_sync = GameSync(peers["keeper"], SEAT_FOR_PEER_KEEPER_VICTIM)
        behind_sync = GameSync(peers["behind"], {**SEAT_FOR_PEER_KEEPER_VICTIM, "victim": 1})
        keeper_sync.start_new_game(PLAYER_NAMES)
        ok = poll_until(peers.values(), lambda: all(len(p.known_peer_ids) == 1 for p in peers.values()))
        self.assertTrue(ok, "keeper/behind mesh handshake never completed")

        hands, kitty = deal_from(full_deck())
        keeper_sync.propose_action(DealAction(hands=hands, kitty=kitty))
        keeper_sync.propose_action(BidAction(number=14, trump=None))
        poll_until(peers.values(), lambda: keeper_sync._next_expected_step == 2)

        # "behind" never started tracking any of this (e.g. it just rejoined
        # after a long outage) — it asks for a full snapshot instead of
        # trying to replay a large backlog through the small reorder buffer.
        self.assertIsNone(behind_sync.state)
        behind_sync.request_snapshot()

        ok = poll_until(peers.values(), lambda: behind_sync.state is not None and behind_sync.state.phase == Phase.BIDDING, timeout=5.0)
        self.assertTrue(ok, "peer never caught up via state_snapshot")
        self.assertEqual(behind_sync.state.to_dict(), keeper_sync.state.to_dict())
        self.assertEqual(behind_sync._next_expected_step, keeper_sync._next_expected_step)


if __name__ == "__main__":
    unittest.main()
