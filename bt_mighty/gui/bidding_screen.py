from __future__ import annotations

import tkinter as tk

from bt_mighty import rules
from bt_mighty.cards import Suit
from bt_mighty.game import ActionError, BidAction


class BiddingScreen(tk.Frame):
    def __init__(self, master, app):
        super().__init__(master)
        self.app = app

        tk.Label(self, text="Bidding", font=("", 14, "bold")).pack(pady=6)
        self._history_box = tk.Listbox(self, height=6)
        self._history_box.pack(fill=tk.X, padx=8)

        self._controls = tk.Frame(self)
        self._controls.pack(pady=10)
        self._number_var = tk.IntVar(value=rules.MIN_BID)
        tk.Spinbox(self._controls, from_=rules.MIN_BID, to=rules.MAX_BID, textvariable=self._number_var, width=4).pack(side=tk.LEFT, padx=2)
        self._trump_var = tk.StringVar(value="NONE")
        for label, value in [("♣", "C"), ("♦", "D"), ("♥", "H"), ("♠", "S"), ("No-trump", "NONE")]:
            tk.Radiobutton(self._controls, text=label, variable=self._trump_var, value=value).pack(side=tk.LEFT)
        self._bid_button = tk.Button(self._controls, text="Bid", command=self._bid)
        self._bid_button.pack(side=tk.LEFT, padx=6)
        self._pass_button = tk.Button(self._controls, text="Pass", command=self._pass)
        self._pass_button.pack(side=tk.LEFT)

        self._status_label = tk.Label(self, text="")
        self._status_label.pack(pady=4)

    def refresh(self) -> None:
        state = self.app.game_sync.state
        self._history_box.delete(0, tk.END)
        for b in state.bids:
            seat_name = state.players[b.seat].name
            if b.is_pass:
                self._history_box.insert(tk.END, f"{seat_name}: pass")
            else:
                trump_label = "no-trump" if b.trump is None else b.trump.value
                self._history_box.insert(tk.END, f"{seat_name}: {b.number} {trump_label}")

        my_seat = self.app.game_sync.my_seat
        is_my_turn = my_seat is not None and my_seat == state.current_bidder_seat
        state_flag = tk.NORMAL if is_my_turn else tk.DISABLED
        self._bid_button.configure(state=state_flag)
        self._pass_button.configure(state=state_flag)

        if is_my_turn:
            self._status_label.configure(text="Your turn to bid.")
        elif my_seat is None:
            self._status_label.configure(text=f"Observing — waiting for seat {state.current_bidder_seat}.")
        else:
            self._status_label.configure(text=f"Waiting for seat {state.current_bidder_seat}...")

    def _bid(self) -> None:
        trump_code = self._trump_var.get()
        trump = None if trump_code == "NONE" else Suit(trump_code)
        try:
            self.app.game_sync.propose_action(BidAction(number=self._number_var.get(), trump=trump))
        except ActionError as exc:
            self._status_label.configure(text=str(exc))

    def _pass(self) -> None:
        try:
            self.app.game_sync.propose_action(BidAction(is_pass=True))
        except ActionError as exc:
            self._status_label.configure(text=str(exc))
