"""Persistent chat panel, mounted outside the screen-switching frame stack
so it stays visible from the lobby through gameplay."""

from __future__ import annotations

import tkinter as tk

from bt_mighty.network.chat import ChatManager, ChatMessage


class ChatPanel(tk.Frame):
    def __init__(self, master, chat: ChatManager, height_lines: int = 5):
        super().__init__(master, bd=1, relief=tk.SUNKEN)
        self.chat = chat
        chat.on_message = self._on_message

        self._log = tk.Text(self, height=height_lines, state=tk.DISABLED, wrap=tk.WORD)
        self._log.pack(side=tk.TOP, fill=tk.BOTH, expand=True)

        entry_row = tk.Frame(self)
        entry_row.pack(side=tk.BOTTOM, fill=tk.X)
        self._entry = tk.Entry(entry_row)
        self._entry.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self._entry.bind("<Return>", lambda _event: self._send())
        tk.Button(entry_row, text="Send", command=self._send).pack(side=tk.RIGHT)

    def _send(self) -> None:
        text = self._entry.get().strip()
        if not text:
            return
        self._entry.delete(0, tk.END)
        self.chat.send(text)

    def _on_message(self, msg: ChatMessage) -> None:
        self._log.configure(state=tk.NORMAL)
        self._log.insert(tk.END, f"{msg.display_name}: {msg.text}\n")
        self._log.see(tk.END)
        self._log.configure(state=tk.DISABLED)
