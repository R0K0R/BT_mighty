"""Capstone integration test: a deliberately partial (non-fully-connected)
6-peer mesh — 5 players + 1 observer — bridged via two triangles, playing an
entire hand end-to-end through real membership gossip, flooded voting,
lockstep GameSync replication, chat, and a mid-hand disconnect/reconnect —
all over TCP loopback (the practical stand-in for real Bluetooth hardware,
which this sandbox doesn't have; see transport.py/README for the one piece
that differs on real hardware).
"""

import unittest

from bt_mighty import cards, rules
from bt_mighty.game import (
    BidAction,
    DealAction,
    FriendDeclareAction,
    FriendMethod,
    KittyDiscardAction,
    NextHandAckAction,
    Phase,
    PlayCardAction,
    current_turn_seat,
)
from bt_mighty.network.chat import ChatManager
from bt_mighty.network.game_sync import GameSync
from bt_mighty.network.membership import MembershipManager
from bt_mighty.network.voting import BallotManager
from bt_mighty.tests.mesh_test_utils import build_tcp_mesh, poll_until, shutdown_all

# Two triangles {p0,p1,p2} and {p3,p4,p5} bridged by a single edge p2-p3 —
# nobody has a direct link across the bridge, so cross-triangle delivery
# only works if flooding/relay genuinely works.
ADJACENCY = {
    "p0": ["p1", "p2"], "p1": ["p0", "p2"], "p2": ["p0", "p1", "p3"],
    "p3": ["p2", "p4", "p5"], "p4": ["p3", "p5"], "p5": ["p3", "p4"],
}
PEER_IDS = list(ADJACENCY.keys())


def legal_card_for(state, seat):
    trick = state.current_trick
    hand = state.players[seat].hand
    trump = state.final_bid.trump
    mighty = state.mighty_card
    joker_call = state.joker_call_card
    led_suit = None
    if trick.plays:
        led_suit = rules.get_led_suit(trick.plays[0][1], trick.declared_suit)
    legal = rules.compute_legal_plays(
        hand, trick.plays, trump, mighty, joker_call, trick.is_first_trick, trick.is_last_trick, led_suit
    )
    ordinary = [c for c in legal if not c.is_joker and c != mighty]
    return ordinary[0] if ordinary else legal[0]


class TestPartialMeshFullHand(unittest.TestCase):
    def setUp(self):
        self.peers = build_tcp_mesh(PEER_IDS, ADJACENCY)
        self.addCleanup(shutdown_all, self.peers)
        self.memberships = {pid: MembershipManager(self.peers[pid]) for pid in PEER_IDS}
        self.ballots = {pid: BallotManager(self.peers[pid], self.memberships[pid]) for pid in PEER_IDS}
        self.chats = {pid: ChatManager(self.peers[pid]) for pid in PEER_IDS}

        ok = poll_until(self.peers.values(), lambda: all(m.peer_count == 6 for m in self.memberships.values()), timeout=5.0)
        self.assertTrue(ok, "roster never converged across the bridged partial mesh")

        self.memberships["p4"].lock_roster()  # locked from deep inside the far triangle
        ok = poll_until(self.peers.values(), lambda: all(m.locked_peer_ids is not None for m in self.memberships.values()), timeout=5.0)
        self.assertTrue(ok, "lock_roster never converged")

        for pid in PEER_IDS:
            self.assertEqual(self.ballots[pid].num_observers, 1)
        # Everyone nominates p5 as the sole observer.
        for pid in PEER_IDS:
            self.ballots[pid].cast_observer_vote(["p5"])
            self.ballots[pid].cast_first_bidder_vote("p0")
        ok = poll_until(self.peers.values(), lambda: all(b.result is not None for b in self.ballots.values()), timeout=5.0)
        self.assertTrue(ok, "voting never converged")
        self.tally = self.ballots["p0"].result
        self.assertEqual(self.tally.observers, ["p5"])
        for pid in PEER_IDS:
            self.assertEqual(self.ballots[pid].result.seat_for_peer, self.tally.seat_for_peer)

        player_names = [self.memberships["p0"].roster[pid].display_name for pid in self.tally.players]
        self.syncs = {pid: GameSync(self.peers[pid], self.tally.seat_for_peer) for pid in PEER_IDS}
        for s in self.syncs.values():
            s.start_new_game(player_names)

        self.seat_for_peer = self.tally.seat_for_peer
        self.peer_for_seat = {seat: pid for pid, seat in self.seat_for_peer.items()}

    def _app_for_seat(self, seat):
        return self.syncs[self.peer_for_seat[seat]]

    def test_full_hand_converges_including_observer_with_chat_and_reconnect(self):
        dealer_sync = self._app_for_seat(0)
        hands, kitty = cards.deal()
        dealer_sync.propose_action(DealAction(hands=hands, kitty=kitty))

        ok = poll_until(self.peers.values(), lambda: all(s.state.phase == Phase.BIDDING for s in self.syncs.values()), timeout=5.0)
        self.assertTrue(ok, "deal never converged everywhere, including the observer")

        # Bidding: seat 0 bids 14 hearts, everyone else passes.
        dealer_sync.propose_action(BidAction(number=14, trump=None))
        for seat in (1, 2, 3, 4):
            ok = poll_until(self.peers.values(), lambda: all(s.state.current_bidder_seat == seat for s in self.syncs.values()), timeout=5.0)
            self.assertTrue(ok, f"bidding never advanced to seat {seat}")
            self._app_for_seat(seat).propose_action(BidAction(is_pass=True))

        ok = poll_until(self.peers.values(), lambda: all(s.state.phase == Phase.KITTY_EXCHANGE for s in self.syncs.values()), timeout=5.0)
        self.assertTrue(ok, "bidding never resolved everywhere")
        for s in self.syncs.values():
            self.assertEqual(s.state.declarer_seat, 0)

        # Chat interleaved mid-hand, from the observer — everyone (players
        # included) should receive it via the same flooded mesh.
        self.chats["p5"].send("go go go")
        ok = poll_until(self.peers.values(), lambda: all(len(c.messages) == 1 for c in self.chats.values()), timeout=5.0)
        self.assertTrue(ok, "chat never reached everyone")

        # Kitty exchange: declarer discards their first 3 cards, keeps trump, no friend.
        declarer_sync = self._app_for_seat(0)
        hand = declarer_sync.state.players[0].hand
        declarer_sync.propose_action(KittyDiscardAction(discards=hand[:3], new_trump=None, trump_changed=False))
        ok = poll_until(self.peers.values(), lambda: all(s.state.kitty_discarded for s in self.syncs.values()), timeout=5.0)
        self.assertTrue(ok, "kitty discard never converged")

        declarer_sync.propose_action(FriendDeclareAction(method=FriendMethod.NO_FRIEND))
        ok = poll_until(self.peers.values(), lambda: all(s.state.phase == Phase.TRICK_PLAY for s in self.syncs.values()), timeout=5.0)
        self.assertTrue(ok, "friend declare never converged / trick play never started")

        # --- Mid-hand disconnect/reconnect of a non-acting peer ---
        # p4 (seat 3) briefly loses its only two links (to p3 and p5), then
        # reconnects fresh to p5 and catches up via state_snapshot rather
        # than replaying a backlog it never buffered.
        p4_mesh = self.peers["p4"]
        former_neighbors = list(p4_mesh.known_peer_ids)
        for neighbor_id in former_neighbors:
            p4_mesh._peer_links[neighbor_id].close()
        # Wait for both sides to notice: p4 itself, and each ex-neighbor's
        # own on_peer_disconnected cleanup (their reader thread has to see
        # the socket close and drain the resulting "closed" queue entry).
        ok = poll_until(self.peers.values(), lambda: (
            len(p4_mesh.known_peer_ids) == 0
            and all("p4" not in self.peers[nid].known_peer_ids for nid in former_neighbors)
        ), timeout=5.0)
        self.assertTrue(ok, "p4 never fully disconnected (from both its own and its neighbors' view)")

        # p4 is fully offline here — confirmed above. Reconnect it fresh to
        # p5 (a different neighbor than either of its original links) before
        # any further play, then have it catch up via state_snapshot. This
        # is the realistic "briefly dropped and reconnected" scenario this
        # milestone needs to cover; the rest of the mesh stays playable
        # throughout since p0/p1/p2/p3/p5 remain mutually reachable via the
        # p2-p3 bridge even with p4 gone.
        p4_mesh.connect_to(("127.0.0.1", self.peers["p5"]._listen_socket.getsockname()[1]))
        ok = poll_until(self.peers.values(), lambda: "p5" in p4_mesh.known_peer_ids, timeout=5.0)
        self.assertTrue(ok, "p4 never reconnected to p5")

        self.syncs["p4"].request_snapshot()
        ok = poll_until(self.peers.values(), lambda: self.syncs["p4"].state.phase == Phase.TRICK_PLAY, timeout=5.0)
        self.assertTrue(ok, "p4 never caught back up via state_snapshot")
        self.assertEqual(self.syncs["p4"].state.to_dict(), self.syncs["p0"].state.to_dict())

        # --- Play all 10 tricks to completion ---
        for _trick_num in range(10):
            for _play_num in range(5):
                leader_state = self.syncs["p0"].state
                if leader_state.phase != Phase.TRICK_PLAY:
                    break
                seat = current_turn_seat(leader_state)
                actor_sync = self._app_for_seat(seat)
                card = legal_card_for(actor_sync.state, seat)
                actor_sync.propose_action(PlayCardAction(card=card))
                ok = poll_until(self.peers.values(), lambda s=actor_sync: all(
                    sy._next_expected_step >= s._next_expected_step for sy in self.syncs.values()
                ), timeout=5.0)
                self.assertTrue(ok, "a card play never converged across the mesh")

        ok = poll_until(self.peers.values(), lambda: all(s.state.phase == Phase.HAND_COMPLETE for s in self.syncs.values()), timeout=5.0)
        self.assertTrue(ok, "hand never reached HAND_COMPLETE everywhere, including the observer")

        reference = self.syncs["p0"].state.to_dict()
        for pid in PEER_IDS:
            self.assertEqual(self.syncs[pid].state.to_dict(), reference, f"{pid}'s state diverged from p0's")

        # The observer (p5) mirrors the identical result but holds no seat.
        self.assertIsNone(self.syncs["p5"].my_seat)
        self.assertEqual(self.syncs["p5"].state.last_hand_result, reference["last_hand_result"])

        # Observer cannot originate a game action even if it tries.
        with self.assertRaises(RuntimeError):
            self.syncs["p5"].propose_action(NextHandAckAction())


if __name__ == "__main__":
    unittest.main()
