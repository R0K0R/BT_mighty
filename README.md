# BT_mighty

A Bluetooth mesh implementation of **마이티 (Mighty)**, a Korean trick-taking
card game, for a group of friends playing entirely over direct Bluetooth —
no WiFi, LAN, or internet needed. Useful somewhere like an airplane cabin,
where people are spread out and some pairs may be beyond direct Bluetooth
range of each other.

- **True mesh, no host.** Every peer runs identical code with no special
  authority. Messages flood/relay through intermediate peers so people who
  can't reach each other directly still play together, as long as the group
  forms one connected graph.
- **5 to N players.** Exactly 5 peers = everyone plays. 6 or more = 5
  players + (N-5) observers (spectators who can chat but don't hold cards).
  Who observes (if anyone) and who bids first are decided by a flooded vote
  once the group locks in — no one assigns roles.
- **Zero third-party dependencies.** Bluetooth is the stdlib `socket`
  module's `AF_BLUETOOTH`/`BTPROTO_RFCOMM` support; the GUI is stdlib
  `tkinter`.

## Requirements

| OS | Python |
|---|---|
| Linux | 3.7 – 3.13 |
| Windows | **3.9 – 3.13** |

Windows needs 3.9+ because the stdlib `socket` module only gained
`AF_BLUETOOTH`/`BTPROTO_RFCOMM` support on Windows in CPython 3.9
(bpo-36590); Linux has had it since Python 3.2 via BlueZ. Running on Windows
with an older Python raises a clear error at startup (`version_check.py`)
rather than failing deep inside a socket call.

**tkinter**: on Linux this is usually a separate OS package, not bundled
with Python — install it if `import tkinter` fails:
```
sudo apt install python3-tk        # Debian/Ubuntu
sudo dnf install python3-tkinter   # Fedora
```
Windows/macOS installers from python.org include Tk already.

**Both devices must already be OS-level Bluetooth-paired** (via your normal
Bluetooth settings) before running this app — it does no pairing or device
discovery of its own.

## Running it

```
pip install -e .
bt-mighty --name "Alice"                      # real Bluetooth play
bt-mighty --name "Alice" --transport tcp      # local dev/testing over TCP loopback
```

Or without installing: `python -m bt_mighty.main --name Alice ...`

### Real Bluetooth play

Every peer listens on the same pre-agreed RFCOMM channel (default `4` —
there's no SDP/discovery in this project, so the channel has to be agreed
in advance rather than looked up; override with `--channel N` if it's ever
in use). The window title shows your own Bluetooth MAC address if it could
be auto-detected (best-effort, via `bluetoothctl`/`hciconfig` on Linux or a
PowerShell query on Windows) — if not, check your OS's Bluetooth settings.
In the lobby, type a neighbor's MAC address and click **Connect**. You only
need one direct connection into the group to join; the mesh relays the rest.

### Local dev/testing (`--transport tcp`)

Runs over `127.0.0.1` instead of Bluetooth — handy for trying a multi-peer
game on one machine. In the lobby, "peer address" is `host:port` (e.g.
`127.0.0.1:54321` — each running instance prints/shows its own listen port).

## How a game goes

1. **Lobby** — connect to at least one existing peer; watch the roster
   grow via gossip. Once **5 or more** peers are visible, anyone can click
   **Lock Roster**.
2. **Vote** — if the group is bigger than 5, everyone nominates who should
   observe; everyone votes on who bids first. Every peer tallies the same
   flooded ballots independently and lands on the identical result — no
   vote-counting authority.
3. **Deal → Bidding → Kitty exchange → Trick play (×10) → Result**, same
   shape as the physical game (see Rules below). The dealer rotates each
   hand; whoever the vote picked bids/deals first for hand 1.
4. Chat is available throughout, in the panel at the bottom.

## Rules implemented

Standard 53-card deck (52 + Joker), 10 cards to each of 5 players + a
3-card kitty. Bidding 13–20 with trump suit or no-trump (no-trump outranks
trump at an equal number). The **Mighty** (♠A, or ♦A if spades are trump)
always wins. The **Joker** always wins unless played to the first/last
trick or neutralized by the **Ripper**/"Joker Call" (♣3, or ♠3 if clubs are
trump) being led. Declarer picks up the kitty, discards 3, may change trump
at a bid-cost, and picks a friend by calling a card, first-trick-winner, or
playing solo. Scoring follows the standard formulas with run/back-run/
no-trump/no-friend doubling (see `rules.py`'s docstrings — these are
pinned exactly by unit tests since real house rules vary on some of this).

## Known limitations (deliberate, for a toy project)

- **No encryption.** Every peer's hand is broadcast to the whole mesh (so
  everyone can independently validate plays without a central authority) —
  privacy is enforced only at the display layer. A relaying peer could in
  principle read traffic passing through it. Fine among trusted friends;
  not a security-hardened design.
- **No auto device-discovery.** Bluetooth MAC addresses are entered
  manually; the local-MAC auto-detect is best-effort only.
- A peer's identity (`peer_id`) is generated fresh each run — restarting
  the app mid-game means rejoining as a "new" peer, not resuming the old one.

## Development

```
python -m unittest discover bt_mighty/tests
```

This covers the full rules engine and the entire mesh networking stack
(flood/relay, membership gossip, voting, lockstep replication, resend/
snapshot recovery, chat) over TCP loopback — the practical stand-in for
Bluetooth hardware in environments that don't have any. Real
`AF_BLUETOOTH`/RFCOMM behavior can only be verified on real paired hardware.

The GUI test (`test_gui_integration.py`) needs a working `tkinter` and is
skipped automatically if it's not importable; run it explicitly with an
interpreter that has Tk (and a virtual display if headless):
```
xvfb-run -a python3 -m unittest bt_mighty.tests.test_gui_integration -v
```

### Layout

```
bt_mighty/
  cards.py, rules.py, game.py    pure rules engine — no socket/tkinter imports
  network/                       mesh networking (flood/relay, membership,
                                  voting, lockstep GameSync, chat, transport)
  gui/                            tkinter screens
  main.py                        entry point
```
