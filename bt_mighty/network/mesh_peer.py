"""MeshPeer: the top-level networking object the GUI (or a test) holds.

Owns the listen socket / outbound connections, the hello handshake that
resolves a raw socket into a known neighbor peer_id, the inbound queue that
bridges reader threads to the single-threaded `poll()` drain, and the
RelayNode that floods/dedups. Dispatches delivered envelopes to whichever
handlers have registered for a given payload_kind (MembershipManager,
BallotManager, GameSync, ChatManager — added in later milestones).

Threading contract: reader threads (one per PeerLink) only ever call
`self._inbound.put(...)`. Everything else — handshake resolution, RelayNode
dispatch, handler callbacks, and therefore any GameState mutation or widget
update — happens inside `poll()`, which the caller must run only from a
single thread (the Tk main thread via `root.after(...)`, or a test's own
polling loop).
"""

from __future__ import annotations

import itertools
import queue
import threading
from typing import Callable, Dict, Optional, Tuple

from bt_mighty.network.envelope import Envelope
from bt_mighty.network.peer_link import PeerLink
from bt_mighty.network.relay import RelayNode
from bt_mighty.network.transport import create_tcp_connect_socket, create_tcp_listen_socket


class _LinkAdapter:
    """Adapts a PeerLink to RelayNode's `Link` protocol (`.send(envelope)`)."""

    def __init__(self, peer_link: PeerLink):
        self._peer_link = peer_link

    def send(self, envelope: Envelope) -> None:
        self._peer_link.send_dict(envelope.to_dict())


class MeshPeer:
    def __init__(self, my_peer_id: str, display_name: str):
        self.my_peer_id = my_peer_id
        self.display_name = display_name

        self._inbound: "queue.Queue[Tuple]" = queue.Queue()
        self._relay = RelayNode(my_peer_id, on_deliver=self._on_deliver)

        self._pending_links: Dict[int, PeerLink] = {}       # temp_id -> PeerLink, pre-handshake
        self._temp_id_to_peer_id: Dict[int, str] = {}       # temp_id -> peer_id, post-handshake
        self._peer_id_to_temp_id: Dict[str, int] = {}
        self._peer_links: Dict[str, PeerLink] = {}          # peer_id -> PeerLink

        self._temp_id_counter = itertools.count()
        self._listen_socket = None
        self._accept_thread: Optional[threading.Thread] = None
        self._stop = threading.Event()

        self._handlers: Dict[str, Callable[[str, Envelope], None]] = {}
        self.on_peer_connected: Optional[Callable[[str], None]] = None
        self.on_peer_disconnected: Optional[Callable[[str], None]] = None

    # -- handler registration (membership/voting/game_sync/chat hook in here) --

    def register_handler(self, payload_kind: str, handler: Callable[[str, Envelope], None]) -> None:
        self._handlers[payload_kind] = handler

    # -- outbound API (mirrors RelayNode, so callers don't need to reach into it) --

    def send_new(self, payload_kind: str, payload: dict, ttl: Optional[int] = None):
        from bt_mighty.network.envelope import MAX_TTL
        return self._relay.send_new(payload_kind, payload, ttl=ttl if ttl is not None else MAX_TTL)

    @property
    def known_peer_ids(self):
        return list(self._peer_links.keys())

    # -- connecting --

    def listen(self, port: int = 0, sock_factory=create_tcp_listen_socket) -> int:
        self._listen_socket = sock_factory(port)
        actual_port = self._listen_socket.getsockname()[1]
        self._accept_thread = threading.Thread(target=self._accept_loop, daemon=True)
        self._accept_thread.start()
        return actual_port

    def connect_to(self, address, sock_factory=create_tcp_connect_socket) -> None:
        sock = sock_factory(address)
        self._wire_new_socket(sock)

    def shutdown(self) -> None:
        self._stop.set()
        if self._listen_socket is not None:
            try:
                self._listen_socket.close()
            except OSError:
                pass
        for link in list(self._pending_links.values()) + list(self._peer_links.values()):
            link.close()

    def _accept_loop(self) -> None:
        while not self._stop.is_set():
            try:
                sock, _addr = self._listen_socket.accept()
            except OSError:
                break
            self._wire_new_socket(sock)

    def _wire_new_socket(self, sock) -> None:
        temp_id = next(self._temp_id_counter)
        link = PeerLink(
            sock,
            on_message=lambda msg, tid=temp_id: self._inbound.put(("message", tid, msg)),
            on_closed=lambda tid=temp_id: self._inbound.put(("closed", tid, None)),
        )
        self._pending_links[temp_id] = link
        link.start()
        link.send_dict({
            "origin_peer_id": self.my_peer_id,
            "origin_seq": 0,
            "ttl": 1,
            "payload_kind": "hello",
            "payload": {"peer_id": self.my_peer_id, "display_name": self.display_name},
        })

    # -- draining (call from the Tk main thread's root.after loop, or a test's own loop) --

    def poll(self) -> int:
        """Drains whatever's arrived since the last call. Returns how many
        queue items were processed (0 means nothing to do right now)."""
        drained = 0
        while True:
            try:
                kind, temp_id, msg = self._inbound.get_nowait()
            except queue.Empty:
                break
            drained += 1
            if kind == "closed":
                self._handle_closed(temp_id)
            else:
                self._handle_message(temp_id, msg)
        return drained

    def _handle_message(self, temp_id: int, msg: dict) -> None:
        env = Envelope.from_dict(msg)

        if temp_id in self._pending_links:
            if env.payload_kind != "hello":
                return  # protocol violation: hello must be the first message on a new link
            peer_id = env.payload["peer_id"]
            link = self._pending_links.pop(temp_id)
            self._temp_id_to_peer_id[temp_id] = peer_id
            self._peer_id_to_temp_id[peer_id] = temp_id
            self._peer_links[peer_id] = link
            self._relay.add_link(peer_id, _LinkAdapter(link))
            self._relay.on_receive(peer_id, env)
            if self.on_peer_connected is not None:
                self.on_peer_connected(peer_id)
            return

        peer_id = self._temp_id_to_peer_id.get(temp_id)
        if peer_id is None:
            return
        self._relay.on_receive(peer_id, env)

    def _handle_closed(self, temp_id: int) -> None:
        self._pending_links.pop(temp_id, None)
        peer_id = self._temp_id_to_peer_id.pop(temp_id, None)
        if peer_id is None:
            return
        self._peer_id_to_temp_id.pop(peer_id, None)
        self._peer_links.pop(peer_id, None)
        self._relay.remove_link(peer_id)
        if self.on_peer_disconnected is not None:
            self.on_peer_disconnected(peer_id)

    def _on_deliver(self, from_peer_id: str, env: Envelope) -> None:
        handler = self._handlers.get(env.payload_kind)
        if handler is not None:
            handler(from_peer_id, env)
