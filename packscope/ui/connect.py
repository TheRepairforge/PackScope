"""Connect screen: pick a serial port and connect to the PocketOBI bridge,
or start a demo bridge to explore the app without hardware."""

from __future__ import annotations

import logging
import time

import customtkinter as ctk

from ..bridge import BridgeError, SerialBridge, list_serial_ports
from ..core import contract as contractmod
from ..core import registry
from ..i18n import t
from . import theme

log = logging.getLogger(__name__)


def _demo_packs():
    """Every installed gamme's canned packs, as {"<tab> · <name>": (gamme, factory)}."""
    out = {}
    for g in registry.all_gammes():
        for name, factory in g.demo_packs().items():
            out[f"{g.tab_label} · {name}"] = (g, factory)
    return out


def _card(master):
    return ctk.CTkFrame(master, fg_color=theme.PANEL, corner_radius=12)


class ConnectFrame(ctk.CTkFrame):
    def __init__(self, master, app):
        super().__init__(master, fg_color=theme.BG, corner_radius=0)
        self.app = app
        self.grid_columnconfigure(0, weight=1)

        wrap = ctk.CTkFrame(self, fg_color="transparent")
        wrap.grid(row=0, column=0, sticky="nw", padx=20, pady=18)

        # --- real bridge ---
        card = _card(wrap)
        card.grid(row=0, column=0, sticky="w")
        ctk.CTkLabel(card, text=t("DESK_CONN_TITLE"), font=app.f_label,
                     text_color=theme.DIM).grid(row=0, column=0, columnspan=2,
                                                 sticky="w", padx=16, pady=(14, 10))

        ctk.CTkLabel(card, text=t("DESK_CONN_PORT"), font=app.f_small,
                     text_color=theme.MUTED).grid(row=1, column=0, sticky="w",
                                                   padx=16, pady=(0, 2))
        row = ctk.CTkFrame(card, fg_color="transparent")
        row.grid(row=2, column=0, columnspan=2, sticky="w", padx=16)
        self.port = ctk.CTkComboBox(row, width=300, font=app.f_body,
                                    values=list_serial_ports() or [t("DESK_CONN_NO_PORTS")],
                                    fg_color=theme.PANEL2, border_color=theme.BORDER2,
                                    button_color=theme.BORDER2, text_color=theme.TEXT,
                                    dropdown_fg_color=theme.PANEL2,
                                    dropdown_text_color=theme.TEXT)
        self.port.grid(row=0, column=0, padx=(0, 8))
        ctk.CTkButton(row, text="↻", width=36, font=app.f_body, text_color=theme.TEXT,
                      fg_color=theme.PANEL2, hover_color=theme.RAISED,
                      command=self._refresh).grid(row=0, column=1)

        btns = ctk.CTkFrame(card, fg_color="transparent")
        btns.grid(row=3, column=0, columnspan=2, sticky="w", padx=16, pady=14)
        self.connect_btn = ctk.CTkButton(
            btns, text=t("DESK_NAV_CONNECT"), font=app.f_body, fg_color=theme.ACCENT,
            hover_color=theme.ACCENT_HOVER, text_color=theme.ACCENT_INK,
            command=self._connect)
        self.connect_btn.grid(row=0, column=0, padx=(0, 8))
        ctk.CTkButton(btns, text=t("DESK_CONN_DISCONNECT"), font=app.f_body, text_color=theme.TEXT,
                      fg_color=theme.PANEL2, hover_color=theme.RAISED,
                      command=self._disconnect).grid(row=0, column=1)

        self.status = ctk.CTkLabel(card, text=t("DESK_CONN_NOT_CONNECTED"), font=app.f_small,
                                   text_color=theme.MUTED, justify="left",
                                   wraplength=440)
        self.status.grid(row=4, column=0, columnspan=2, sticky="w", padx=16, pady=(0, 4))
        ctk.CTkLabel(card, justify="left", font=app.f_small, text_color=theme.DIM,
                     text=t("DESK_CONN_TIP")).grid(
            row=5, column=0, columnspan=2, sticky="w", padx=16, pady=(0, 14))

        # --- demo ---
        demo = _card(wrap)
        demo.grid(row=1, column=0, sticky="w", pady=(14, 0))
        ctk.CTkLabel(demo, text=t("DESK_CONN_DEMO_TITLE"), font=app.f_label,
                     text_color=theme.DIM).grid(row=0, column=0, columnspan=2,
                                                sticky="w", padx=16, pady=(14, 10))
        self.demo_pick = ctk.CTkOptionMenu(
            demo, width=260, font=app.f_body, values=list(_demo_packs().keys()),
            fg_color=theme.PANEL2, button_color=theme.BORDER2, text_color=theme.TEXT,
            dropdown_fg_color=theme.PANEL2, dropdown_text_color=theme.TEXT)
        self.demo_pick.grid(row=1, column=0, sticky="w", padx=16, pady=(0, 14))
        ctk.CTkButton(demo, text=t("DESK_CONN_USE_DEMO"), font=app.f_body, text_color=theme.TEXT,
                      fg_color=theme.PANEL2, hover_color=theme.RAISED,
                      command=self._use_demo).grid(row=1, column=1, padx=8, pady=(0, 14))

    def _refresh(self):
        ports = list_serial_ports() or [t("DESK_CONN_NO_PORTS")]
        self.port.configure(values=ports)
        self.port.set(ports[0])

    def _connect(self):
        port = self.port.get()
        if not port or port.startswith("("):
            self.status.configure(text=t("DESK_CONN_PICK_PORT"), text_color=theme.AMBER)
            return
        self.connect_btn.configure(state="disabled", text=t("DESK_CONN_CONNECTING"))
        self.status.configure(text=t("DESK_CONN_OPENING", port), text_color=theme.MUTED)

        def work():
            # Open without resetting the ESP32, wait for boot, retry the handshake
            # a few times (the device may reboot once on connect).
            bridge = SerialBridge(port, boot_delay=1.2)
            last = None
            for _ in range(6):
                try:
                    ver = contractmod.read_version(bridge)
                    # Contract probe: [version, gamme, cell_count]. All-None = legacy
                    # firmware (predates the 0x02 opcode); a v1 firmware reports only
                    # the version. Never raises — a mismatch is a warning, not a
                    # connection failure.
                    contract = contractmod.read_contract(bridge)
                    return bridge, ver, contract
                except BridgeError as exc:
                    last = exc
                    time.sleep(0.5)
            try:
                bridge.close()
            except Exception:
                log.debug("close after a failed connect on %s", port, exc_info=True)
            raise last or BridgeError("no response")

        def done(res):
            bridge, ver, contract = res
            # Route by what the device declares in its contract; a legacy firmware (no gamme
            # id) is a Makita PocketOBI. An id with no installed gamme is refused cleanly.
            gamme = registry.for_contract(contract)
            if gamme is None:
                try:
                    bridge.close()
                except Exception:
                    log.debug("close after an unknown gamme on %s", port, exc_info=True)
                self.connect_btn.configure(state="normal", text=t("DESK_NAV_CONNECT"))
                self.status.configure(text=t("DESK_CONN_ERR_GAMME", contract.gamme),
                                      text_color=theme.RED)
                return
            proto = contract.protocol
            fw = f"{ver[1]}.{ver[2]}"
            # Some firmware builds report 0.0 on the version query — don't surface a
            # meaningless "fw 0.0"; just show a connected bridge.
            shown = "" if fw == "0.0" else fw
            msg = t("DESK_CONN_CONNECTED") if not shown else t("DESK_CONN_CONNECTED_FW", shown)
            if proto != contractmod.EXPECTED_PROTOCOL:
                if proto is None:
                    warn = t("DESK_CONN_WARN_LEGACY")
                else:
                    warn = t("DESK_CONN_WARN_MISMATCH", proto, contractmod.EXPECTED_PROTOCOL)
                text, color = msg + chr(10) + warn, theme.AMBER
            else:
                text, color = msg, theme.GREEN
            self.app.bridge = bridge
            self.app.fw_version = shown
            self.app.set_connected(port, shown)
            # Switching gamme re-brands and REBUILDS the screens: this frame may be replaced,
            # so the status goes through the live frame, not ``self``.
            self.app.set_gamme(gamme)
            self.app.screens["connect"].show_result(text, color)

        def err(exc):
            self.connect_btn.configure(state="normal", text=t("DESK_NAV_CONNECT"))
            msg = str(exc).lower()
            if any(k in msg for k in ("could not open", "access is denied",
                                      "permission", "filenotfound")):
                text = t("DESK_CONN_ERR_OPEN", port)
            else:
                text = t("DESK_CONN_ERR_NORESP")
            self.status.configure(text=text, text_color=theme.RED)

        self.app.run_async(work, done, err)

    def show_result(self, text, color):
        self.connect_btn.configure(state="normal", text=t("DESK_NAV_CONNECT"))
        self.status.configure(text=text, text_color=color)

    def _use_demo(self):
        label = self.demo_pick.get()
        gamme, factory = _demo_packs()[label]
        self.app.bridge = factory()
        self.app.fw_version = "demo"
        self.app.set_connected(f"Demo · {label}", "demo")
        self.app.set_gamme(gamme)
        self.app.screens["connect"].show_result(
            t("DESK_CONN_DEMO_ACTIVE", label), theme.GREEN)

    def _disconnect(self):
        if self.app.bridge is not None:
            try:
                self.app.bridge.close()
            except Exception:
                log.debug("close on disconnect", exc_info=True)
        self.app.set_disconnected()
        self.app.screens["connect"].show_result(t("DESK_CONN_DISCONNECTED"), theme.MUTED)
