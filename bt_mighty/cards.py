"""Pure card/deck model for Mighty (마이티). No I/O, no game rules here."""

from __future__ import annotations

import random
from dataclasses import dataclass
from enum import Enum
from typing import List, Optional, Sequence, Tuple


class Suit(Enum):
    CLUBS = "C"
    DIAMONDS = "D"
    HEARTS = "H"
    SPADES = "S"

    @property
    def is_red(self) -> bool:
        return self in (Suit.DIAMONDS, Suit.HEARTS)


class Rank(Enum):
    TWO = 2
    THREE = 3
    FOUR = 4
    FIVE = 5
    SIX = 6
    SEVEN = 7
    EIGHT = 8
    NINE = 9
    TEN = 10
    JACK = 11
    QUEEN = 12
    KING = 13
    ACE = 14

    @property
    def label(self) -> str:
        return {
            Rank.JACK: "J",
            Rank.QUEEN: "Q",
            Rank.KING: "K",
            Rank.ACE: "A",
        }.get(self, str(self.value))


# Ranks worth one "face"/scoring point each: 10, J, Q, K, A (5 ranks x 4 suits = 20 points).
POINT_RANKS = frozenset({Rank.TEN, Rank.JACK, Rank.QUEEN, Rank.KING, Rank.ACE})
TOTAL_POINTS_IN_DECK = 20


@dataclass(frozen=True, eq=True)
class Card:
    """A playing card, or the Joker when suit/rank are both None."""

    suit: Optional[Suit]
    rank: Optional[Rank]

    @classmethod
    def joker(cls) -> "Card":
        return cls(suit=None, rank=None)

    @classmethod
    def of(cls, suit: Suit, rank: Rank) -> "Card":
        return cls(suit=suit, rank=rank)

    @property
    def is_joker(self) -> bool:
        return self.suit is None and self.rank is None

    @property
    def is_point_card(self) -> bool:
        return not self.is_joker and self.rank in POINT_RANKS

    def to_dict(self) -> dict:
        if self.is_joker:
            return {"joker": True}
        return {"suit": self.suit.value, "rank": self.rank.value}

    @classmethod
    def from_dict(cls, data: dict) -> "Card":
        if data.get("joker"):
            return cls.joker()
        return cls(suit=Suit(data["suit"]), rank=Rank(data["rank"]))

    def __str__(self) -> str:
        if self.is_joker:
            return "JOKER"
        return f"{self.suit.value}{self.rank.label}"

    def __repr__(self) -> str:
        return f"Card({self})"


_RANK_BY_LABEL = {rank.label: rank for rank in Rank}


def parse_card_code(code: str) -> Card:
    """Parse a short human-typed code like 'SA' (spade Ace), 'C2' (club 2),
    'H10' (heart ten), or 'JOKER'. Used by the kitty screen's "call a card"
    friend-selection UI, which needs to name any of the 53 cards."""
    code = code.strip().upper()
    if code == "JOKER":
        return Card.joker()
    if len(code) < 2:
        raise ValueError(f"Invalid card code: {code!r}")
    try:
        suit = Suit(code[0])
    except ValueError:
        raise ValueError(f"Invalid suit in card code: {code!r}") from None
    rank_label = code[1:]
    if rank_label not in _RANK_BY_LABEL:
        raise ValueError(f"Invalid rank in card code: {code!r}")
    return Card.of(suit, _RANK_BY_LABEL[rank_label])


def full_deck() -> List[Card]:
    """The 53-card Mighty deck: standard 52 cards + 1 Joker."""
    deck = [Card.of(suit, rank) for suit in Suit for rank in Rank]
    deck.append(Card.joker())
    return deck


def deal_from(cards: Sequence[Card], num_players: int = 5, hand_size: int = 10) -> Tuple[List[List[Card]], List[Card]]:
    """Split an already-ordered list of cards into `num_players` hands of
    `hand_size` cards each, plus a kitty of whatever remains.

    This is the deterministic seam used by tests (and by a real dealer after
    shuffling): no randomness happens here.
    """
    needed = num_players * hand_size
    if len(cards) < needed:
        raise ValueError(f"Not enough cards: need at least {needed}, got {len(cards)}")
    hands = [list(cards[i * hand_size:(i + 1) * hand_size]) for i in range(num_players)]
    kitty = list(cards[needed:])
    return hands, kitty


def deal(rng: Optional[random.Random] = None, num_players: int = 5, hand_size: int = 10) -> Tuple[List[List[Card]], List[Card]]:
    """Shuffle a fresh full deck and deal it. Pass an explicit `rng` for
    reproducibility (e.g. `random.Random(seed)`); a real dealer would use an
    unseeded `random.Random()` (or the module-level `random` functions)."""
    cards = full_deck()
    (rng or random).shuffle(cards)
    return deal_from(cards, num_players=num_players, hand_size=hand_size)
