import unittest

from bt_mighty.cards import Card, Rank, Suit
from bt_mighty import rules


def C(suit, rank):
    return Card.of(suit, rank)


JOKER = Card.joker()


class TestSpecialCards(unittest.TestCase):
    def test_mighty_is_spade_ace_normally(self):
        self.assertEqual(rules.get_mighty_card(None), C(Suit.SPADES, Rank.ACE))
        self.assertEqual(rules.get_mighty_card(Suit.HEARTS), C(Suit.SPADES, Rank.ACE))

    def test_mighty_is_diamond_ace_when_spades_trump(self):
        self.assertEqual(rules.get_mighty_card(Suit.SPADES), C(Suit.DIAMONDS, Rank.ACE))

    def test_joker_call_is_club_three_normally(self):
        self.assertEqual(rules.get_joker_call_card(None), C(Suit.CLUBS, Rank.THREE))
        self.assertEqual(rules.get_joker_call_card(Suit.HEARTS), C(Suit.CLUBS, Rank.THREE))

    def test_joker_call_is_spade_three_when_clubs_trump(self):
        self.assertEqual(rules.get_joker_call_card(Suit.CLUBS), C(Suit.SPADES, Rank.THREE))

    def test_led_suit_of_ordinary_card(self):
        self.assertEqual(rules.get_led_suit(C(Suit.HEARTS, Rank.FIVE)), Suit.HEARTS)

    def test_led_suit_of_joker_uses_declared_suit(self):
        self.assertEqual(rules.get_led_suit(JOKER, Suit.DIAMONDS), Suit.DIAMONDS)
        self.assertIsNone(rules.get_led_suit(JOKER, None))


class TestJokerNeutralization(unittest.TestCase):
    def setUp(self):
        self.joker_call = rules.get_joker_call_card(None)  # club 3

    def test_neutralized_on_first_trick(self):
        trick = [(0, C(Suit.HEARTS, Rank.FIVE)), (1, JOKER)]
        self.assertTrue(rules.joker_is_neutralized(trick, self.joker_call, is_first_trick=True, is_last_trick=False))

    def test_neutralized_on_last_trick(self):
        trick = [(0, C(Suit.HEARTS, Rank.FIVE)), (1, JOKER)]
        self.assertTrue(rules.joker_is_neutralized(trick, self.joker_call, is_first_trick=False, is_last_trick=True))

    def test_neutralized_when_ripper_led(self):
        trick = [(0, self.joker_call), (1, JOKER)]
        self.assertTrue(rules.joker_is_neutralized(trick, self.joker_call, is_first_trick=False, is_last_trick=False))

    def test_not_neutralized_in_ordinary_middle_trick(self):
        trick = [(0, C(Suit.HEARTS, Rank.FIVE)), (1, JOKER)]
        self.assertFalse(rules.joker_is_neutralized(trick, self.joker_call, is_first_trick=False, is_last_trick=False))


class TestLegalPlays(unittest.TestCase):
    def test_leading_first_trick_cannot_lead_trump_or_joker(self):
        hand = [C(Suit.HEARTS, Rank.FIVE), C(Suit.SPADES, Rank.SIX), JOKER]
        mighty = rules.get_mighty_card(Suit.SPADES)
        joker_call = rules.get_joker_call_card(Suit.SPADES)
        legal = rules.compute_legal_plays(hand, [], trump=Suit.SPADES, mighty=mighty, joker_call=joker_call,
                                           is_first_trick=True, is_last_trick=False)
        self.assertEqual(set(legal), {C(Suit.HEARTS, Rank.FIVE)})

    def test_leading_first_trick_all_trump_hand_allows_trump_lead(self):
        hand = [C(Suit.SPADES, Rank.SIX), C(Suit.SPADES, Rank.SEVEN)]
        mighty = rules.get_mighty_card(Suit.SPADES)
        joker_call = rules.get_joker_call_card(Suit.SPADES)
        legal = rules.compute_legal_plays(hand, [], trump=Suit.SPADES, mighty=mighty, joker_call=joker_call,
                                           is_first_trick=True, is_last_trick=False)
        self.assertEqual(set(legal), set(hand))

    def test_leading_later_trick_anything_legal(self):
        hand = [C(Suit.SPADES, Rank.SIX), JOKER]
        mighty = rules.get_mighty_card(Suit.HEARTS)
        joker_call = rules.get_joker_call_card(Suit.HEARTS)
        legal = rules.compute_legal_plays(hand, [], trump=Suit.HEARTS, mighty=mighty, joker_call=joker_call,
                                           is_first_trick=False, is_last_trick=False)
        self.assertEqual(set(legal), set(hand))

    def test_must_follow_suit_when_able(self):
        hand = [C(Suit.HEARTS, Rank.FIVE), C(Suit.SPADES, Rank.SIX)]
        trick = [(0, C(Suit.HEARTS, Rank.KING))]
        mighty = rules.get_mighty_card(Suit.CLUBS)
        joker_call = rules.get_joker_call_card(Suit.CLUBS)
        legal = rules.compute_legal_plays(hand, trick, trump=Suit.CLUBS, mighty=mighty, joker_call=joker_call,
                                           is_first_trick=False, is_last_trick=False, led_suit=Suit.HEARTS)
        self.assertEqual(set(legal), {C(Suit.HEARTS, Rank.FIVE)})

    def test_void_of_led_suit_anything_legal(self):
        hand = [C(Suit.SPADES, Rank.SIX), C(Suit.CLUBS, Rank.SEVEN)]
        trick = [(0, C(Suit.HEARTS, Rank.KING))]
        mighty = rules.get_mighty_card(Suit.CLUBS)
        joker_call = rules.get_joker_call_card(Suit.CLUBS)
        legal = rules.compute_legal_plays(hand, trick, trump=Suit.CLUBS, mighty=mighty, joker_call=joker_call,
                                           is_first_trick=False, is_last_trick=False, led_suit=Suit.HEARTS)
        self.assertEqual(set(legal), set(hand))

    def test_mighty_always_legal_even_when_could_follow_suit(self):
        mighty = rules.get_mighty_card(Suit.CLUBS)  # spade ace
        hand = [mighty, C(Suit.HEARTS, Rank.FIVE)]
        trick = [(0, C(Suit.HEARTS, Rank.KING))]
        joker_call = rules.get_joker_call_card(Suit.CLUBS)
        legal = rules.compute_legal_plays(hand, trick, trump=Suit.CLUBS, mighty=mighty, joker_call=joker_call,
                                           is_first_trick=False, is_last_trick=False, led_suit=Suit.HEARTS)
        self.assertIn(mighty, legal)
        self.assertIn(C(Suit.HEARTS, Rank.FIVE), legal)

    def test_joker_always_legal_outside_ripper_lead(self):
        hand = [JOKER, C(Suit.HEARTS, Rank.FIVE)]
        trick = [(0, C(Suit.HEARTS, Rank.KING))]
        mighty = rules.get_mighty_card(Suit.CLUBS)
        joker_call = rules.get_joker_call_card(Suit.CLUBS)
        legal = rules.compute_legal_plays(hand, trick, trump=Suit.CLUBS, mighty=mighty, joker_call=joker_call,
                                           is_first_trick=False, is_last_trick=False, led_suit=Suit.HEARTS)
        self.assertIn(JOKER, legal)

    def test_ripper_led_forces_joker_if_held(self):
        joker_call = rules.get_joker_call_card(None)  # club 3
        mighty = rules.get_mighty_card(None)
        hand = [JOKER, C(Suit.HEARTS, Rank.FIVE), C(Suit.CLUBS, Rank.SIX)]
        trick = [(0, joker_call)]
        legal = rules.compute_legal_plays(hand, trick, trump=None, mighty=mighty, joker_call=joker_call,
                                           is_first_trick=False, is_last_trick=False, led_suit=Suit.CLUBS)
        self.assertEqual(set(legal), {JOKER})

    def test_ripper_led_holder_of_both_mighty_and_joker_may_play_either(self):
        joker_call = rules.get_joker_call_card(None)
        mighty = rules.get_mighty_card(None)
        hand = [JOKER, mighty, C(Suit.CLUBS, Rank.SIX)]
        trick = [(0, joker_call)]
        legal = rules.compute_legal_plays(hand, trick, trump=None, mighty=mighty, joker_call=joker_call,
                                           is_first_trick=False, is_last_trick=False, led_suit=Suit.CLUBS)
        self.assertEqual(set(legal), {JOKER, mighty})

    def test_ripper_led_no_joker_in_hand_normal_follow_suit(self):
        joker_call = rules.get_joker_call_card(None)
        mighty = rules.get_mighty_card(None)
        hand = [C(Suit.CLUBS, Rank.SIX), C(Suit.HEARTS, Rank.FIVE)]
        trick = [(0, joker_call)]
        legal = rules.compute_legal_plays(hand, trick, trump=None, mighty=mighty, joker_call=joker_call,
                                           is_first_trick=False, is_last_trick=False, led_suit=Suit.CLUBS)
        self.assertEqual(set(legal), {C(Suit.CLUBS, Rank.SIX)})


class TestTrickWinner(unittest.TestCase):
    def test_mighty_wins_regardless_of_trump(self):
        mighty = rules.get_mighty_card(Suit.HEARTS)
        joker_call = rules.get_joker_call_card(Suit.HEARTS)
        trick = [(0, C(Suit.HEARTS, Rank.KING)), (1, mighty), (2, C(Suit.HEARTS, Rank.QUEEN))]
        winner = rules.determine_trick_winner(trick, trump=Suit.HEARTS, mighty=mighty, joker_call=joker_call,
                                               led_suit=Suit.HEARTS, is_first_trick=False, is_last_trick=False)
        self.assertEqual(winner, 1)

    def test_joker_wins_when_not_neutralized(self):
        mighty = rules.get_mighty_card(Suit.HEARTS)
        joker_call = rules.get_joker_call_card(Suit.HEARTS)
        trick = [(0, C(Suit.HEARTS, Rank.KING)), (1, JOKER), (2, C(Suit.HEARTS, Rank.QUEEN))]
        winner = rules.determine_trick_winner(trick, trump=Suit.HEARTS, mighty=mighty, joker_call=joker_call,
                                               led_suit=Suit.HEARTS, is_first_trick=False, is_last_trick=False)
        self.assertEqual(winner, 1)

    def test_joker_loses_power_on_first_trick(self):
        mighty = rules.get_mighty_card(Suit.HEARTS)
        joker_call = rules.get_joker_call_card(Suit.HEARTS)
        trick = [(0, C(Suit.HEARTS, Rank.KING)), (1, JOKER), (2, C(Suit.HEARTS, Rank.QUEEN))]
        winner = rules.determine_trick_winner(trick, trump=Suit.HEARTS, mighty=mighty, joker_call=joker_call,
                                               led_suit=Suit.HEARTS, is_first_trick=True, is_last_trick=False)
        self.assertEqual(winner, 0)  # king of hearts (led suit, no trump present) wins

    def test_joker_loses_power_when_ripper_led(self):
        mighty = rules.get_mighty_card(None)
        joker_call = rules.get_joker_call_card(None)  # club 3
        trick = [(0, joker_call), (1, JOKER)]
        winner = rules.determine_trick_winner(trick, trump=None, mighty=mighty, joker_call=joker_call,
                                               led_suit=Suit.CLUBS, is_first_trick=False, is_last_trick=False)
        self.assertEqual(winner, 0)  # joker neutralized -> ripper (led suit) wins

    def test_highest_trump_wins_over_led_suit(self):
        mighty = rules.get_mighty_card(Suit.SPADES)
        joker_call = rules.get_joker_call_card(Suit.SPADES)
        trick = [(0, C(Suit.HEARTS, Rank.KING)), (1, C(Suit.CLUBS, Rank.FOUR)), (2, C(Suit.CLUBS, Rank.SEVEN))]
        winner = rules.determine_trick_winner(trick, trump=Suit.CLUBS, mighty=mighty, joker_call=joker_call,
                                               led_suit=Suit.HEARTS, is_first_trick=False, is_last_trick=False)
        self.assertEqual(winner, 2)

    def test_highest_of_led_suit_wins_when_no_trump_played(self):
        mighty = rules.get_mighty_card(Suit.SPADES)
        joker_call = rules.get_joker_call_card(Suit.SPADES)
        trick = [(0, C(Suit.HEARTS, Rank.KING)), (1, C(Suit.HEARTS, Rank.NINE)), (2, C(Suit.CLUBS, Rank.SEVEN))]
        winner = rules.determine_trick_winner(trick, trump=Suit.DIAMONDS, mighty=mighty, joker_call=joker_call,
                                               led_suit=Suit.HEARTS, is_first_trick=False, is_last_trick=False)
        self.assertEqual(winner, 0)


class TestBidding(unittest.TestCase):
    def test_bid_number_range(self):
        self.assertTrue(rules.is_valid_bid_number(13))
        self.assertTrue(rules.is_valid_bid_number(20))
        self.assertFalse(rules.is_valid_bid_number(12))
        self.assertFalse(rules.is_valid_bid_number(21))

    def test_higher_number_outranks_lower_regardless_of_trump(self):
        self.assertGreater(rules.compare_bids(14, None, 13, Suit.SPADES), 0)

    def test_no_trump_outranks_trump_at_equal_number(self):
        self.assertGreater(rules.compare_bids(15, None, 15, Suit.HEARTS), 0)
        self.assertLess(rules.compare_bids(15, Suit.HEARTS, 15, None), 0)

    def test_equal_bids_are_equal(self):
        self.assertEqual(rules.compare_bids(15, Suit.HEARTS, 15, Suit.HEARTS), 0)

    def test_first_bid_of_round_just_needs_valid_number(self):
        self.assertTrue(rules.bid_outranks_previous(13, Suit.CLUBS, None, None))
        self.assertFalse(rules.bid_outranks_previous(12, Suit.CLUBS, None, None))

    def test_bid_must_outrank_previous(self):
        self.assertTrue(rules.bid_outranks_previous(14, Suit.CLUBS, 13, Suit.CLUBS))
        self.assertFalse(rules.bid_outranks_previous(13, Suit.CLUBS, 13, Suit.CLUBS))
        self.assertFalse(rules.bid_outranks_previous(13, Suit.HEARTS, 14, Suit.CLUBS))

    def test_kitty_trump_change_cost(self):
        self.assertEqual(rules.kitty_trump_change_cost(Suit.HEARTS, Suit.HEARTS), 0)
        self.assertEqual(rules.kitty_trump_change_cost(Suit.HEARTS, Suit.CLUBS), 1)
        self.assertEqual(rules.kitty_trump_change_cost(Suit.HEARTS, None), 2)
        self.assertEqual(rules.kitty_trump_change_cost(None, Suit.HEARTS), 2)


class TestScoring(unittest.TestCase):
    def test_success_basic(self):
        # bid 15, captured 17, trump present, has friend -> no doublings
        result = rules.score_hand(15, Suit.HEARTS, 17, declarer_seat=0, friend_seat=1, player_seats=[0, 1, 2, 3, 4])
        self.assertTrue(result.success)
        self.assertEqual(result.base_score, 2 * (15 - 13) + (17 - 15))  # 4 + 2 = 6
        self.assertEqual(result.multiplier, 1)
        self.assertEqual(result.final_score, 6)
        self.assertEqual(result.deltas[0], 12)
        self.assertEqual(result.deltas[1], 6)
        for s in (2, 3, 4):
            self.assertEqual(result.deltas[s], -6)
        self.assertEqual(sum(result.deltas.values()), 0)

    def test_failure_basic(self):
        result = rules.score_hand(15, Suit.HEARTS, 13, declarer_seat=0, friend_seat=1, player_seats=[0, 1, 2, 3, 4])
        self.assertFalse(result.success)
        self.assertEqual(result.base_score, 15 - 13)
        self.assertEqual(result.final_score, 2)
        self.assertEqual(result.deltas[0], -4)
        self.assertEqual(result.deltas[1], -2)
        for s in (2, 3, 4):
            self.assertEqual(result.deltas[s], 2)
        self.assertEqual(sum(result.deltas.values()), 0)

    def test_no_trump_doubles(self):
        result = rules.score_hand(15, None, 17, declarer_seat=0, friend_seat=1, player_seats=[0, 1, 2, 3, 4])
        self.assertIn("no_trump", result.doublings)
        self.assertEqual(result.multiplier, 2)
        self.assertEqual(result.final_score, 12)

    def test_no_friend_doubles_and_splits_among_all_opponents(self):
        result = rules.score_hand(15, Suit.HEARTS, 17, declarer_seat=0, friend_seat=None, player_seats=[0, 1, 2, 3, 4])
        self.assertIn("no_friend", result.doublings)
        self.assertEqual(result.multiplier, 2)
        base = 2 * (15 - 13) + (17 - 15)
        final = base * 2
        self.assertEqual(result.final_score, final)
        for s in (1, 2, 3, 4):
            self.assertEqual(result.deltas[s], -final)
        self.assertEqual(result.deltas[0], final * 4)
        self.assertEqual(sum(result.deltas.values()), 0)

    def test_run_doubles_when_all_20_points_captured(self):
        result = rules.score_hand(15, Suit.HEARTS, 20, declarer_seat=0, friend_seat=1, player_seats=[0, 1, 2, 3, 4])
        self.assertIn("run", result.doublings)
        self.assertEqual(result.multiplier, 2)

    def test_back_run_doubles_on_severe_failure(self):
        # declarer's team captured 9 or fewer -> opponents captured 11+
        result = rules.score_hand(15, Suit.HEARTS, 9, declarer_seat=0, friend_seat=1, player_seats=[0, 1, 2, 3, 4])
        self.assertFalse(result.success)
        self.assertIn("back_run", result.doublings)
        self.assertEqual(result.multiplier, 2)

    def test_multiple_doublings_stack_multiplicatively(self):
        # no-trump AND no-friend AND run: captured all 20, solo, no-trump
        result = rules.score_hand(15, None, 20, declarer_seat=0, friend_seat=None, player_seats=[0, 1, 2, 3, 4])
        self.assertEqual(set(result.doublings), {"no_trump", "no_friend", "run"})
        self.assertEqual(result.multiplier, 8)


if __name__ == "__main__":
    unittest.main()
