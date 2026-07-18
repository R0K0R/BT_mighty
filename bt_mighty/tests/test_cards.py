import random
import unittest

from bt_mighty.cards import Card, Rank, Suit, TOTAL_POINTS_IN_DECK, deal, deal_from, full_deck


class TestDeck(unittest.TestCase):
    def test_full_deck_has_53_unique_cards(self):
        deck = full_deck()
        self.assertEqual(len(deck), 53)
        self.assertEqual(len(set(deck)), 53)

    def test_full_deck_has_one_joker(self):
        deck = full_deck()
        jokers = [c for c in deck if c.is_joker]
        self.assertEqual(len(jokers), 1)

    def test_point_cards_total_20(self):
        deck = full_deck()
        points = [c for c in deck if c.is_point_card]
        self.assertEqual(len(points), TOTAL_POINTS_IN_DECK)

    def test_deal_from_splits_without_overlap(self):
        deck = full_deck()
        hands, kitty = deal_from(deck)
        self.assertEqual(len(hands), 5)
        for h in hands:
            self.assertEqual(len(h), 10)
        self.assertEqual(len(kitty), 3)
        all_dealt = [c for h in hands for c in h] + kitty
        self.assertEqual(len(set(all_dealt)), 53)

    def test_deal_from_rejects_short_deck(self):
        with self.assertRaises(ValueError):
            deal_from(full_deck()[:10])

    def test_deal_is_deterministic_with_seeded_rng(self):
        hands1, kitty1 = deal(random.Random(42))
        hands2, kitty2 = deal(random.Random(42))
        self.assertEqual(hands1, hands2)
        self.assertEqual(kitty1, kitty2)


class TestCard(unittest.TestCase):
    def test_joker_equality(self):
        self.assertEqual(Card.joker(), Card.joker())
        self.assertEqual(Card.joker(), Card(suit=None, rank=None))

    def test_joker_is_not_a_point_card(self):
        self.assertFalse(Card.joker().is_point_card)

    def test_card_roundtrips_through_dict(self):
        for card in [Card.of(Suit.SPADES, Rank.ACE), Card.joker(), Card.of(Suit.CLUBS, Rank.THREE)]:
            self.assertEqual(Card.from_dict(card.to_dict()), card)

    def test_card_hashable(self):
        s = {Card.of(Suit.SPADES, Rank.ACE), Card.joker()}
        self.assertEqual(len(s), 2)

    def test_ten_is_a_point_card_but_nine_is_not(self):
        self.assertTrue(Card.of(Suit.HEARTS, Rank.TEN).is_point_card)
        self.assertFalse(Card.of(Suit.HEARTS, Rank.NINE).is_point_card)


if __name__ == "__main__":
    unittest.main()
