import unittest

from bt_mighty.network.mesh_peer import MeshPeer
from bt_mighty.network.membership import MembershipManager
from bt_mighty.tests.mesh_test_utils import build_tcp_mesh, full_mesh_adjacency, poll_until, shutdown_all


PEER_IDS = [f"p{i}" for i in range(5)]


class TestMembershipFullMesh(unittest.TestCase):
    def setUp(self):
        self.peers = build_tcp_mesh(PEER_IDS, full_mesh_adjacency(PEER_IDS))
        self.managers = {pid: MembershipManager(mp) for pid, mp in self.peers.items()}
        self.addCleanup(shutdown_all, self.peers)

    def test_roster_converges_on_all_peers(self):
        ok = poll_until(self.peers.values(), lambda: all(m.peer_count == 5 for m in self.managers.values()))
        self.assertTrue(ok, "roster never converged to 5 peers everywhere")
        for m in self.managers.values():
            self.assertEqual(set(m.roster.keys()), set(PEER_IDS))

    def test_cannot_lock_below_minimum(self):
        # Only 4 peers in this sub-mesh.
        peers = build_tcp_mesh(PEER_IDS[:4], full_mesh_adjacency(PEER_IDS[:4]))
        managers = {pid: MembershipManager(mp) for pid, mp in peers.items()}
        self.addCleanup(shutdown_all, peers)
        poll_until(peers.values(), lambda: all(m.peer_count == 4 for m in managers.values()))
        self.assertFalse(managers["p0"].can_lock())
        with self.assertRaises(ValueError):
            managers["p0"].lock_roster()

    def test_lock_roster_propagates_to_everyone(self):
        poll_until(self.peers.values(), lambda: all(m.peer_count == 5 for m in self.managers.values()))
        self.managers["p2"].lock_roster()
        ok = poll_until(self.peers.values(), lambda: all(m.locked_peer_ids is not None for m in self.managers.values()))
        self.assertTrue(ok)
        expected = sorted(PEER_IDS)
        for m in self.managers.values():
            self.assertEqual(m.locked_peer_ids, expected)


class TestMembershipPartialMeshLateJoiner(unittest.TestCase):
    def test_late_joiner_bridges_and_converges(self):
        # 4 peers in a full mesh first.
        four = PEER_IDS[:4]
        peers = build_tcp_mesh(four, full_mesh_adjacency(four))
        managers = {pid: MembershipManager(mp) for pid, mp in peers.items()}
        self.addCleanup(shutdown_all, peers)
        poll_until(peers.values(), lambda: all(m.peer_count == 4 for m in managers.values()))

        # A 5th peer connects to just ONE existing member.
        fifth = MeshPeer("p4", "Name-p4")
        fifth.listen()
        peers["p4"] = fifth
        managers["p4"] = MembershipManager(fifth)
        # connect p4 -> p0 only (single edge bridging it into the existing mesh)
        fifth.connect_to(("127.0.0.1", self._port_of(peers["p0"])))

        ok = poll_until(peers.values(), lambda: all(m.peer_count == 5 for m in managers.values()), timeout=5.0)
        self.assertTrue(ok, "late joiner never converged with the rest of the group")
        for m in managers.values():
            self.assertEqual(set(m.roster.keys()), set(PEER_IDS))

    def _port_of(self, mesh_peer):
        return mesh_peer._listen_socket.getsockname()[1]


if __name__ == "__main__":
    unittest.main()
