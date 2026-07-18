"""Mighty (마이티) game state machine.

Pure Python: no socket or tkinter imports. `validate_and_apply` is the single
dispatch function every peer (and the local player) calls to advance state —
it either raises ActionError (illegal action, state unchanged) or returns the
new GameState. This module is the sole source of truth for what's legal;
network code merely decides *when* to call it.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from enum import Enum, auto
from typing import Dict, List, Optional, Sequence, Tuple

from bt_mighty import rules
from bt_mighty.cards import Card, Suit

NUM_PLAYERS = 5
HAND_SIZE = 10


class ActionError(Exception):
    """Raised by validate_and_apply when an action is illegal for the current
    state. The state is never mutated when this is raised."""


class Phase(Enum):
    LOBBY = auto()          # placeholder; membership/voting happens outside game.py
    DEALING = auto()        # waiting for the dealer's DealAction
    BIDDING = auto()
    KITTY_EXCHANGE = auto()
    TRICK_PLAY = auto()
    SCORING = auto()        # transient — see _resolve_trick, never lingers
    HAND_COMPLETE = auto()  # waiting for all 5 NextHandAckActions


class FriendMethod(Enum):
    CALL_CARD = "call_card"
    FIRST_TRICK = "first_trick"
    NO_FRIEND = "no_friend"


# --------------------------------------------------------------------------
# State
# --------------------------------------------------------------------------

@dataclass
class PlayerState:
    seat: int
    name: str
    hand: List[Card] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {"seat": self.seat, "name": self.name, "hand": [c.to_dict() for c in self.hand]}

    @classmethod
    def from_dict(cls, d: dict) -> "PlayerState":
        return cls(seat=d["seat"], name=d["name"], hand=[Card.from_dict(c) for c in d["hand"]])


@dataclass
class Bid:
    seat: int
    number: Optional[int]       # None means this Bid represents a pass
    trump: Optional[Suit]       # None means no-trump
    is_pass: bool = False

    def to_dict(self) -> dict:
        return {
            "seat": self.seat,
            "number": self.number,
            "trump": self.trump.value if self.trump else None,
            "is_pass": self.is_pass,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "Bid":
        return cls(
            seat=d["seat"],
            number=d["number"],
            trump=Suit(d["trump"]) if d["trump"] else None,
            is_pass=d["is_pass"],
        )


@dataclass
class Trick:
    leader_seat: int
    plays: List[Tuple[int, Card]] = field(default_factory=list)
    winner_seat: Optional[int] = None
    is_first_trick: bool = False
    is_last_trick: bool = False
    declared_suit: Optional[Suit] = None  # set only if the leader led the Joker

    def to_dict(self) -> dict:
        return {
            "leader_seat": self.leader_seat,
            "plays": [[seat, card.to_dict()] for seat, card in self.plays],
            "winner_seat": self.winner_seat,
            "is_first_trick": self.is_first_trick,
            "is_last_trick": self.is_last_trick,
            "declared_suit": self.declared_suit.value if self.declared_suit else None,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "Trick":
        return cls(
            leader_seat=d["leader_seat"],
            plays=[(seat, Card.from_dict(c)) for seat, c in d["plays"]],
            winner_seat=d["winner_seat"],
            is_first_trick=d["is_first_trick"],
            is_last_trick=d["is_last_trick"],
            declared_suit=Suit(d["declared_suit"]) if d["declared_suit"] else None,
        )


@dataclass
class GameState:
    phase: Phase = Phase.LOBBY
    hand_number: int = 0
    dealer_seat: int = 0
    players: List[PlayerState] = field(
        default_factory=lambda: [PlayerState(seat=i, name="") for i in range(NUM_PLAYERS)]
    )
    kitty: List[Card] = field(default_factory=list)
    bids: List[Bid] = field(default_factory=list)
    current_bidder_seat: Optional[int] = None
    declarer_seat: Optional[int] = None
    final_bid: Optional[Bid] = None
    friend_method: Optional[FriendMethod] = None
    friend_call_card: Optional[Card] = None
    friend_seat: Optional[int] = None
    friend_revealed: bool = False
    kitty_discarded: bool = False
    discarded: List[Card] = field(default_factory=list)
    tricks_played: List[Trick] = field(default_factory=list)
    current_trick: Optional[Trick] = None
    current_leader_seat: Optional[int] = None
    scores: Dict[int, int] = field(default_factory=lambda: {i: 0 for i in range(NUM_PLAYERS)})
    hand_complete_acks: List[int] = field(default_factory=list)
    last_hand_result: Optional[dict] = None

    # -- derived / convenience --

    @property
    def mighty_card(self) -> Card:
        trump = self.final_bid.trump if self.final_bid else None
        return rules.get_mighty_card(trump)

    @property
    def joker_call_card(self) -> Card:
        trump = self.final_bid.trump if self.final_bid else None
        return rules.get_joker_call_card(trump)

    @classmethod
    def new_game(cls, player_names: Sequence[str], dealer_seat: int = 0) -> "GameState":
        """Construct a fresh game ready for the first DealAction. Player/seat
        assignment is decided outside game.py (network membership + voting);
        this just wires the result into a GameState."""
        if len(player_names) != NUM_PLAYERS:
            raise ValueError(f"Mighty needs exactly {NUM_PLAYERS} players, got {len(player_names)}")
        return cls(
            phase=Phase.DEALING,
            hand_number=1,
            dealer_seat=dealer_seat,
            players=[PlayerState(seat=i, name=name) for i, name in enumerate(player_names)],
        )

    def to_dict(self) -> dict:
        return {
            "phase": self.phase.name,
            "hand_number": self.hand_number,
            "dealer_seat": self.dealer_seat,
            "players": [p.to_dict() for p in self.players],
            "kitty": [c.to_dict() for c in self.kitty],
            "bids": [b.to_dict() for b in self.bids],
            "current_bidder_seat": self.current_bidder_seat,
            "declarer_seat": self.declarer_seat,
            "final_bid": self.final_bid.to_dict() if self.final_bid else None,
            "friend_method": self.friend_method.value if self.friend_method else None,
            "friend_call_card": self.friend_call_card.to_dict() if self.friend_call_card else None,
            "friend_seat": self.friend_seat,
            "friend_revealed": self.friend_revealed,
            "kitty_discarded": self.kitty_discarded,
            "discarded": [c.to_dict() for c in self.discarded],
            "tricks_played": [t.to_dict() for t in self.tricks_played],
            "current_trick": self.current_trick.to_dict() if self.current_trick else None,
            "current_leader_seat": self.current_leader_seat,
            "scores": dict(self.scores),
            "hand_complete_acks": list(self.hand_complete_acks),
            "last_hand_result": self.last_hand_result,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "GameState":
        return cls(
            phase=Phase[d["phase"]],
            hand_number=d["hand_number"],
            dealer_seat=d["dealer_seat"],
            players=[PlayerState.from_dict(p) for p in d["players"]],
            kitty=[Card.from_dict(c) for c in d["kitty"]],
            bids=[Bid.from_dict(b) for b in d["bids"]],
            current_bidder_seat=d["current_bidder_seat"],
            declarer_seat=d["declarer_seat"],
            final_bid=Bid.from_dict(d["final_bid"]) if d["final_bid"] else None,
            friend_method=FriendMethod(d["friend_method"]) if d["friend_method"] else None,
            friend_call_card=Card.from_dict(d["friend_call_card"]) if d["friend_call_card"] else None,
            friend_seat=d["friend_seat"],
            friend_revealed=d["friend_revealed"],
            kitty_discarded=d["kitty_discarded"],
            discarded=[Card.from_dict(c) for c in d["discarded"]],
            tricks_played=[Trick.from_dict(t) for t in d["tricks_played"]],
            current_trick=Trick.from_dict(d["current_trick"]) if d["current_trick"] else None,
            current_leader_seat=d["current_leader_seat"],
            scores={int(k): v for k, v in d["scores"].items()},
            hand_complete_acks=list(d["hand_complete_acks"]),
            last_hand_result=d["last_hand_result"],
        )


# --------------------------------------------------------------------------
# Actions
# --------------------------------------------------------------------------

@dataclass
class DealAction:
    hands: List[List[Card]]
    kitty: List[Card]

    kind = "deal"

    def to_dict(self) -> dict:
        return {"hands": [[c.to_dict() for c in h] for h in self.hands], "kitty": [c.to_dict() for c in self.kitty]}

    @classmethod
    def from_dict(cls, d: dict) -> "DealAction":
        return cls(hands=[[Card.from_dict(c) for c in h] for h in d["hands"]], kitty=[Card.from_dict(c) for c in d["kitty"]])


@dataclass
class BidAction:
    number: Optional[int] = None
    trump: Optional[Suit] = None
    is_pass: bool = False

    kind = "bid"

    def to_dict(self) -> dict:
        return {"number": self.number, "trump": self.trump.value if self.trump else None, "is_pass": self.is_pass}

    @classmethod
    def from_dict(cls, d: dict) -> "BidAction":
        return cls(number=d["number"], trump=Suit(d["trump"]) if d["trump"] else None, is_pass=d["is_pass"])


@dataclass
class KittyDiscardAction:
    discards: List[Card]
    new_trump: Optional[Suit]
    trump_changed: bool

    kind = "kitty_discard"

    def to_dict(self) -> dict:
        return {
            "discards": [c.to_dict() for c in self.discards],
            "new_trump": self.new_trump.value if self.new_trump else None,
            "trump_changed": self.trump_changed,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "KittyDiscardAction":
        return cls(
            discards=[Card.from_dict(c) for c in d["discards"]],
            new_trump=Suit(d["new_trump"]) if d["new_trump"] else None,
            trump_changed=d["trump_changed"],
        )


@dataclass
class FriendDeclareAction:
    method: FriendMethod
    call_card: Optional[Card] = None

    kind = "friend_declare"

    def to_dict(self) -> dict:
        return {"method": self.method.value, "call_card": self.call_card.to_dict() if self.call_card else None}

    @classmethod
    def from_dict(cls, d: dict) -> "FriendDeclareAction":
        return cls(method=FriendMethod(d["method"]), call_card=Card.from_dict(d["call_card"]) if d["call_card"] else None)


@dataclass
class PlayCardAction:
    card: Card
    declared_suit: Optional[Suit] = None  # required only when leading the Joker

    kind = "play_card"

    def to_dict(self) -> dict:
        return {"card": self.card.to_dict(), "declared_suit": self.declared_suit.value if self.declared_suit else None}

    @classmethod
    def from_dict(cls, d: dict) -> "PlayCardAction":
        return cls(card=Card.from_dict(d["card"]), declared_suit=Suit(d["declared_suit"]) if d["declared_suit"] else None)


@dataclass
class NextHandAckAction:
    kind = "next_hand_ack"

    def to_dict(self) -> dict:
        return {}

    @classmethod
    def from_dict(cls, d: dict) -> "NextHandAckAction":
        return cls()


ACTION_CLASSES = {
    DealAction.kind: DealAction,
    BidAction.kind: BidAction,
    KittyDiscardAction.kind: KittyDiscardAction,
    FriendDeclareAction.kind: FriendDeclareAction,
    PlayCardAction.kind: PlayCardAction,
    NextHandAckAction.kind: NextHandAckAction,
}


def encode_action(action) -> dict:
    return {"kind": action.kind, "payload": action.to_dict()}


def decode_action(encoded: dict):
    cls = ACTION_CLASSES[encoded["kind"]]
    return cls.from_dict(encoded["payload"])


# --------------------------------------------------------------------------
# Bidding helpers
# --------------------------------------------------------------------------

def _active_bidder_seats(state: GameState) -> List[int]:
    passed = {b.seat for b in state.bids if b.is_pass}
    return [s for s in range(NUM_PLAYERS) if s not in passed]


def _current_high_bid(state: GameState) -> Optional[Bid]:
    for b in reversed(state.bids):
        if not b.is_pass:
            return b
    return None


def _next_active_seat(state: GameState, after_seat: int, active_seats: Sequence[int]) -> Optional[int]:
    if not active_seats:
        return None
    for offset in range(1, NUM_PLAYERS + 1):
        candidate = (after_seat + offset) % NUM_PLAYERS
        if candidate in active_seats:
            return candidate
    return None


# --------------------------------------------------------------------------
# Dispatch
# --------------------------------------------------------------------------

def validate_and_apply(state: GameState, seat: int, action) -> GameState:
    """The single source of truth for game-state mutation. Raises
    ActionError on any illegal action; state is a pure functional value so
    the caller's existing `state` reference is left untouched either way."""
    if isinstance(action, DealAction):
        return _apply_deal(state, seat, action)
    if isinstance(action, BidAction):
        return _apply_bid(state, seat, action)
    if isinstance(action, KittyDiscardAction):
        return _apply_kitty_discard(state, seat, action)
    if isinstance(action, FriendDeclareAction):
        return _apply_friend_declare(state, seat, action)
    if isinstance(action, PlayCardAction):
        return _apply_play_card(state, seat, action)
    if isinstance(action, NextHandAckAction):
        return _apply_next_hand_ack(state, seat, action)
    raise ActionError(f"Unknown action type: {type(action)!r}")


def _apply_deal(state: GameState, seat: int, action: DealAction) -> GameState:
    if state.phase != Phase.DEALING:
        raise ActionError(f"Cannot deal outside DEALING phase (currently {state.phase})")
    if seat != state.dealer_seat:
        raise ActionError(f"Only the dealer (seat {state.dealer_seat}) may deal, not seat {seat}")
    if len(action.hands) != NUM_PLAYERS or any(len(h) != HAND_SIZE for h in action.hands):
        raise ActionError("Deal must give exactly 5 hands of 10 cards each")
    if len(action.kitty) != 3:
        raise ActionError("Kitty must have exactly 3 cards")
    all_cards = [c for h in action.hands for c in h] + list(action.kitty)
    if len(set(all_cards)) != len(all_cards) or len(all_cards) != 53:
        raise ActionError("Dealt cards must be the 53 unique cards of the deck, dealt exactly once each")

    new_players = [replace(state.players[i], hand=list(action.hands[i])) for i in range(NUM_PLAYERS)]
    return replace(
        state,
        phase=Phase.BIDDING,
        players=new_players,
        kitty=list(action.kitty),
        bids=[],
        current_bidder_seat=state.dealer_seat,
        declarer_seat=None,
        final_bid=None,
        friend_method=None,
        friend_call_card=None,
        friend_seat=None,
        friend_revealed=False,
        kitty_discarded=False,
        discarded=[],
        tricks_played=[],
        current_trick=None,
        current_leader_seat=None,
        last_hand_result=None,
    )


def _apply_bid(state: GameState, seat: int, action: BidAction) -> GameState:
    if state.phase != Phase.BIDDING:
        raise ActionError(f"Cannot bid outside BIDDING phase (currently {state.phase})")
    active = _active_bidder_seats(state)
    if seat != state.current_bidder_seat:
        raise ActionError(f"It is seat {state.current_bidder_seat}'s turn to bid, not seat {seat}")
    if seat not in active:
        raise ActionError(f"Seat {seat} has already passed this bidding round")

    new_bid = Bid(seat=seat, number=action.number, trump=action.trump, is_pass=action.is_pass)

    if action.is_pass:
        remaining = [s for s in active if s != seat]
        new_bids = state.bids + [new_bid]
        if not remaining:
            # All 5 passed: dealmiss — redeal with the same dealer.
            return replace(
                state,
                phase=Phase.DEALING,
                bids=[],
                current_bidder_seat=None,
                players=[replace(p, hand=[]) for p in state.players],
                kitty=[],
            )
        high = _current_high_bid(state)
        if len(remaining) == 1 and high is not None and high.seat == remaining[0]:
            # Everyone else has passed on the current high bid: auction resolves.
            declarer_seat = remaining[0]
            declarer_hand = list(state.players[declarer_seat].hand) + list(state.kitty)
            new_players = [
                replace(p, hand=declarer_hand) if p.seat == declarer_seat else p
                for p in state.players
            ]
            return replace(
                state,
                bids=new_bids,
                players=new_players,
                declarer_seat=declarer_seat,
                final_bid=high,
                phase=Phase.KITTY_EXCHANGE,
                current_bidder_seat=None,
            )
        next_seat = _next_active_seat(state, seat, remaining)
        return replace(state, bids=new_bids, current_bidder_seat=next_seat)

    high = _current_high_bid(state)
    if not rules.bid_outranks_previous(
        action.number, action.trump,
        high.number if high else None, high.trump if high else None,
    ):
        raise ActionError(f"Bid {action.number}/{action.trump} does not outrank the current high bid")

    new_bids = state.bids + [new_bid]
    if len(active) == 1:
        # Nobody else is still active: bidding resolves to this seat.
        declarer_hand = list(state.players[seat].hand) + list(state.kitty)
        new_players = [
            replace(p, hand=declarer_hand) if p.seat == seat else p
            for p in state.players
        ]
        return replace(
            state,
            bids=new_bids,
            players=new_players,
            declarer_seat=seat,
            final_bid=new_bid,
            phase=Phase.KITTY_EXCHANGE,
            current_bidder_seat=None,
        )

    remaining = [s for s in active if s != seat] + [seat]
    next_seat = _next_active_seat(state, seat, remaining)
    return replace(state, bids=new_bids, current_bidder_seat=next_seat)


def _apply_kitty_discard(state: GameState, seat: int, action: KittyDiscardAction) -> GameState:
    if state.phase != Phase.KITTY_EXCHANGE:
        raise ActionError(f"Cannot exchange kitty outside KITTY_EXCHANGE phase (currently {state.phase})")
    if seat != state.declarer_seat:
        raise ActionError(f"Only the declarer (seat {state.declarer_seat}) may exchange the kitty")
    if state.kitty_discarded:
        raise ActionError("Kitty has already been exchanged this hand")
    if len(action.discards) != 3 or len(set(action.discards)) != 3:
        raise ActionError("Must discard exactly 3 distinct cards")

    declarer_hand = state.players[seat].hand
    if any(c not in declarer_hand for c in action.discards):
        raise ActionError("Discarded cards must be in the declarer's hand")

    old_trump = state.final_bid.trump
    new_number = state.final_bid.number
    if action.trump_changed:
        cost = rules.kitty_trump_change_cost(old_trump, action.new_trump)
        new_number = state.final_bid.number + cost
        if not rules.is_valid_bid_number(new_number):
            raise ActionError(f"Trump change would push the bid to {new_number}, past the maximum of {rules.MAX_BID}")

    new_hand = [c for c in declarer_hand if c not in action.discards]
    new_players = [
        replace(p, hand=new_hand) if p.seat == seat else p
        for p in state.players
    ]
    new_final_bid = replace(state.final_bid, trump=action.new_trump if action.trump_changed else old_trump, number=new_number)
    return replace(
        state,
        players=new_players,
        final_bid=new_final_bid,
        discarded=list(action.discards),
        kitty_discarded=True,
    )


def _apply_friend_declare(state: GameState, seat: int, action: FriendDeclareAction) -> GameState:
    if state.phase != Phase.KITTY_EXCHANGE:
        raise ActionError(f"Cannot declare friend outside KITTY_EXCHANGE phase (currently {state.phase})")
    if seat != state.declarer_seat:
        raise ActionError(f"Only the declarer (seat {state.declarer_seat}) may declare a friend")
    if not state.kitty_discarded:
        raise ActionError("Must exchange the kitty before declaring a friend")

    friend_call_card = None
    if action.method == FriendMethod.CALL_CARD:
        if action.call_card is None:
            raise ActionError("Must name a card when using the call-a-card friend method")
        if action.call_card in state.players[seat].hand:
            raise ActionError("Cannot call a card the declarer already holds")
        friend_call_card = action.call_card

    new_state = replace(
        state,
        friend_method=action.method,
        friend_call_card=friend_call_card,
        friend_seat=None,
        friend_revealed=(action.method == FriendMethod.NO_FRIEND),
        phase=Phase.TRICK_PLAY,
        current_trick=Trick(leader_seat=state.declarer_seat, is_first_trick=True, is_last_trick=False),
        current_leader_seat=state.declarer_seat,
    )
    return new_state


def current_turn_seat(state: GameState) -> int:
    """Which seat acts next in the current trick — public since the GUI
    needs it too (to know whether it's the local player's turn)."""
    trick = state.current_trick
    if not trick.plays:
        return trick.leader_seat
    last_seat = trick.plays[-1][0]
    return (last_seat + 1) % NUM_PLAYERS


def _apply_play_card(state: GameState, seat: int, action: PlayCardAction) -> GameState:
    if state.phase != Phase.TRICK_PLAY:
        raise ActionError(f"Cannot play a card outside TRICK_PLAY phase (currently {state.phase})")
    trick = state.current_trick
    expected_seat = current_turn_seat(state)
    if seat != expected_seat:
        raise ActionError(f"It is seat {expected_seat}'s turn to play, not seat {seat}")

    hand = state.players[seat].hand
    if action.card not in hand:
        raise ActionError("Cannot play a card not in hand")

    trump = state.final_bid.trump
    mighty = state.mighty_card
    joker_call = state.joker_call_card

    if not trick.plays and action.card.is_joker and action.declared_suit is None:
        raise ActionError("Must declare a suit when leading with the Joker")

    if trick.plays:
        led_suit = rules.get_led_suit(trick.plays[0][1], trick.declared_suit)
    else:
        led_suit = None

    legal = rules.compute_legal_plays(
        hand=hand,
        trick_plays=trick.plays,
        trump=trump,
        mighty=mighty,
        joker_call=joker_call,
        is_first_trick=trick.is_first_trick,
        is_last_trick=trick.is_last_trick,
        led_suit=led_suit,
    )
    if action.card not in legal:
        raise ActionError(f"{action.card} is not a legal play right now")

    new_hand = list(hand)
    new_hand.remove(action.card)
    new_players = [
        replace(p, hand=new_hand) if p.seat == seat else p
        for p in state.players
    ]

    new_trick = replace(trick, plays=trick.plays + [(seat, action.card)])
    if not trick.plays and action.card.is_joker:
        new_trick = replace(new_trick, declared_suit=action.declared_suit)

    new_friend_seat = state.friend_seat
    new_friend_revealed = state.friend_revealed
    if (
        state.friend_method == FriendMethod.CALL_CARD
        and not state.friend_revealed
        and state.friend_call_card is not None
        and action.card == state.friend_call_card
    ):
        new_friend_seat = seat
        new_friend_revealed = True

    state = replace(state, players=new_players, current_trick=new_trick, friend_seat=new_friend_seat, friend_revealed=new_friend_revealed)

    if len(new_trick.plays) == NUM_PLAYERS:
        state = _resolve_trick(state)

    return state


def _resolve_trick(state: GameState) -> GameState:
    trick = state.current_trick
    trump = state.final_bid.trump
    mighty = state.mighty_card
    joker_call = state.joker_call_card
    led_suit = rules.get_led_suit(trick.plays[0][1], trick.declared_suit)

    winner = rules.determine_trick_winner(
        trick_plays=trick.plays,
        trump=trump,
        mighty=mighty,
        joker_call=joker_call,
        led_suit=led_suit,
        is_first_trick=trick.is_first_trick,
        is_last_trick=trick.is_last_trick,
    )
    finished_trick = replace(trick, winner_seat=winner)
    tricks_played = state.tricks_played + [finished_trick]

    friend_seat = state.friend_seat
    friend_revealed = state.friend_revealed
    if state.friend_method == FriendMethod.FIRST_TRICK and not friend_revealed and len(tricks_played) == 1:
        friend_seat = winner
        friend_revealed = True

    state = replace(state, tricks_played=tricks_played, current_trick=None, friend_seat=friend_seat, friend_revealed=friend_revealed)

    if len(tricks_played) == HAND_SIZE:
        return _score_hand(state)

    next_trick = Trick(
        leader_seat=winner,
        is_first_trick=False,
        is_last_trick=(len(tricks_played) == HAND_SIZE - 1),
    )
    return replace(state, current_trick=next_trick, current_leader_seat=winner)


def _score_hand(state: GameState) -> GameState:
    team_seats = {state.declarer_seat}
    if state.friend_seat is not None:
        team_seats.add(state.friend_seat)

    points_captured = 0
    for trick in state.tricks_played:
        if trick.winner_seat in team_seats:
            points_captured += sum(1 for _, card in trick.plays if card.is_point_card)

    result = rules.score_hand(
        bid_number=state.final_bid.number,
        bid_trump=state.final_bid.trump,
        points_captured=points_captured,
        declarer_seat=state.declarer_seat,
        friend_seat=state.friend_seat,
        player_seats=list(range(NUM_PLAYERS)),
    )

    new_scores = dict(state.scores)
    for s, delta in result.deltas.items():
        new_scores[s] = new_scores.get(s, 0) + delta

    result_dict = {
        "points_captured": points_captured,
        "success": result.success,
        "base_score": result.base_score,
        "multiplier": result.multiplier,
        "final_score": result.final_score,
        "doublings": result.doublings,
        "deltas": result.deltas,
        "declarer_seat": state.declarer_seat,
        "friend_seat": state.friend_seat,
    }

    return replace(
        state,
        phase=Phase.HAND_COMPLETE,
        scores=new_scores,
        last_hand_result=result_dict,
        hand_complete_acks=[],
    )


def _apply_next_hand_ack(state: GameState, seat: int, action: NextHandAckAction) -> GameState:
    if state.phase != Phase.HAND_COMPLETE:
        raise ActionError(f"Cannot ack outside HAND_COMPLETE phase (currently {state.phase})")
    if seat in state.hand_complete_acks:
        return state  # idempotent duplicate ack
    acks = state.hand_complete_acks + [seat]
    if len(acks) < NUM_PLAYERS:
        return replace(state, hand_complete_acks=acks)

    return replace(
        state,
        phase=Phase.DEALING,
        hand_number=state.hand_number + 1,
        dealer_seat=(state.dealer_seat + 1) % NUM_PLAYERS,
        players=[replace(p, hand=[]) for p in state.players],
        kitty=[],
        bids=[],
        current_bidder_seat=None,
        declarer_seat=None,
        final_bid=None,
        friend_method=None,
        friend_call_card=None,
        friend_seat=None,
        friend_revealed=False,
        kitty_discarded=False,
        discarded=[],
        tricks_played=[],
        current_trick=None,
        current_leader_seat=None,
        hand_complete_acks=[],
        last_hand_result=None,
    )
