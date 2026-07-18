"""Root Tk application: owns the mesh networking stack, switches between
screens as the game phase changes, and hosts the persistent chat panel.
"""

from __future__ import annotations

import tkinter as tk
from typing import Callable, Dict, Optional, Tuple

from bt_mighty.cards import deal as deal_cards
from bt_mighty.game import DealAction, GameState, Phase
from bt_mighty.network.chat import ChatManager
from bt_mighty.network.game_sync import GameSync
from bt_mighty.network.membership import MembershipManager
from bt_mighty.network.mesh_peer import MeshPeer
from bt_mighty.network.transport import create_tcp_connect_socket, create_tcp_listen_socket
from bt_mighty.network.voting import BallotManager

from bt_mighty.gui.bidding_screen import BiddingScreen
from bt_mighty.gui.chat_panel import ChatPanel
from bt_mighty.gui.kitty_screen import KittyScreen
from bt_mighty.gui.lobby_screen import LobbyScreen
from bt_mighty.gui.result_screen import ResultScreen
from bt_mighty.gui.table_screen import TableScreen
from bt_mighty.gui.vote_screen import VoteScreen

_PHASE_TO_SCREEN = {
    Phase.BIDDING: "bidding",
    Phase.KITTY_EXCHANGE: "kitty",
    Phase.TRICK_PLAY: "table",
    Phase.HAND_COMPLETE: "result",
}


def parse_tcp_address(addr_str: str) -> Tuple[str, int]:
    host, port_str = addr_str.rsplit(":", 1)
    return (host.strip(), int(port_str))


class App(tk.Tk):
    def __init__(
        self,
        peer_id: str,
        display_name: str,
        connect_socket_factory=create_tcp_connect_socket,
        listen_socket_factory=create_tcp_listen_socket,
        listen_bind_arg: int = 0,
        address_parser: Callable[[str], object] = parse_tcp_address,
        pump_interval_ms: int = 50,
    ):
        super().__init__()
        self.title(f"BT Mighty — {display_name}")
        self.peer_id = peer_id
        self.display_name = display_name
        self._connect_socket_factory = connect_socket_factory
        self._address_parser = address_parser
        self._pump_interval_ms = pump_interval_ms

        self.mesh = MeshPeer(peer_id, display_name)
        self.listen_port = self.mesh.listen(port=listen_bind_arg, sock_factory=listen_socket_factory)

        self.membership = MembershipManager(self.mesh)
        self.ballots = BallotManager(self.mesh, self.membership)
        self.chat = ChatManager(self.mesh)
        self.game_sync: Optional[GameSync] = None

        self.membership.on_roster_changed = self._refresh_current_screen
        self.membership.on_locked = self._on_roster_locked
        self.membership.on_error = self._on_membership_error
        self.ballots.on_result = self._on_vote_result

        container = tk.Frame(self)
        container.pack(side=tk.TOP, fill=tk.BOTH, expand=True)
        container.grid_rowconfigure(0, weight=1)
        container.grid_columnconfigure(0, weight=1)

        self._chat_panel = ChatPanel(self, self.chat)
        self._chat_panel.pack(side=tk.BOTTOM, fill=tk.X)

        self._screens: Dict[str, tk.Frame] = {}
        for name, screen_cls in [
            ("lobby", LobbyScreen), ("vote", VoteScreen), ("bidding", BiddingScreen),
            ("kitty", KittyScreen), ("table", TableScreen), ("result", ResultScreen),
        ]:
            screen = screen_cls(container, self)
            screen.grid(row=0, column=0, sticky="nsew")
            self._screens[name] = screen

        self._current_screen_name = "lobby"
        self.show_screen("lobby")
        self.after(self._pump_interval_ms, self._pump)

    # -- public API used by screens --

    def connect_to_address_string(self, addr_str: str) -> None:
        address = self._address_parser(addr_str)
        self.mesh.connect_to(address, sock_factory=self._connect_socket_factory)

    def show_screen(self, name: str) -> None:
        self._current_screen_name = name
        self._screens[name].tkraise()
        self._refresh_current_screen()

    # -- internal --

    def _refresh_current_screen(self) -> None:
        screen = self._screens[self._current_screen_name]
        if hasattr(screen, "refresh"):
            screen.refresh()

    def _pump(self) -> None:
        self.mesh.poll()
        if self.game_sync is not None:
            self.game_sync.check_timeouts()
        self._refresh_current_screen()
        self.after(self._pump_interval_ms, self._pump)

    def _on_membership_error(self, message: str) -> None:
        self._screens["lobby"].show_status(message)

    def _on_roster_locked(self, locked_peer_ids) -> None:
        self.show_screen("vote")

    def _on_vote_result(self, tally) -> None:
        player_names = [self.membership.roster[pid].display_name for pid in tally.players]
        self.game_sync = GameSync(self.mesh, tally.seat_for_peer)
        self.game_sync.on_state_changed = self._on_state_changed
        self.game_sync.start_new_game(player_names)
        self._route_by_phase()

    def _on_state_changed(self, state: GameState) -> None:
        self._route_by_phase()

    def _route_by_phase(self) -> None:
        state = self.game_sync.state
        if state.phase == Phase.DEALING and self.game_sync.my_seat == state.dealer_seat:
            hands, kitty = deal_cards()
            self.game_sync.propose_action(DealAction(hands=hands, kitty=kitty))
            return  # the propose above re-enters here synchronously once BIDDING starts
        screen_name = _PHASE_TO_SCREEN.get(state.phase)
        if screen_name is not None:
            self.show_screen(screen_name)
