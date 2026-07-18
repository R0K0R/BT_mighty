"""Trick-play table: own hand (blank for observers — no controls rendered
at all for them, redundant with the engine-level block but avoids a
confusing round-trip for an accidental click), the current trick, and a
running scoreboard."""

from __future__ import annotations

import tkinter as tk

from bt_mighty import rules
from bt_mighty.cards import Suit
from bt_mighty.game import ActionError, PlayCardAction, current_turn_seat
from bt_mighty.gui.widgets import CardButton


class TableScreen(tk.Frame):
    def __init__(self, master, app):
        super().__init__(master)
        self.app = app

        top = tk.Frame(self)
        top.pack(fill=tk.X, padx=8, pady=6)
        self._info_label = tk.Label(top, text="", justify=tk.LEFT, anchor=tk.W)
        self._info_label.pack(side=tk.LEFT)
        self._score_label = tk.Label(top, text="", justify=tk.LEFT, anchor=tk.E)
        self._score_label.pack(side=tk.RIGHT)

        tk.Label(self, text="Current trick:").pack(anchor=tk.W, padx=8)
        self._trick_frame = tk.Frame(self)
        self._trick_frame.pack(pady=10)

        joker_row = tk.Frame(self)
        joker_row.pack()
        tk.Label(joker_row, text="If leading the Joker, declare suit:").pack(side=tk.LEFT)
        self._joker_suit_var = tk.StringVar(value="C")
        for label, value in [("♣", "C"), ("♦", "D"), ("♥", "H"), ("♠", "S")]:
            tk.Radiobutton(joker_row, text=label, variable=self._joker_suit_var, value=value).pack(side=tk.LEFT)

        tk.Label(self, text="Your hand:").pack(anchor=tk.W, padx=8, pady=(10, 0))
        self._hand_frame = tk.Frame(self)
        self._hand_frame.pack(pady=8)

        self._status_label = tk.Label(self, text="")
        self._status_label.pack(pady=4)

    def refresh(self) -> None:
        state = self.app.game_sync.state
        my_seat = self.app.game_sync.my_seat

        trump_label = "no-trump" if state.final_bid.trump is None else state.final_bid.trump.value
        self._info_label.configure(text=(
            f"Trump: {trump_label}   Bid: {state.final_bid.number} (declarer seat {state.declarer_seat})\n"
            f"Trick {len(state.tricks_played) + 1}/10   Friend revealed: {state.friend_revealed}"
            + (f" (seat {state.friend_seat})" if state.friend_revealed and state.friend_seat is not None else "")
        ))
        self._score_label.configure(text="\n".join(
            f"{state.players[s].name}: {state.scores.get(s, 0)}" for s in range(5)
        ))

        for child in self._trick_frame.winfo_children():
            child.destroy()
        if state.current_trick is not None:
            for seat, card in state.current_trick.plays:
                col = tk.Frame(self._trick_frame)
                col.pack(side=tk.LEFT, padx=6)
                tk.Label(col, text=state.players[seat].name).pack()
                CardButton(col, card, enabled=False).pack()

        for child in self._hand_frame.winfo_children():
            child.destroy()

        if my_seat is None:
            self._status_label.configure(text="Observing — no hand.")
            return

        hand = state.players[my_seat].hand
        is_my_turn = state.current_trick is not None and my_seat == current_turn_seat(state)
        legal = []
        if is_my_turn:
            trick = state.current_trick
            led_suit = None
            if trick.plays:
                led_suit = rules.get_led_suit(trick.plays[0][1], trick.declared_suit)
            legal = rules.compute_legal_plays(
                hand, trick.plays, state.final_bid.trump, state.mighty_card, state.joker_call_card,
                trick.is_first_trick, trick.is_last_trick, led_suit,
            )

        for card in hand:
            enabled = is_my_turn and card in legal
            CardButton(self._hand_frame, card, command=(lambda c=card: self._play(c)) if enabled else None, enabled=enabled).pack(side=tk.LEFT, padx=2)

        if is_my_turn:
            self._status_label.configure(text="Your turn — click a card to play it.")
        else:
            waiting_seat = current_turn_seat(state) if state.current_trick is not None else None
            self._status_label.configure(text=f"Waiting for seat {waiting_seat}..." if waiting_seat is not None else "")

    def _play(self, card) -> None:
        declared_suit = None
        trick = self.app.game_sync.state.current_trick
        if card.is_joker and trick is not None and not trick.plays:
            declared_suit = Suit(self._joker_suit_var.get())
        try:
            self.app.game_sync.propose_action(PlayCardAction(card=card, declared_suit=declared_suit))
        except ActionError as exc:
            self._status_label.configure(text=str(exc))
