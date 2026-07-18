"""Shared helpers for wiring multiple MeshPeers together over TCP loopback in
tests (real threads/sockets, unlike test_relay.py's synchronous in-process
ConnectedLink — this exercises the actual PeerLink/handshake/poll() path)."""

import time
from typing import Callable, Dict, Iterable, List

from bt_mighty.network.mesh_peer import MeshPeer


def poll_until(peers: Iterable[MeshPeer], predicate: Callable[[], bool], timeout: float = 3.0, interval: float = 0.01) -> bool:
    deadline = time.time() + timeout
    peers = list(peers)
    while time.time() < deadline:
        for p in peers:
            p.poll()
        if predicate():
            return True
        time.sleep(interval)
    return False


def build_tcp_mesh(peer_ids: List[str], adjacency: Dict[str, List[str]]) -> Dict[str, MeshPeer]:
    """adjacency: {peer_id: [neighbor_peer_id, ...]}, symmetric (each edge
    listed from both ends is fine — each unique pair is only connected once).
    Returns {peer_id: MeshPeer}, each already listening on an ephemeral port."""
    peers = {pid: MeshPeer(pid, f"Name-{pid}") for pid in peer_ids}
    ports = {pid: peers[pid].listen() for pid in peer_ids}
    connected_pairs = set()
    for pid, neighbors in adjacency.items():
        for neighbor in neighbors:
            pair = tuple(sorted((pid, neighbor)))
            if pair in connected_pairs:
                continue
            connected_pairs.add(pair)
            peers[pid].connect_to(("127.0.0.1", ports[neighbor]))
    return peers


def full_mesh_adjacency(peer_ids: List[str]) -> Dict[str, List[str]]:
    return {pid: [other for other in peer_ids if other != pid] for pid in peer_ids}


def shutdown_all(peers: Dict[str, MeshPeer]) -> None:
    for p in peers.values():
        p.shutdown()
