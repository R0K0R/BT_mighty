from __future__ import annotations

import tkinter as tk

from bt_mighty.cards import Suit, parse_card_code
from bt_mighty.game import ActionError, FriendDeclareAction, FriendMethod, KittyDiscardAction
from bt_mighty.gui.widgets import CardButton


class KittyScreen(tk.Frame):
    def __init__(self, master, app):
        super().__init__(master)
        self.app = app
        self._selected_discards = set()
        self._built_hand_key = None

        tk.Label(self, text="Kitty Exchange", font=("", 14, "bold")).pack(pady=6)

        self._hand_frame = tk.Frame(self)
        self._hand_frame.pack(pady=8)

        trump_row = tk.Frame(self)
        trump_row.pack(pady=4)
        tk.Label(trump_row, text="Trump:").pack(side=tk.LEFT)
        self._trump_var = tk.StringVar(value="KEEP")
        for label, value in [("Keep", "KEEP"), ("♣", "C"), ("♦", "D"), ("♥", "H"), ("♠", "S"), ("No-trump", "NONE")]:
            tk.Radiobutton(trump_row, text=label, variable=self._trump_var, value=value).pack(side=tk.LEFT)
        tk.Button(self, text="Confirm discard & trump", command=self._confirm_discard).pack(pady=4)

        friend_row = tk.Frame(self)
        friend_row.pack(pady=8)
        tk.Label(friend_row, text="Friend:").pack(side=tk.LEFT)
        self._friend_var = tk.StringVar(value=FriendMethod.NO_FRIEND.value)
        for label, value in [
            ("Call a card", FriendMethod.CALL_CARD.value),
            ("First trick", FriendMethod.FIRST_TRICK.value),
            ("No friend (solo)", FriendMethod.NO_FRIEND.value),
        ]:
            tk.Radiobutton(friend_row, text=label, variable=self._friend_var, value=value).pack(side=tk.LEFT)
        self._call_card_entry = tk.Entry(friend_row, width=8)
        self._call_card_entry.insert(0, "SA")
        self._call_card_entry.pack(side=tk.LEFT, padx=4)
        tk.Button(self, text="Confirm friend & start play", command=self._confirm_friend).pack(pady=4)

        self._status_label = tk.Label(self, text="", justify=tk.LEFT)
        self._status_label.pack(pady=4)

    def refresh(self) -> None:
        state = self.app.game_sync.state
        my_seat = self.app.game_sync.my_seat
        if my_seat != state.declarer_seat:
            for child in self._hand_frame.winfo_children():
                child.destroy()
            self._built_hand_key = None
            name = state.players[state.declarer_seat].name
            self._status_label.configure(text=f"Waiting for declarer ({name}) to exchange the kitty...")
            return

        hand = state.players[my_seat].hand
        hand_key = tuple(hand)
        if hand_key != self._built_hand_key:
            self._build_hand(hand)
            self._built_hand_key = hand_key

        if not state.kitty_discarded:
            self._status_label.configure(text=f"Select 3 cards to discard ({len(self._selected_discards)}/3 selected).")
        else:
            self._status_label.configure(text="Kitty exchanged — choose a friend method and confirm.")

    def _build_hand(self, hand, reset_selection: bool = True) -> None:
        if reset_selection:
            self._selected_discards = set()
        for child in self._hand_frame.winfo_children():
            child.destroy()
        for card in hand:
            btn = CardButton(self._hand_frame, card, command=lambda c=card: self._toggle_discard(c))
            if card in self._selected_discards:
                btn.configure(relief=tk.SUNKEN)
            btn.pack(side=tk.LEFT, padx=2)

    def _toggle_discard(self, card) -> None:
        if card in self._selected_discards:
            self._selected_discards.discard(card)
        elif len(self._selected_discards) < 3:
            self._selected_discards.add(card)
        hand = self.app.game_sync.state.players[self.app.game_sync.my_seat].hand
        self._build_hand(hand, reset_selection=False)
        self.refresh()

    def _confirm_discard(self) -> None:
        if len(self._selected_discards) != 3:
            self._status_label.configure(text="Select exactly 3 cards first.")
            return
        trump_code = self._trump_var.get()
        trump_changed = trump_code != "KEEP"
        new_trump = None
        if trump_changed:
            new_trump = None if trump_code == "NONE" else Suit(trump_code)
        try:
            self.app.game_sync.propose_action(KittyDiscardAction(
                discards=list(self._selected_discards), new_trump=new_trump, trump_changed=trump_changed,
            ))
        except ActionError as exc:
            self._status_label.configure(text=str(exc))

    def _confirm_friend(self) -> None:
        method = FriendMethod(self._friend_var.get())
        call_card = None
        if method == FriendMethod.CALL_CARD:
            try:
                call_card = parse_card_code(self._call_card_entry.get())
            except ValueError as exc:
                self._status_label.configure(text=str(exc))
                return
        try:
            self.app.game_sync.propose_action(FriendDeclareAction(method=method, call_card=call_card))
        except ActionError as exc:
            self._status_label.configure(text=str(exc))
