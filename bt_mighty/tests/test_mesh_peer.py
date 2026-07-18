import time
import unittest

from bt_mighty.network.mesh_peer import MeshPeer


def poll_until(peers, predicate, timeout=2.0, interval=0.01):
    deadline = time.time() + timeout
    while time.time() < deadline:
        for p in peers:
            p.poll()
        if predicate():
            return True
        time.sleep(interval)
    return False


class TestMeshPeerTwoNode(unittest.TestCase):
    def setUp(self):
        self.a = MeshPeer("peer-a", "Alice")
        self.b = MeshPeer("peer-b", "Bob")
        self.addCleanup(self.a.shutdown)
        self.addCleanup(self.b.shutdown)

    def test_connect_establishes_hello_handshake(self):
        port = self.a.listen()
        self.b.connect_to(("127.0.0.1", port))
        ok = poll_until([self.a, self.b], lambda: "peer-b" in self.a.known_peer_ids and "peer-a" in self.b.known_peer_ids)
        self.assertTrue(ok, "hello handshake did not complete")

    def test_chat_message_flows_between_peers(self):
        port = self.a.listen()
        self.b.connect_to(("127.0.0.1", port))
        # Wait for BOTH sides' handshake to complete — b is about to send, so
        # b's own link must be registered, not just a's view of b.
        poll_until([self.a, self.b], lambda: "peer-b" in self.a.known_peer_ids and "peer-a" in self.b.known_peer_ids)

        received = []
        self.a.register_handler("chat", lambda src, env: received.append((src, env.payload)))

        self.b.send_new("chat", {"text": "hello from bob"})

        ok = poll_until([self.a, self.b], lambda: len(received) == 1)
        self.assertTrue(ok, "chat message never arrived")
        src, payload = received[0]
        self.assertEqual(src, "peer-b")
        self.assertEqual(payload["text"], "hello from bob")

    def test_disconnect_notifies_and_cleans_up(self):
        port = self.a.listen()
        self.b.connect_to(("127.0.0.1", port))
        poll_until([self.a, self.b], lambda: "peer-b" in self.a.known_peer_ids)

        disconnected = []
        self.a.on_peer_disconnected = lambda peer_id: disconnected.append(peer_id)

        self.b.shutdown()
        ok = poll_until([self.a], lambda: disconnected == ["peer-b"])
        self.assertTrue(ok)
        self.assertNotIn("peer-b", self.a.known_peer_ids)


if __name__ == "__main__":
    unittest.main()
