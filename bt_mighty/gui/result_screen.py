from __future__ import annotations

import tkinter as tk

from bt_mighty.game import NextHandAckAction


class ResultScreen(tk.Frame):
    def __init__(self, master, app):
        super().__init__(master)
        self.app = app

        tk.Label(self, text="Hand Result", font=("", 14, "bold")).pack(pady=6)
        self._summary_label = tk.Label(self, text="", justify=tk.LEFT)
        self._summary_label.pack(pady=6)

        self._score_box = tk.Listbox(self, height=6)
        self._score_box.pack(fill=tk.X, padx=8, pady=4)

        self._ack_button = tk.Button(self, text="Ready for next hand", command=self._ack)
        self._ack_button.pack(pady=8)
        self._status_label = tk.Label(self, text="")
        self._status_label.pack()

    def refresh(self) -> None:
        state = self.app.game_sync.state
        result = state.last_hand_result
        if result is None:
            return

        outcome = "SUCCESS" if result["success"] else "FAILED"
        declarer_name = state.players[result["declarer_seat"]].name
        friend_name = state.players[result["friend_seat"]].name if result["friend_seat"] is not None else "(no friend)"
        doublings = ", ".join(result["doublings"]) or "none"
        self._summary_label.configure(text=(
            f"Declarer {declarer_name} + friend {friend_name}: {outcome}\n"
            f"Captured {result['points_captured']} points, base score {result['base_score']}, "
            f"doublings: {doublings} (x{result['multiplier']}) -> {result['final_score']}"
        ))

        self._score_box.delete(0, tk.END)
        for seat in range(5):
            delta = result["deltas"].get(seat, 0)
            self._score_box.insert(tk.END, f"{state.players[seat].name}: {state.scores.get(seat, 0)} ({delta:+d} this hand)")

        my_seat = self.app.game_sync.my_seat
        already_acked = my_seat is not None and my_seat in state.hand_complete_acks
        self._ack_button.configure(state=(tk.DISABLED if my_seat is None or already_acked else tk.NORMAL))
        if my_seat is None:
            self._status_label.configure(text="Observing.")
        else:
            self._status_label.configure(text=f"{len(state.hand_complete_acks)}/5 ready for next hand.")

    def _ack(self) -> None:
        self.app.game_sync.propose_action(NextHandAckAction())
