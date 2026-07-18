import unittest

from bt_mighty.cards import Card, Rank, Suit, full_deck
from bt_mighty import game, rules
from bt_mighty.game import (
    ActionError,
    BidAction,
    DealAction,
    FriendDeclareAction,
    FriendMethod,
    GameState,
    KittyDiscardAction,
    NextHandAckAction,
    Phase,
    PlayCardAction,
    validate_and_apply,
)


def C(suit, rank):
    return Card.of(suit, rank)


def make_deal(hands, kitty):
    return DealAction(hands=hands, kitty=kitty)


def fresh_game():
    return GameState.new_game([f"P{i}" for i in range(5)], dealer_seat=0)


def deal_arbitrary(state):
    hands, kitty = game_deal_from_full_deck()
    return validate_and_apply(state, state.dealer_seat, make_deal(hands, kitty))


def game_deal_from_full_deck():
    from bt_mighty.cards import deal_from
    return deal_from(full_deck())


def legal_card_for(state, seat):
    """Pick a legal card for `seat` to play, preferring an ordinary card over
    the Mighty/Joker so scripted scenarios don't accidentally get upstaged by
    a bystander's special card."""
    trick = state.current_trick
    hand = state.players[seat].hand
    trump = state.final_bid.trump
    mighty = state.mighty_card
    joker_call = state.joker_call_card
    led_suit = None
    if trick.plays:
        led_suit = rules.get_led_suit(trick.plays[0][1], trick.declared_suit)
    legal = rules.compute_legal_plays(
        hand, trick.plays, trump, mighty, joker_call, trick.is_first_trick, trick.is_last_trick, led_suit
    )
    ordinary = [c for c in legal if not c.is_joker and c != mighty]
    return ordinary[0] if ordinary else legal[0]


class TestDealing(unittest.TestCase):
    def test_only_dealer_may_deal(self):
        state = fresh_game()
        hands, kitty = game_deal_from_full_deck()
        with self.assertRaises(ActionError):
            validate_and_apply(state, 1, make_deal(hands, kitty))

    def test_deal_moves_to_bidding(self):
        state = deal_arbitrary(fresh_game())
        self.assertEqual(state.phase, Phase.BIDDING)
        self.assertEqual(state.current_bidder_seat, state.dealer_seat)
        for p in state.players:
            self.assertEqual(len(p.hand), 10)
        self.assertEqual(len(state.kitty), 3)

    def test_deal_rejects_duplicate_or_missing_cards(self):
        state = fresh_game()
        hands, kitty = game_deal_from_full_deck()
        hands[0][0] = hands[1][0]  # duplicate a card
        with self.assertRaises(ActionError):
            validate_and_apply(state, state.dealer_seat, make_deal(hands, kitty))


class TestBidding(unittest.TestCase):
    def setUp(self):
        self.state = deal_arbitrary(fresh_game())

    def test_out_of_turn_bid_rejected(self):
        wrong_seat = (self.state.current_bidder_seat + 1) % 5
        with self.assertRaises(ActionError):
            validate_and_apply(self.state, wrong_seat, BidAction(number=13, trump=Suit.HEARTS))

    def test_bid_must_outrank_previous(self):
        s = self.state
        s = validate_and_apply(s, s.current_bidder_seat, BidAction(number=14, trump=Suit.HEARTS))
        with self.assertRaises(ActionError):
            validate_and_apply(s, s.current_bidder_seat, BidAction(number=13, trump=Suit.CLUBS))

    def test_all_pass_causes_dealmiss_redeal(self):
        s = self.state
        for _ in range(5):
            s = validate_and_apply(s, s.current_bidder_seat, BidAction(is_pass=True))
        self.assertEqual(s.phase, Phase.DEALING)
        self.assertEqual(s.dealer_seat, self.state.dealer_seat)
        self.assertEqual(s.bids, [])

    def test_single_bidder_becomes_declarer_with_kitty_in_hand(self):
        s = self.state
        bidder = s.current_bidder_seat
        s = validate_and_apply(s, bidder, BidAction(number=13, trump=Suit.HEARTS))
        for _ in range(4):
            s = validate_and_apply(s, s.current_bidder_seat, BidAction(is_pass=True))
        self.assertEqual(s.phase, Phase.KITTY_EXCHANGE)
        self.assertEqual(s.declarer_seat, bidder)
        self.assertEqual(len(s.players[bidder].hand), 13)


class TestKittyExchangeAndFriend(unittest.TestCase):
    def setUp(self):
        s = deal_arbitrary(fresh_game())
        bidder = s.current_bidder_seat
        s = validate_and_apply(s, bidder, BidAction(number=13, trump=Suit.HEARTS))
        for _ in range(4):
            s = validate_and_apply(s, s.current_bidder_seat, BidAction(is_pass=True))
        self.state = s
        self.declarer = s.declarer_seat

    def test_only_declarer_may_discard(self):
        other = (self.declarer + 1) % 5
        discards = self.state.players[self.declarer].hand[:3]
        with self.assertRaises(ActionError):
            validate_and_apply(self.state, other, KittyDiscardAction(discards=discards, new_trump=None, trump_changed=False))

    def test_discard_must_be_exactly_3_cards_in_hand(self):
        with self.assertRaises(ActionError):
            validate_and_apply(
                self.state, self.declarer,
                KittyDiscardAction(discards=self.state.players[self.declarer].hand[:2], new_trump=None, trump_changed=False),
            )

    def test_discard_reduces_hand_to_10(self):
        discards = self.state.players[self.declarer].hand[:3]
        s = validate_and_apply(self.state, self.declarer, KittyDiscardAction(discards=discards, new_trump=None, trump_changed=False))
        self.assertEqual(len(s.players[self.declarer].hand), 10)
        self.assertTrue(s.kitty_discarded)

    def test_trump_change_adjusts_bid_number(self):
        discards = self.state.players[self.declarer].hand[:3]
        s = validate_and_apply(
            self.state, self.declarer,
            KittyDiscardAction(discards=discards, new_trump=Suit.CLUBS, trump_changed=True),
        )
        self.assertEqual(s.final_bid.trump, Suit.CLUBS)
        self.assertEqual(s.final_bid.number, 14)  # +1 for trump-to-different-trump

    def test_friend_declare_requires_kitty_discard_first(self):
        with self.assertRaises(ActionError):
            validate_and_apply(self.state, self.declarer, FriendDeclareAction(method=FriendMethod.NO_FRIEND))

    def test_no_friend_moves_to_trick_play(self):
        discards = self.state.players[self.declarer].hand[:3]
        s = validate_and_apply(self.state, self.declarer, KittyDiscardAction(discards=discards, new_trump=None, trump_changed=False))
        s = validate_and_apply(s, self.declarer, FriendDeclareAction(method=FriendMethod.NO_FRIEND))
        self.assertEqual(s.phase, Phase.TRICK_PLAY)
        self.assertTrue(s.friend_revealed)
        self.assertIsNone(s.friend_seat)
        self.assertEqual(s.current_trick.leader_seat, self.declarer)
        self.assertTrue(s.current_trick.is_first_trick)


class TestFullDeterministicHand(unittest.TestCase):
    """Drives an entire hand (deal -> bidding -> kitty -> 10 tricks -> scoring)
    where the declarer holds a guaranteed-winning hand (all four Aces, the
    Queens and Kings of three suits) so every trick's winner is known in
    advance, and checks the final score against hand-computed expectations.
    """

    def test_declarer_runs_the_table_no_trump_solo(self):
        seat0_hand = [
            C(Suit.CLUBS, Rank.ACE), C(Suit.CLUBS, Rank.KING), C(Suit.CLUBS, Rank.QUEEN),
            C(Suit.DIAMONDS, Rank.ACE), C(Suit.DIAMONDS, Rank.KING), C(Suit.DIAMONDS, Rank.QUEEN),
            C(Suit.HEARTS, Rank.ACE), C(Suit.HEARTS, Rank.KING), C(Suit.HEARTS, Rank.QUEEN),
            C(Suit.SPADES, Rank.ACE),  # the Mighty, since this hand is no-trump
        ]
        kitty = [C(Suit.CLUBS, Rank.TWO), C(Suit.DIAMONDS, Rank.TWO), C(Suit.HEARTS, Rank.TWO)]
        used = set(seat0_hand) | set(kitty)
        remaining = [c for c in full_deck() if c not in used]
        self.assertEqual(len(remaining), 40)
        hands = [seat0_hand] + [remaining[i * 10:(i + 1) * 10] for i in range(4)]

        state = fresh_game()
        state = validate_and_apply(state, 0, DealAction(hands=hands, kitty=kitty))
        self.assertEqual(state.phase, Phase.BIDDING)

        # Seat 0 bids 13 no-trump; everyone else passes.
        state = validate_and_apply(state, 0, BidAction(number=13, trump=None))
        for _ in range(4):
            state = validate_and_apply(state, state.current_bidder_seat, BidAction(is_pass=True))
        self.assertEqual(state.declarer_seat, 0)
        self.assertEqual(len(state.players[0].hand), 13)

        # Kitty exchange: discard exactly the 3 kitty cards just picked up, no trump change.
        state = validate_and_apply(state, 0, KittyDiscardAction(discards=list(kitty), new_trump=None, trump_changed=False))
        self.assertEqual(set(state.players[0].hand), set(seat0_hand))

        # Solo declarer.
        state = validate_and_apply(state, 0, FriendDeclareAction(method=FriendMethod.NO_FRIEND))
        self.assertEqual(state.phase, Phase.TRICK_PLAY)

        lead_order = [
            C(Suit.CLUBS, Rank.ACE), C(Suit.CLUBS, Rank.KING), C(Suit.CLUBS, Rank.QUEEN),
            C(Suit.DIAMONDS, Rank.ACE), C(Suit.DIAMONDS, Rank.KING), C(Suit.DIAMONDS, Rank.QUEEN),
            C(Suit.HEARTS, Rank.ACE), C(Suit.HEARTS, Rank.KING), C(Suit.HEARTS, Rank.QUEEN),
            C(Suit.SPADES, Rank.ACE),
        ]

        for trick_index, lead_card in enumerate(lead_order):
            self.assertEqual(state.current_trick.leader_seat, 0)
            state = validate_and_apply(state, 0, PlayCardAction(card=lead_card))
            # Seat 0 always wins and re-leads, so followers are always 1,2,3,4 in order.
            for seat in (1, 2, 3, 4):
                card = legal_card_for(state, seat)
                state = validate_and_apply(state, seat, PlayCardAction(card=card))
            if trick_index < 9:
                self.assertEqual(len(state.tricks_played), trick_index + 1)
                self.assertEqual(state.tricks_played[-1].winner_seat, 0)

        self.assertEqual(state.phase, Phase.HAND_COMPLETE)
        self.assertEqual(len(state.tricks_played), 10)
        self.assertTrue(all(t.winner_seat == 0 for t in state.tricks_played))

        result = state.last_hand_result
        self.assertEqual(result["points_captured"], 20)
        self.assertTrue(result["success"])
        self.assertEqual(set(result["doublings"]), {"no_trump", "no_friend", "run"})
        self.assertEqual(result["base_score"], 2 * (13 - 13) + (20 - 13))  # 7
        self.assertEqual(result["multiplier"], 8)
        self.assertEqual(result["final_score"], 56)
        for seat in (1, 2, 3, 4):
            self.assertEqual(state.scores[seat], -56)
        self.assertEqual(state.scores[0], 56 * 4)
        self.assertEqual(sum(state.scores.values()), 0)

        # All 5 ack -> next hand, dealer rotates.
        for seat in range(5):
            state = validate_and_apply(state, seat, NextHandAckAction())
        self.assertEqual(state.phase, Phase.DEALING)
        self.assertEqual(state.hand_number, 2)
        self.assertEqual(state.dealer_seat, 1)
        self.assertEqual(state.scores[0], 56 * 4)  # scores persist across hands


class TestOutOfTurnPlay(unittest.TestCase):
    def test_playing_out_of_turn_rejected(self):
        state = deal_arbitrary(fresh_game())
        bidder = state.current_bidder_seat
        state = validate_and_apply(state, bidder, BidAction(number=13, trump=Suit.SPADES))
        for _ in range(4):
            state = validate_and_apply(state, state.current_bidder_seat, BidAction(is_pass=True))
        discards = state.players[state.declarer_seat].hand[:3]
        state = validate_and_apply(state, state.declarer_seat, KittyDiscardAction(discards=discards, new_trump=None, trump_changed=False))
        state = validate_and_apply(state, state.declarer_seat, FriendDeclareAction(method=FriendMethod.NO_FRIEND))
        wrong_seat = (state.declarer_seat + 1) % 5
        card = state.players[wrong_seat].hand[0]
        with self.assertRaises(ActionError):
            validate_and_apply(state, wrong_seat, PlayCardAction(card=card))


if __name__ == "__main__":
    unittest.main()
