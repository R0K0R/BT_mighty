"""Two flooded ballots: who observes (only if the group is >5), and who
bids first. Every peer tallies the same replicated ballots independently —
this screen just casts this peer's votes and displays the converged result."""

from __future__ import annotations

import tkinter as tk


class VoteScreen(tk.Frame):
    def __init__(self, master, app):
        super().__init__(master)
        self.app = app
        self._observer_vars = {}
        self._first_bidder_var = tk.StringVar(value="")
        self._built_for_locked = None

        tk.Label(self, text="Vote", font=("", 14, "bold")).pack(pady=6)
        self._container = tk.Frame(self)
        self._container.pack(fill=tk.BOTH, expand=True, padx=8, pady=8)
        self._status_label = tk.Label(self, text="", justify=tk.LEFT)
        self._status_label.pack(pady=4)

    def refresh(self) -> None:
        ballots = self.app.ballots
        locked = ballots.locked_peer_ids
        if locked is None:
            return
        if self._built_for_locked != tuple(locked):
            self._build(locked)
            self._built_for_locked = tuple(locked)

        if ballots.result is not None:
            self._status_label.configure(text=self._result_text(ballots.result))

    def _build(self, locked) -> None:
        for child in self._container.winfo_children():
            child.destroy()
        app = self.app
        names = {pid: app.membership.roster[pid].display_name for pid in locked}

        num_observers = app.ballots.num_observers
        if num_observers > 0:
            tk.Label(self._container, text=f"Nominate {num_observers} observer(s):").pack(anchor=tk.W)
            self._observer_vars = {pid: tk.BooleanVar(value=False) for pid in locked}
            for pid in locked:
                tk.Checkbutton(self._container, text=names[pid], variable=self._observer_vars[pid]).pack(anchor=tk.W)
            tk.Button(self._container, text="Submit observer nominations", command=self._submit_observer_vote).pack(pady=6)

        tk.Label(self._container, text="Who bids first?").pack(anchor=tk.W, pady=(10, 0))
        self._first_bidder_var = tk.StringVar(value="")
        for pid in locked:
            tk.Radiobutton(self._container, text=names[pid], variable=self._first_bidder_var, value=pid).pack(anchor=tk.W)
        tk.Button(self._container, text="Submit first-bidder vote", command=self._submit_first_bidder_vote).pack(pady=6)

    def _submit_observer_vote(self) -> None:
        nominees = [pid for pid, var in self._observer_vars.items() if var.get()]
        try:
            self.app.ballots.cast_observer_vote(nominees)
        except ValueError as exc:
            self._status_label.configure(text=str(exc))

    def _submit_first_bidder_vote(self) -> None:
        candidate = self._first_bidder_var.get()
        if not candidate:
            self._status_label.configure(text="Pick a candidate first.")
            return
        self.app.ballots.cast_first_bidder_vote(candidate)

    def _result_text(self, tally) -> str:
        names = {pid: entry.display_name for pid, entry in self.app.membership.roster.items()}
        observer_names = ", ".join(names.get(pid, pid) for pid in tally.observers) or "none"
        first_bidder_name = names.get(tally.first_bidder_peer_id, tally.first_bidder_peer_id)
        return f"Result — observers: {observer_names}. First bidder: {first_bidder_name}."
