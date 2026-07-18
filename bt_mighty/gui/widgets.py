"""Small tkinter widget helpers. No image assets — plain text is enough for
a toy project ("SA" for spade Ace, "JOKER" for the joker, etc.)."""

from __future__ import annotations

import tkinter as tk

from bt_mighty.cards import Card, Suit

RED_SUITS = (Suit.DIAMONDS, Suit.HEARTS)


def card_label(card: Card) -> str:
    return str(card)


def card_color(card: Card) -> str:
    if card.is_joker:
        return "purple"
    return "red" if card.suit in RED_SUITS else "black"


class CardButton(tk.Button):
    def __init__(self, master, card: Card, command=None, enabled: bool = True, **kwargs):
        self.card = card
        super().__init__(
            master,
            text=card_label(card),
            fg=card_color(card),
            width=5,
            font=("Courier", 12, "bold"),
            command=command,
            state=(tk.NORMAL if enabled else tk.DISABLED),
            **kwargs,
        )
