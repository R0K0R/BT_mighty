"""Mighty (마이티) rules: special-card resolution, legal-play computation,
trick-winner determination, bid comparison, and scoring.

Pure functions only — no socket or tkinter imports, no mutable global state.
Everything here operates on plain values (Card, Suit, seat ints) rather than
on bt_mighty.game's dataclasses, so it has no dependency on game.py (game.py
depends on this module, not the other way around).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

from bt_mighty.cards import Card, Rank, Suit, TOTAL_POINTS_IN_DECK

# A trick's plays, in play order: (seat, card). trick_plays[0] is the lead.
TrickPlays = Sequence[Tuple[int, Card]]


# --------------------------------------------------------------------------
# Special cards
# --------------------------------------------------------------------------

def get_mighty_card(trump: Optional[Suit]) -> Card:
    """The Mighty: spade Ace, or diamond Ace if spades are trump."""
    if trump == Suit.SPADES:
        return Card.of(Suit.DIAMONDS, Rank.ACE)
    return Card.of(Suit.SPADES, Rank.ACE)


def get_joker_call_card(trump: Optional[Suit]) -> Card:
    """The Ripper / Joker Call: club 3, or spade 3 if clubs are trump."""
    if trump == Suit.CLUBS:
        return Card.of(Suit.SPADES, Rank.THREE)
    return Card.of(Suit.CLUBS, Rank.THREE)


def get_led_suit(lead_card: Card, declared_suit: Optional[Suit] = None) -> Optional[Suit]:
    """The suit players must follow this trick. An ordinary (or Mighty) lead
    card's own suit; the Joker has no suit of its own, so leading it requires
    the leader to declare one."""
    if lead_card.is_joker:
        return declared_suit
    return lead_card.suit


def joker_is_neutralized(trick_plays: TrickPlays, joker_call: Card, is_first_trick: bool, is_last_trick: bool) -> bool:
    """The Joker loses its trick-winning power when played to the first or
    last trick of the hand, or when the Ripper (Joker Call) was led this
    trick (in which case the Joker holder is forced to play it as a low card
    — see compute_legal_plays)."""
    if is_first_trick or is_last_trick:
        return True
    if trick_plays and trick_plays[0][1] == joker_call:
        return True
    return False


# --------------------------------------------------------------------------
# Legal plays
# --------------------------------------------------------------------------

def compute_legal_plays(
    hand: Sequence[Card],
    trick_plays: TrickPlays,
    trump: Optional[Suit],
    mighty: Card,
    joker_call: Card,
    is_first_trick: bool,
    is_last_trick: bool,
    led_suit: Optional[Suit] = None,
) -> List[Card]:
    """Which cards in `hand` may legally be played next.

    `is_last_trick` is accepted for symmetry with joker_is_neutralized but
    doesn't affect legality (only affects whether a played Joker wins) — kept
    as a parameter so callers don't need two different call signatures.
    """
    del is_last_trick  # legality-irrelevant; see docstring

    joker = Card.joker()

    if not trick_plays:
        # Leading this trick.
        candidates = list(hand)
        if is_first_trick:
            candidates = [c for c in candidates if not c.is_joker]
            if trump is not None:
                non_trump = [c for c in candidates if c.suit != trump]
                if non_trump:
                    candidates = non_trump
                # else: hand is all trump (after removing the Joker) — trump lead is allowed.
        return candidates

    # Following.
    ripper_led = trick_plays[0][1] == joker_call
    if ripper_led and joker in hand:
        forced = [joker]
        if mighty in hand:
            forced.append(mighty)
        return forced

    suited = [c for c in hand if not c.is_joker and c.suit == led_suit]
    if not suited:
        return list(hand)  # void of the led suit — anything is legal

    legal = list(suited)
    if mighty in hand and mighty not in legal:
        legal.append(mighty)
    if joker in hand and joker not in legal:
        legal.append(joker)
    return legal


# --------------------------------------------------------------------------
# Trick resolution
# --------------------------------------------------------------------------

def determine_trick_winner(
    trick_plays: TrickPlays,
    trump: Optional[Suit],
    mighty: Card,
    joker_call: Card,
    led_suit: Optional[Suit],
    is_first_trick: bool,
    is_last_trick: bool,
) -> int:
    """Returns the seat that wins this (complete) trick."""
    for seat, card in trick_plays:
        if card == mighty:
            return seat

    if not joker_is_neutralized(trick_plays, joker_call, is_first_trick, is_last_trick):
        for seat, card in trick_plays:
            if card.is_joker:
                return seat

    if trump is not None:
        trump_plays = [(seat, card) for seat, card in trick_plays if not card.is_joker and card.suit == trump]
        if trump_plays:
            return max(trump_plays, key=lambda sc: sc[1].rank.value)[0]

    suited_plays = [(seat, card) for seat, card in trick_plays if not card.is_joker and card.suit == led_suit]
    if not suited_plays:
        # Degenerate case: the lead was the Joker (declared a suit nobody
        # else — and no trump was played either) held. The leader wins by
        # default.
        return trick_plays[0][0]
    return max(suited_plays, key=lambda sc: sc[1].rank.value)[0]


# --------------------------------------------------------------------------
# Bidding
# --------------------------------------------------------------------------

MIN_BID = 13
MAX_BID = 20


def is_valid_bid_number(number: int) -> bool:
    return MIN_BID <= number <= MAX_BID


def compare_bids(a_number: int, a_trump: Optional[Suit], b_number: int, b_trump: Optional[Suit]) -> int:
    """Positive if bid A outranks bid B, negative if B outranks A, 0 if equal
    (equal should never actually occur in valid sequential bidding)."""
    if a_number != b_number:
        return a_number - b_number
    a_is_no_trump = a_trump is None
    b_is_no_trump = b_trump is None
    if a_is_no_trump == b_is_no_trump:
        return 0
    return 1 if a_is_no_trump else -1


def bid_outranks_previous(
    number: int,
    trump: Optional[Suit],
    prev_number: Optional[int],
    prev_trump: Optional[Suit],
) -> bool:
    if not is_valid_bid_number(number):
        return False
    if prev_number is None:
        return True
    return compare_bids(number, trump, prev_number, prev_trump) > 0


def kitty_trump_change_cost(old_trump: Optional[Suit], new_trump: Optional[Suit]) -> int:
    """Bid-point cost of changing the declared trump during kitty exchange:
    0 if unchanged, +1 trump-to-different-trump, +2 to/from no-trump. This is
    the simplified rule documented in the project plan (real house rules vary)."""
    if old_trump == new_trump:
        return 0
    if old_trump is None or new_trump is None:
        return 2
    return 1


# --------------------------------------------------------------------------
# Scoring
# --------------------------------------------------------------------------

@dataclass
class ScoreResult:
    success: bool
    base_score: int
    multiplier: int
    final_score: int
    doublings: List[str] = field(default_factory=list)
    deltas: Dict[int, int] = field(default_factory=dict)  # seat -> score delta


def score_hand(
    bid_number: int,
    bid_trump: Optional[Suit],
    points_captured: int,
    declarer_seat: int,
    friend_seat: Optional[int],
    player_seats: Sequence[int],
) -> ScoreResult:
    """Compute the score swing for one hand.

    Doubling conditions (each x2, multiplied together — the documented
    simplification, since real house rules vary on how these stack):
    - no-trump contract
    - no-friend (solo) declarer
    - "run": declarer's team captured all 20 points
    - "back-run": declarer's team captured 9 or fewer points (opponents >= 11)

    No-friend distribution: since there's no friend to share with, the
    declarer alone pays/collects `final_score` to/from each opponent
    individually (rather than 2x/1x split with a friend).
    """
    success = points_captured >= bid_number
    if success:
        base = 2 * (bid_number - MIN_BID) + (points_captured - bid_number)
    else:
        base = bid_number - points_captured

    doublings: List[str] = []
    multiplier = 1
    no_friend = friend_seat is None

    if bid_trump is None:
        doublings.append("no_trump")
        multiplier *= 2
    if no_friend:
        doublings.append("no_friend")
        multiplier *= 2
    if points_captured == TOTAL_POINTS_IN_DECK:
        doublings.append("run")
        multiplier *= 2
    if points_captured <= TOTAL_POINTS_IN_DECK - 11:
        doublings.append("back_run")
        multiplier *= 2

    final = base * multiplier

    opponents = [s for s in player_seats if s != declarer_seat and s != friend_seat]
    deltas: Dict[int, int] = {}
    if success:
        for s in opponents:
            deltas[s] = -final
        if no_friend:
            deltas[declarer_seat] = final * len(opponents)
        else:
            deltas[declarer_seat] = final * 2
            deltas[friend_seat] = final
    else:
        for s in opponents:
            deltas[s] = final
        if no_friend:
            deltas[declarer_seat] = -final * len(opponents)
        else:
            deltas[declarer_seat] = -final * 2
            deltas[friend_seat] = -final

    return ScoreResult(
        success=success,
        base_score=base,
        multiplier=multiplier,
        final_score=final,
        doublings=doublings,
        deltas=deltas,
    )
