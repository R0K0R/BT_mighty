"""Entry point. --transport tcp is for local development/testing (this
sandbox has no Bluetooth hardware, and it's handy for trying a multi-peer
game on one machine); --transport bluetooth is the real thing.
"""

from __future__ import annotations

import argparse
import uuid

from bt_mighty.version_check import check_supported


def main() -> None:
    parser = argparse.ArgumentParser(description="BT Mighty — Bluetooth mesh multiplayer Mighty (마이티)")
    parser.add_argument("--name", required=True, help="Your display name")
    parser.add_argument(
        "--transport", choices=["tcp", "bluetooth"], default="bluetooth",
        help="'bluetooth' for real play over paired devices; 'tcp' for local dev/testing (default: bluetooth)",
    )
    parser.add_argument("--port", type=int, default=0, help="TCP dev mode only: port to listen on (0 = pick automatically)")
    parser.add_argument("--channel", type=int, default=None, help="Bluetooth mode only: RFCOMM channel (default: 4)")
    args = parser.parse_args()

    check_supported()

    peer_id = str(uuid.uuid4())

    from bt_mighty.gui.app import App

    if args.transport == "tcp":
        from bt_mighty.network.transport import create_tcp_connect_socket, create_tcp_listen_socket
        app = App(
            peer_id, args.name,
            connect_socket_factory=create_tcp_connect_socket,
            listen_socket_factory=create_tcp_listen_socket,
            listen_bind_arg=args.port,
        )
    else:
        from bt_mighty.network.transport import (
            DEFAULT_RFCOMM_CHANNEL,
            create_bluetooth_connect_socket,
            create_bluetooth_listen_socket,
        )
        channel = args.channel if args.channel is not None else DEFAULT_RFCOMM_CHANNEL

        def parse_bluetooth_address(addr_str: str):
            return (addr_str.strip(), channel)

        app = App(
            peer_id, args.name,
            connect_socket_factory=create_bluetooth_connect_socket,
            listen_socket_factory=create_bluetooth_listen_socket,
            listen_bind_arg=channel,
            address_parser=parse_bluetooth_address,
        )

        from bt_mighty.network.discovery import get_local_bt_address
        mac = get_local_bt_address()
        if mac:
            app.title(f"{app.title()} — your Bluetooth MAC: {mac} (channel {channel})")
        else:
            app.title(f"{app.title()} — check your OS Bluetooth settings for your MAC (channel {channel})")

    app.mainloop()


if __name__ == "__main__":
    main()
