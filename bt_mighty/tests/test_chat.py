import unittest

from bt_mighty.network.chat import ChatManager
from bt_mighty.tests.mesh_test_utils import build_tcp_mesh, full_mesh_adjacency, poll_until, shutdown_all


class TestChat(unittest.TestCase):
    def setUp(self):
        self.peer_ids = ["a", "b", "c"]
        self.peers = build_tcp_mesh(self.peer_ids, full_mesh_adjacency(self.peer_ids))
        self.chats = {pid: ChatManager(self.peers[pid]) for pid in self.peer_ids}
        self.addCleanup(shutdown_all, self.peers)
        ok = poll_until(self.peers.values(), lambda: all(len(p.known_peer_ids) == 2 for p in self.peers.values()))
        self.assertTrue(ok)

    def test_message_reaches_everyone_including_sender(self):
        self.chats["b"].send("hi everyone")
        ok = poll_until(self.peers.values(), lambda: all(len(c.messages) == 1 for c in self.chats.values()))
        self.assertTrue(ok)
        for c in self.chats.values():
            self.assertEqual(c.messages[0].text, "hi everyone")
            self.assertEqual(c.messages[0].display_name, "Name-b")

    def test_on_message_callback_fires(self):
        received = []
        self.chats["a"].on_message = lambda msg: received.append(msg)
        self.chats["c"].send("hello")
        ok = poll_until(self.peers.values(), lambda: len(received) == 1)
        self.assertTrue(ok)
        self.assertEqual(received[0].text, "hello")


if __name__ == "__main__":
    unittest.main()
