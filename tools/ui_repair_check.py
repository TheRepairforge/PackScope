"""End-to-end check of the Repair screen's reset button, through the REAL Tk event loop.

Drives three demo devices (reset disabled / enabled and clears / enabled but the flag survives) and
asserts: the button is inactive on a disabled device, a confirmation is asked before writing, the
reset runs exactly once, and the re-read shows the verdict the pack reports afterwards. Saves one
screenshot per state under %TEMP%/packscope_shots (rst_*.png). Needs a desktop session; the exit
code is non-zero on any failed check.

    .venv/Scripts/python tools/ui_repair_check.py
"""
import os, sys, tempfile, time, traceback
tmp = tempfile.mkdtemp(prefix="packscope_smoke_")
os.environ["APPDATA"] = tmp
os.environ["HOME"] = tmp
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
OUT = os.path.join(tempfile.gettempdir(), "packscope_shots")
os.makedirs(OUT, exist_ok=True)
from PIL import ImageGrab
from packscope.ui import advisor, connect
from packscope.ui.app import App

app = App()
app.geometry("1100x760+20+20")
app.attributes("-topmost", True)
app.lift()
asked = []
advisor.messagebox.askokcancel = lambda title, text, parent=None: (asked.append((title, text)) or True)
problems = []


def pump(sec=1.2):
    end = time.time() + sec
    while time.time() < end:
        app.update_idletasks(); app.update(); time.sleep(0.02)


def shot(name):
    pump(0.4)
    x, y, w, h = app.winfo_rootx(), app.winfo_rooty(), app.winfo_width(), app.winfo_height()
    ImageGrab.grab(bbox=(x, y, x + w, y + h)).save(os.path.join(OUT, name + ".png"))


def check(cond, msg):
    print(("ok   " if cond else "FAIL ") + msg)
    if not cond:
        problems.append(msg)


def scenario(label, tag):
    conn = app.screens["connect"]
    conn.demo_pick.set(label)
    conn._use_demo()
    yield 0.5
    app.show_screen("repair")
    rep = app.screens["repair"]
    rep.render(app.gamme.read(app.bridge))
    yield 1.5
    return rep


def steps():
        # 1) default device: reset disabled -> button inactive, reason shown
        rep = yield from scenario("HiKOKI · False lockout (BSL36A18)", "disabled")
        check(rep.rst_btn.cget("state") == "disabled", "disabled device: button inactive")
        check("disabled" in rep.rst_hint.cget("text").lower(), "disabled device: hint explains why")
        shot("rst_1_disabled")

        # 2) enabled device, reset clears the lockout
        rep = yield from scenario("HiKOKI · Lockout, reset enabled (BSL36A18)", "ready")
        check(rep.rst_btn.cget("state") == "normal", "ready device: button active")
        shot("rst_2_ready")
        rep._on_reset()
        yield 3.0
        check(len(asked) == 1, "a confirmation was asked before writing")
        check(app.bridge.resets_applied == 1, "the reset ran exactly once on the device")
        check("cleared" in rep.rst_result.cget("text").lower(), "outcome says the lockout was cleared")
        check(rep.view.verdict.value == "HEALTHY", "the re-read shows the pack HEALTHY")
        shot("rst_3_cleared")

        # 3) enabled device, the flag survives -> real fault
        rep = yield from scenario("HiKOKI · Lockout survives reset (BSL36A18)", "survives")
        rep._on_reset()
        yield 3.0
        check(app.bridge.resets_applied == 1, "survive scenario: ran once")
        check(rep.view.verdict.value == "REAL_FAULT", "after a surviving flag the re-read is a REAL_FAULT")
        shot("rst_4_survived")

        # 4) Makita: the legacy wizard screen, no HiKOKI button
        conn = app.screens["connect"]
        conn.demo_pick.set("LXT · Healthy (BL1860B)")
        conn._use_demo(); yield 0.5
        app.show_screen("repair"); yield 0.5
        check(type(app.screens["repair"]).__name__ == "RepairFrame", "Makita still gets its own repair wizard")


gen_it = steps()


def tick():
    try:
        delay = next(gen_it)
        app.after(int(delay * 1000), tick)
    except StopIteration:
        finish()
    except Exception:
        traceback.print_exc(); problems.append("exception"); finish()


def finish():
    print("PROBLEMS:", problems)
    app.destroy()


app.after(300, tick)
app.mainloop()
sys.exit(1 if problems else 0)
