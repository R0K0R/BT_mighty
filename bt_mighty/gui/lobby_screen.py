"""Lobby: connect to neighbors, watch the roster converge, lock it in once
at least 5 peers are visible. Any peer may lock — there's no host."""

from __future__ import annotations

import tkinter as tk


class LobbyScreen(tk.Frame):
    def __init__(self, master, app):
        super().__init__(master)
        self.app = app

        tk.Label(self, text="Lobby", font=("", 14, "bold")).pack(pady=6)
        tk.Label(self, text=f"You are: {app.display_name}  (peer_id {app.peer_id[:8]}...)").pack()

        addr_row = tk.Frame(self)
        addr_row.pack(fill=tk.X, padx=8, pady=6)
        tk.Label(addr_row, text="Connect to peer address:").pack(side=tk.LEFT)
        self._addr_entry = tk.Entry(addr_row)
        self._addr_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=4)
        tk.Button(addr_row, text="Connect", command=self._connect).pack(side=tk.LEFT)

        self._status_label = tk.Label(self, text="")
        self._status_label.pack(pady=2)

        tk.Label(self, text="Roster:").pack(anchor=tk.W, padx=8)
        self._roster_box = tk.Listbox(self, height=8)
        self._roster_box.pack(fill=tk.BOTH, expand=True, padx=8, pady=4)

        self._lock_button = tk.Button(self, text="Lock Roster", command=self._lock_roster, state=tk.DISABLED)
        self._lock_button.pack(pady=6)

    def _connect(self) -> None:
        addr_str = self._addr_entry.get().strip()
        if not addr_str:
            return
        try:
            self.app.connect_to_address_string(addr_str)
            self._status_label.configure(text=f"Connecting to {addr_str}...")
        except Exception as exc:  # noqa: BLE001 — surface any parse/connect error to the user
            self._status_label.configure(text=f"Connect failed: {exc}")

    def show_status(self, text: str) -> None:
        self._status_label.configure(text=text)

    def _lock_roster(self) -> None:
        try:
            self.app.membership.lock_roster()
        except ValueError as exc:
            self._status_label.configure(text=str(exc))

    def refresh(self) -> None:
        membership = self.app.membership
        self._roster_box.delete(0, tk.END)
        for peer_id, entry in sorted(membership.roster.items()):
            if peer_id == self.app.mesh.my_peer_id:
                marker = "you"
            elif peer_id in self.app.mesh.known_peer_ids:
                marker = "direct"
            else:
                marker = "relayed"
            self._roster_box.insert(tk.END, f"{entry.display_name}  [{marker}]")

        count = membership.peer_count
        if membership.can_lock():
            self._status_label.configure(text=f"{count} peer(s) visible — ready to lock")
        else:
            self._status_label.configure(text=f"{count} peer(s) visible — need at least 5")
        already_locked = membership.locked_peer_ids is not None
        self._lock_button.configure(state=(tk.NORMAL if membership.can_lock() and not already_locked else tk.DISABLED))
