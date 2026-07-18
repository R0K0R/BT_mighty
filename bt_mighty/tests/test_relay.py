import unittest
from collections import defaultdict

from bt_mighty.network.envelope import Envelope
from bt_mighty.network.relay import RelayNode, SeenCache


class RecordingLink:
    def __init__(self):
        self.sent = []

    def send(self, envelope):
        self.sent.append(envelope)


class TestSeenCache(unittest.TestCase):
    def test_unseen_then_seen_after_mark(self):
        cache = SeenCache(capacity=10)
        msg_id = ("peer-a", 1)
        self.assertFalse(cache.seen(msg_id))
        cache.mark(msg_id)
        self.assertTrue(cache.seen(msg_id))

    def test_marking_twice_is_idempotent(self):
        cache = SeenCache(capacity=10)
        cache.mark(("peer-a", 1))
        cache.mark(("peer-a", 1))
        self.assertEqual(len(cache), 1)

    def test_eviction_past_capacity(self):
        cache = SeenCache(capacity=3)
        for i in range(3):
            cache.mark(("peer-a", i))
        self.assertTrue(cache.seen(("peer-a", 0)))
        cache.mark(("peer-a", 3))  # pushes out ("peer-a", 0)
        self.assertFalse(cache.seen(("peer-a", 0)))
        self.assertTrue(cache.seen(("peer-a", 3)))


class TestRelayNodeSingleHop(unittest.TestCase):
    def setUp(self):
        self.delivered = []
        self.node = RelayNode("me", on_deliver=lambda src, env: self.delivered.append((src, env)))

    def test_send_new_delivers_to_self(self):
        self.node.send_new("chat", {"text": "hi"})
        self.assertEqual(len(self.delivered), 1)
        src, env = self.delivered[0]
        self.assertEqual(src, "me")
        self.assertEqual(env.payload_kind, "chat")
        self.assertEqual(env.origin_peer_id, "me")

    def test_send_new_forwards_to_all_neighbors(self):
        link_a, link_b = RecordingLink(), RecordingLink()
        self.node.add_link("a", link_a)
        self.node.add_link("b", link_b)
        self.node.send_new("chat", {"text": "hi"})
        self.assertEqual(len(link_a.sent), 1)
        self.assertEqual(len(link_b.sent), 1)

    def test_on_receive_dedups_duplicate_envelope(self):
        env = Envelope("other", 1, ttl=3, payload_kind="chat", payload={"text": "hi"})
        self.node.on_receive("neighbor", env)
        self.node.on_receive("neighbor", env)  # duplicate flood copy
        self.assertEqual(len(self.delivered), 1)

    def test_on_receive_forwards_to_others_not_sender(self):
        link_a, link_b = RecordingLink(), RecordingLink()
        self.node.add_link("a", link_a)
        self.node.add_link("b", link_b)
        env = Envelope("other", 1, ttl=3, payload_kind="chat", payload={"text": "hi"})
        self.node.on_receive("a", env)  # arrived via neighbor "a"
        self.assertEqual(len(link_a.sent), 0)  # don't echo back to sender
        self.assertEqual(len(link_b.sent), 1)  # forward to the other neighbor
        self.assertEqual(link_b.sent[0].ttl, 2)  # ttl decremented

    def test_ttl_zero_delivers_but_does_not_forward(self):
        link_a = RecordingLink()
        self.node.add_link("a", link_a)
        env = Envelope("other", 1, ttl=0, payload_kind="chat", payload={"text": "hi"})
        self.node.on_receive("a", env)
        self.assertEqual(len(self.delivered), 1)
        self.assertEqual(len(link_a.sent), 0)

    def test_direct_only_kind_always_delivered_never_deduped_never_forwarded(self):
        link_a = RecordingLink()
        self.node.add_link("a", link_a)
        env = Envelope("other", 1, ttl=1, payload_kind="hello", payload={"peer_id": "other"})
        self.node.on_receive("a", env)
        self.node.on_receive("a", env)  # repeated hello still delivered both times
        self.assertEqual(len(self.delivered), 2)
        self.assertEqual(len(link_a.sent), 0)  # never forwarded


class ConnectedLink:
    """Wires one RelayNode's outbound send directly into another's
    on_receive, synchronously, in-process — enough to test flood/relay
    algorithms without any real transport."""

    def __init__(self, from_peer_id: str, target_node: RelayNode):
        self.from_peer_id = from_peer_id
        self.target_node = target_node

    def send(self, envelope):
        self.target_node.on_receive(self.from_peer_id, envelope)


def build_relay_graph(adjacency):
    """adjacency: {peer_id: [neighbor_peer_id, ...]} (should be symmetric).
    Returns {peer_id: (RelayNode, delivered_list)}."""
    nodes = {}
    delivered = defaultdict(list)
    for peer_id in adjacency:
        node = RelayNode(peer_id, on_deliver=(lambda src, env, pid=peer_id: delivered[pid].append((src, env))))
        nodes[peer_id] = node
    for peer_id, neighbors in adjacency.items():
        for neighbor_id in neighbors:
            nodes[peer_id].add_link(neighbor_id, ConnectedLink(peer_id, nodes[neighbor_id]))
    return nodes, delivered


class TestRelayMultiHop(unittest.TestCase):
    def test_path_graph_delivers_to_far_end(self):
        # 0 - 1 - 2 - 3 - 4  (peer 0 and peer 4 are 4 hops apart, no direct link)
        adjacency = {0: [1], 1: [0, 2], 2: [1, 3], 3: [2, 4], 4: [3]}
        nodes, delivered = build_relay_graph(adjacency)
        nodes[0].send_new("chat", {"text": "hello from 0"})
        for peer_id in adjacency:
            kinds = [env.payload_kind for _, env in delivered[peer_id]]
            self.assertIn("chat", kinds, f"peer {peer_id} never received the flood")

    def test_bridged_partial_mesh_all_reachable(self):
        # Two triangles {0,1,2} and {3,4,5} bridged by a single edge 2-3.
        adjacency = {
            0: [1, 2], 1: [0, 2], 2: [0, 1, 3],
            3: [2, 4, 5], 4: [3, 5], 5: [3, 4],
        }
        nodes, delivered = build_relay_graph(adjacency)
        nodes[5].send_new("chat", {"text": "hello from 5"})
        for peer_id in adjacency:
            kinds = [env.payload_kind for _, env in delivered[peer_id]]
            self.assertIn("chat", kinds, f"peer {peer_id} never received the flood")

    def test_no_infinite_forwarding_loop_in_fully_connected_graph(self):
        # A full mesh has cycles; dedup must stop the flood from looping forever.
        peers = list(range(6))
        adjacency = {p: [q for q in peers if q != p] for p in peers}
        nodes, delivered = build_relay_graph(adjacency)
        nodes[0].send_new("chat", {"text": "hi"})
        for peer_id in peers:
            self.assertEqual(len(delivered[peer_id]), 1)  # delivered exactly once, no loop


if __name__ == "__main__":
    unittest.main()
