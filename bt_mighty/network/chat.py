"""Free-text chat: floods to every peer (player or observer) exactly like
any other payload kind, available from the lobby screen onward."""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Callable, List, Optional

from bt_mighty.network.envelope import Envelope
from bt_mighty.network.mesh_peer import MeshPeer


@dataclass
class ChatMessage:
    display_name: str
    text: str
    timestamp: float


class ChatManager:
    def __init__(self, mesh_peer: MeshPeer):
        self.mesh = mesh_peer
        self.messages: List[ChatMessage] = []
        self.on_message: Optional[Callable[[ChatMessage], None]] = None
        mesh_peer.register_handler("chat", self._on_chat)

    def send(self, text: str) -> None:
        self.mesh.send_new("chat", {
            "display_name": self.mesh.display_name,
            "text": text,
            "timestamp": time.time(),
        })

    def _on_chat(self, from_peer_id: str, env: Envelope) -> None:
        msg = ChatMessage(
            display_name=env.payload["display_name"],
            text=env.payload["text"],
            timestamp=env.payload["timestamp"],
        )
        self.messages.append(msg)
        if self.on_message is not None:
            self.on_message(msg)
