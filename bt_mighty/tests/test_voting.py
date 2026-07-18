import unittest

from bt_mighty.network.membership import MembershipManager
from bt_mighty.network.voting import BallotManager
from bt_mighty.tests.mesh_test_utils import build_tcp_mesh, full_mesh_adjacency, poll_until, shutdown_all


def setup_locked_mesh(peer_ids):
    peers = build_tcp_mesh(peer_ids, full_mesh_adjacency(peer_ids))
    memberships = {pid: MembershipManager(mp) for pid, mp in peers.items()}
    poll_until(peers.values(), lambda: all(m.peer_count == len(peer_ids) for m in memberships.values()))
    ballots = {pid: BallotManager(peers[pid], memberships[pid]) for pid in peer_ids}
    first = peer_ids[0]
    memberships[first].lock_roster()
    poll_until(peers.values(), lambda: all(m.locked_peer_ids is not None for m in memberships.values()))
    return peers, memberships, ballots


class TestVotingExactlyFivePeersNoObserver(unittest.TestCase):
    def setUp(self):
        self.peer_ids = [f"p{i}" for i in range(5)]
        self.peers, self.memberships, self.ballots = setup_locked_mesh(self.peer_ids)
        self.addCleanup(shutdown_all, self.peers)

    def test_num_observers_is_zero(self):
        for b in self.ballots.values():
            self.assertEqual(b.num_observers, 0)

    def test_first_bidder_vote_converges_without_observer_ballot(self):
        # Every peer votes for p3 as first bidder; nobody needs to cast an observer ballot.
        for pid in self.peer_ids:
            self.ballots[pid].cast_first_bidder_vote("p3")
        ok = poll_until(self.peers.values(), lambda: all(b.result is not None for b in self.ballots.values()))
        self.assertTrue(ok, "voting never resolved")
        for b in self.ballots.values():
            self.assertEqual(b.result.observers, [])
            self.assertEqual(b.result.first_bidder_peer_id, "p3")
            self.assertEqual(b.result.seat_for_peer["p3"], 0)
            self.assertEqual(set(b.result.seat_for_peer.keys()), set(self.peer_ids))
            self.assertEqual(sorted(b.result.seat_for_peer.values()), [0, 1, 2, 3, 4])

    def test_first_bidder_tie_break_by_peer_id(self):
        # p0 and p1 each get 2 votes (a tie); ascending peer_id breaks it -> p0 wins.
        votes = {"p0": "p0", "p1": "p1", "p2": "p0", "p3": "p1", "p4": "p0"}
        for pid, candidate in votes.items():
            self.ballots[pid].cast_first_bidder_vote(candidate)
        ok = poll_until(self.peers.values(), lambda: all(b.result is not None for b in self.ballots.values()))
        self.assertTrue(ok)
        for b in self.ballots.values():
            self.assertEqual(b.result.first_bidder_peer_id, "p0")


class TestVotingWithObservers(unittest.TestCase):
    def setUp(self):
        self.peer_ids = [f"p{i}" for i in range(7)]  # 7 peers -> 2 observers
        self.peers, self.memberships, self.ballots = setup_locked_mesh(self.peer_ids)
        self.addCleanup(shutdown_all, self.peers)

    def test_num_observers_matches_surplus(self):
        for b in self.ballots.values():
            self.assertEqual(b.num_observers, 2)

    def test_observer_and_first_bidder_ballots_converge(self):
        # Everyone nominates p5 and p6 as observers.
        for pid in self.peer_ids:
            self.ballots[pid].cast_observer_vote(["p5", "p6"])
        for pid in self.peer_ids:
            self.ballots[pid].cast_first_bidder_vote("p2")

        ok = poll_until(self.peers.values(), lambda: all(b.result is not None for b in self.ballots.values()))
        self.assertTrue(ok, "voting never resolved")

        for b in self.ballots.values():
            self.assertEqual(b.result.observers, ["p5", "p6"])
            self.assertEqual(len(b.result.players), 5)
            self.assertNotIn("p5", b.result.players)
            self.assertNotIn("p6", b.result.players)
            self.assertEqual(b.result.first_bidder_peer_id, "p2")
            self.assertEqual(b.result.seat_for_peer["p2"], 0)

    def test_observer_tie_break_by_peer_id(self):
        # Every candidate gets exactly one nomination (a 7-way tie for 2 slots) ->
        # ascending peer_id picks p0, p1.
        votes = {
            "p0": ["p0", "p1"], "p1": ["p2", "p3"], "p2": ["p4", "p5"],
            "p3": ["p6", "p0"], "p4": ["p1", "p2"], "p5": ["p3", "p4"], "p6": ["p5", "p6"],
        }
        for pid, nominees in votes.items():
            self.ballots[pid].cast_observer_vote(nominees)
        for pid in self.peer_ids:
            self.ballots[pid].cast_first_bidder_vote("p0")

        ok = poll_until(self.peers.values(), lambda: all(b.result is not None for b in self.ballots.values()))
        self.assertTrue(ok)
        for b in self.ballots.values():
            self.assertEqual(b.result.observers, ["p0", "p1"])


if __name__ == "__main__":
    unittest.main()
