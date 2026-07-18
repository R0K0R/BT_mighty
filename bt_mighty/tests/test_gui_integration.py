"""End-to-end GUI test: 5 real tk.Tk() App instances, wired over TCP
loopback, driven through lobby -> vote -> bidding -> kitty -> a few tricks,
by simulating actual widget interaction (typing into Entry fields, invoking
button commands) rather than calling network/game internals directly.

Skipped automatically if tkinter isn't importable (this project's main test
suite runs under an interpreter that may not have Tk installed — see
README for the python3-tk system package requirement). Run explicitly with
an interpreter that has tkinter, under a virtual display if headless:
    xvfb-run -a python3.12 -m unittest bt_mighty.tests.test_gui_integration -v
"""

import time
import unittest

try:
    import tkinter as tk
    _TKINTER_ERROR = None
except ImportError as exc:  # pragma: no cover - exercised only when Tk is missing
    tk = None
    _TKINTER_ERROR = exc

from bt_mighty.game import FriendMethod, Phase
from bt_mighty.network.transport import create_tcp_connect_socket, create_tcp_listen_socket


def tk_poll_until(apps, predicate, timeout=5.0, interval=0.01):
    deadline = time.time() + timeout
    while time.time() < deadline:
        for app in apps:
            app.update()
        if predicate():
            return True
        time.sleep(interval)
    return False


@unittest.skipUnless(tk is not None, f"tkinter not available: {_TKINTER_ERROR}")
class TestGuiFivePlayerGame(unittest.TestCase):
    def setUp(self):
        from bt_mighty.gui.app import App

        self.apps = []
        for i in range(5):
            app = App(
                f"peer-{i}", f"Player{i}",
                connect_socket_factory=create_tcp_connect_socket,
                listen_socket_factory=create_tcp_listen_socket,
            )
            self.apps.append(app)
        self.addCleanup(self._teardown)

    def _teardown(self):
        for app in self.apps:
            try:
                app.mesh.shutdown()
            except Exception:
                pass
            try:
                app.destroy()
            except Exception:
                pass

    def _click_connect(self, app, target_app):
        lobby = app._screens["lobby"]
        lobby._addr_entry.delete(0, tk.END)
        lobby._addr_entry.insert(0, f"127.0.0.1:{target_app.listen_port}")
        lobby._connect()

    def test_full_game_flow_via_real_widgets(self):
        apps = self.apps

        # Connect peer i -> peer 0 (star-shaped connectivity is enough to
        # form one connected mesh; flooding handles delivery to everyone).
        for app in apps[1:]:
            self._click_connect(app, apps[0])

        ok = tk_poll_until(apps, lambda: all(a.membership.peer_count == 5 for a in apps))
        self.assertTrue(ok, "roster never converged to 5 across all GUIs")

        # Any peer can lock the roster — use peer 2's lobby button.
        apps[2]._screens["lobby"]._lock_roster()
        ok = tk_poll_until(apps, lambda: all(a.membership.locked_peer_ids is not None for a in apps))
        self.assertTrue(ok, "lock_roster never converged")
        for a in apps:
            self.assertEqual(a._current_screen_name, "vote")

        # Exactly 5 peers -> no observer ballot. Everyone votes peer-0 first.
        for a in apps:
            vote_screen = a._screens["vote"]
            vote_screen.refresh()  # build the ballot widgets now that locked_peer_ids is set
            vote_screen._first_bidder_var.set("peer-0")
            vote_screen._submit_first_bidder_vote()

        ok = tk_poll_until(apps, lambda: all(a.ballots.result is not None for a in apps))
        self.assertTrue(ok, "voting never converged")
        for a in apps:
            self.assertEqual(a.ballots.result.first_bidder_peer_id, "peer-0")

        # Vote result triggers game_sync creation + auto-deal by the dealer.
        ok = tk_poll_until(apps, lambda: all(a.game_sync is not None and a.game_sync.state.phase == Phase.BIDDING for a in apps))
        self.assertTrue(ok, "deal never completed / bidding never started")
        for a in apps:
            self.assertEqual(a._current_screen_name, "bidding")

        # Drive bidding: dealer (peer-0, seat 0) bids 13 no-trump; everyone else passes.
        seat_for_peer = apps[0].game_sync.seat_for_peer
        peer_for_seat = {seat: pid for pid, seat in seat_for_peer.items()}
        app_by_peer_id = {a.peer_id: a for a in apps}

        def app_for_seat(seat):
            return app_by_peer_id[peer_for_seat[seat]]

        bidder_app = app_for_seat(0)
        bidding_screen = bidder_app._screens["bidding"]
        bidding_screen._number_var.set(13)
        bidding_screen._trump_var.set("NONE")
        bidding_screen._bid()

        ok = tk_poll_until(apps, lambda: all(a.game_sync.state.current_bidder_seat == 1 for a in apps))
        self.assertTrue(ok, "bid never propagated")

        for seat in (1, 2, 3, 4):
            passer = app_for_seat(seat)
            passer._screens["bidding"]._pass()
            ok = tk_poll_until(apps, lambda seat=seat: all(
                a.game_sync.state.phase != Phase.BIDDING or a.game_sync.state.current_bidder_seat != seat for a in apps
            ))
            self.assertTrue(ok, f"pass from seat {seat} never propagated")

        ok = tk_poll_until(apps, lambda: all(a.game_sync.state.phase == Phase.KITTY_EXCHANGE for a in apps))
        self.assertTrue(ok, "bidding never resolved to kitty exchange")
        for a in apps:
            self.assertEqual(a._current_screen_name, "kitty")
            self.assertEqual(a.game_sync.state.declarer_seat, 0)

        # Declarer discards their first 3 cards, keeps trump, plays solo.
        declarer_app = app_for_seat(0)
        kitty_screen = declarer_app._screens["kitty"]
        kitty_screen.refresh()
        hand = declarer_app.game_sync.state.players[0].hand
        for card in hand[:3]:
            kitty_screen._toggle_discard(card)
        kitty_screen._trump_var.set("KEEP")
        kitty_screen._confirm_discard()

        ok = tk_poll_until(apps, lambda: all(a.game_sync.state.kitty_discarded for a in apps))
        self.assertTrue(ok, "kitty discard never propagated")

        kitty_screen._friend_var.set(FriendMethod.NO_FRIEND.value)
        kitty_screen._confirm_friend()

        ok = tk_poll_until(apps, lambda: all(a.game_sync.state.phase == Phase.TRICK_PLAY for a in apps))
        self.assertTrue(ok, "friend declare never propagated / trick play never started")
        for a in apps:
            self.assertEqual(a._current_screen_name, "table")

        # Play one full trick: seat 0 leads, others follow with whatever's legal.
        # Use the monotonic step counter (not trick.plays length) to check
        # propagation — after the 5th play, current_trick rolls over to a
        # fresh, empty trick for the next round, so plays-length isn't a
        # reliable progress signal across that boundary.
        from bt_mighty import rules

        for seat in range(5):
            steps_before = apps[0].game_sync._next_expected_step
            actor_app = app_for_seat(seat)
            table_screen = actor_app._screens["table"]
            table_screen.refresh()
            state = actor_app.game_sync.state
            hand = state.players[seat].hand
            trick = state.current_trick
            led_suit = None
            if trick.plays:
                led_suit = rules.get_led_suit(trick.plays[0][1], trick.declared_suit)
            legal = rules.compute_legal_plays(
                hand, trick.plays, state.final_bid.trump, state.mighty_card, state.joker_call_card,
                trick.is_first_trick, trick.is_last_trick, led_suit,
            )
            card = legal[0]
            table_screen._play(card)
            ok = tk_poll_until(apps, lambda expected=steps_before + 1: all(
                a.game_sync._next_expected_step == expected for a in apps
            ))
            self.assertTrue(ok, f"play from seat {seat} never propagated")

        ok = tk_poll_until(apps, lambda: all(len(a.game_sync.state.tricks_played) == 1 for a in apps))
        self.assertTrue(ok, "first trick never resolved everywhere")
        winner = apps[0].game_sync.state.tricks_played[0].winner_seat
        for a in apps:
            self.assertEqual(a.game_sync.state.tricks_played[0].winner_seat, winner)


if __name__ == "__main__":
    unittest.main()
