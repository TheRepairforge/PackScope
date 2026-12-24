"""Differential test: firmware (PocketOBI) LXT read + decode + verdict vs packscope.gammes.makita.

One command (from the PackScope root):  python tests/diff_verdict_lxt/run_diff.py
Env: FW_DIR (firmware source dir, default ../PocketOBI), GFX_DIR, CXX (default g++), SEED,
     N_RANDOM, MAX_GROUPS (outcome groups printed per root-cause class, default 6),
     STRICT (1 = a known open class fails the run too).
Exit code 1 on a disagreement outside KNOWN_OPEN (any, with STRICT=1), 2 if the known-answer
self-check fails.  See README.md for the pack-image layout and the comparison.

Both sides are fed the SAME raw bytes, as a pack would clock them out:
  * firmware: driver.cpp serves the image on a fake OneWire bus; the real readAllData()
    (protocol.cpp sendCommand/readF0513Raw -> decode.cpp readStaticInfo/readLiveData/
    readF0513Cells) fills `bat`, then the real computeVerdict()/findHardwareFault() run.
  * Desk: a packscope.bridge.FakeBridge answers each bridge frame with exactly what the
    firmware's serviceBridge() would return for that image, then the real
    protocol.read_all(extended=False) -> decode.apply_* -> verdict.compute_verdict /
    find_hardware_fault run.
"""
import itertools
import math
import os
import random
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, ROOT)
FW_DIR = os.environ.get("FW_DIR", os.path.abspath(os.path.join(ROOT, "..", "PocketOBI")))
EXE = os.path.join(HERE, "build", "verdict_lxt_cpp" + (".exe" if os.name == "nt" else ""))

from packscope.bridge import FakeBridge                                # noqa: E402
from packscope.core.verdict import Verdict                             # noqa: E402
from packscope.gammes.makita import decode as D                        # noqa: E402
from packscope.gammes.makita import protocol as P                      # noqa: E402
from packscope.gammes.makita.models import HwFault                     # noqa: E402
from packscope.gammes.makita.verdict import compute_verdict, find_hardware_fault  # noqa: E402

CPP_VERDICT = [Verdict.UNKNOWN, Verdict.HEALTHY, Verdict.REPAIRABLE, Verdict.SUSPECT,
               Verdict.REAL_FAULT]                                     # enum Verdict, pocketobi.h
CPP_HW = [HwFault.NONE, HwFault.SENSE_WIRE, HwFault.WEAK_CELL, HwFault.IMBALANCE,
          HwFault.THERMISTOR]                                          # enum HwFault, pocketobi.h

# ---------------------------------------------------------------------------
# Vector = a dict of semantic parameters; image() turns it into the raw bytes a pack returns.
#   kind : std        0x33 frame + D7 live answer (two sensors, board_temp_valid true)
#          d7silent   0x33 frame answers, D7 all-FF -> F0513 cell set fallback (one sensor)
#          f0513      0x33 frame silent (ROM + payload all-FF) -> F0513 generation
#          romonly    ROM ID answers but the 32-byte 0x33 payload is all-FF
#          f0513_noid like f0513, but the raw 0x31 model read is silent too (FF FF)
#   c0..c4 : raw cell mV (u16), on D7 AND on the F0513 cell commands
#   pack   : raw pack mV (u16, D7 only; the F0513 path sums the cells)
#   t1, t2 : raw temperature, 1/10 K (u16). t1 = D7 offset 14 AND the F0513 temp command;
#            t2 = D7 offset 16
#   nib    : frame nybble 40 (failure code -> bat.locked)      n34 : frame nybble 34
#   bad    : bit0/1/2 = corrupt CS0/CS1/CS2 after recomputing   (0 = consistent frame)
#   frame  : None, or a seed for a fully random 32-byte frame (overrides nib/n34/bad)
#   model  : index into MODELS (the 16-byte MODEL answer): 0 = all-FF (silent), 1 = BL1850B,
#            2 = BL1415N (4S, read-only, #28), 3..7 = edge answers (see MODELS)
#   idv    : None (id from kind/model, see image()) or the 2 bytes the raw 0x31 read clocks out
#   lhole  : None or (start, end, fill): D7 bytes [start, end) replaced by `fill` (a partial
#            or dropped live answer); applied only when the D7 read answers at all
#   mhole  : None or (start, end, fill): same on the 32-byte 0x33 payload, after the checksums
# ---------------------------------------------------------------------------
FIELDS = ["kind", "c0", "c1", "c2", "c3", "c4", "pack", "t1", "t2", "nib", "n34", "bad",
          "frame", "model", "idv", "lhole", "mhole"]
T_25C = 2982                       # raw 1/10 K for ~25 C
BASE = dict(kind="std", c0=3600, c1=3600, c2=3600, c3=3600, c4=3600, pack=18000,
            t1=T_25C, t2=T_25C + 5, nib=0, n34=0, bad=0, frame=None, model=1, idv=None,
            lhole=None, mhole=None)

ROM = bytes([0x15, 0x06, 0x12, 0x01, 0x02, 0x03, 0x04, 0x05])
MODELS = {
    0: b"\xff" * 16,                 # silent MODEL answer ("LXT ?" unless the 0x31 id says, #36)
    1: b"BL1850B" + bytes(9),
    2: b"BL1415N" + bytes(9),        # 14.4 V LXT, 4S (#28)
    3: b"BL1460B" + bytes(9),        # 14.4 V LXT, 4S
    4: b"BL1860B" + bytes(9),
    5: b"XA12345" + bytes(9),        # printable, not a BL number
    6: b"BL18\x0150" + bytes(9),     # one non-printable byte in the first 7: not a model
    7: bytes(16),                    # all-00 answer: not a model
}
F0513_ID = bytes([0x30, 0x18])     # bytes clocked out for 0x31, in read order (b1, b2)
F0513_ID_14 = bytes([0x30, 0x14])  # -> "BL1430" (14.4 V, #28)
# Explicit 0x31 answers for idv (read order b1, b2): BL18xx in BCD (accepted by the firmware's
# #36 read on a frame-answering pack), BL14xx (refused there), non-BCD, a leading-zero BCD,
# noise, silent.
IDVS = [bytes([0x30, 0x18]), bytes([0x60, 0x18]), bytes([0x05, 0x18]), bytes([0x3A, 0x18]),
        bytes([0x30, 0x14]), bytes([0x40, 0x14]), bytes([0x5A, 0x3C]), b"\xff\xff", b"\x00\x00"]
# A plausible static frame body (bytes 0..31); checksums are recomputed in frame_bytes().
FRAME0 = bytes([0x15, 0x06, 0x12, 0x01, 0x02, 0x03, 0x04, 0x05, 0x11, 0x22, 0x33, 0x44,
                0x00, 0x10, 0x20, 0x30, 0x05, 0x00, 0x77, 0x00, 0x00, 0x00, 0x12, 0x34,
                0x56, 0x78, 0x10, 0x20, 0x00, 0x00, 0x00, 0x00])


def frame_bytes(v):
    if v["frame"] is not None:
        rnd = random.Random(v["frame"])
        return bytes(rnd.getrandbits(8) for _ in range(32))
    f = bytearray(FRAME0)
    D.nyb_set(f, 40, v["nib"])
    D.nyb_set(f, 34, v["n34"])
    D.nyb_set(f, 41, D.cs_calc(f, 0, 15))
    D.nyb_set(f, 42, D.cs_calc(f, 16, 31))
    D.nyb_set(f, 43, D.cs_calc(f, 32, 40))
    for bit, ny in ((1, 41), (2, 42), (4, 43)):
        if v["bad"] & bit:
            D.nyb_set(f, ny, D.nyb_get(f, ny) + 1)
    return bytes(f)


def u16(x):
    return bytes([x & 0xFF, (x >> 8) & 0xFF])


def hole(buf, h):
    if h is None:
        return buf
    s, e, fill = h
    b = bytearray(buf)
    for i in range(s, min(e, len(b))):
        b[i] = fill
    return bytes(b)


def image(v):
    """Raw pack image: (model16, rom8, msg32, live29, cells[5] x 2, temp2, id2)."""
    k = v["kind"]
    cells = [v["c%d" % i] for i in range(5)]
    model = MODELS[v["model"]]
    rom, msg = ROM, hole(frame_bytes(v), v["mhole"])
    if k in ("f0513", "f0513_noid"):
        rom, msg = b"\xff" * 8, b"\xff" * 32
    elif k == "romonly":
        msg = b"\xff" * 32
    if k == "d7silent" or k.startswith("f0513"):
        live = b"\xff" * 29
    else:
        live = hole(u16(v["pack"]) + b"".join(u16(c) for c in cells) + bytes(2)
                    + u16(v["t1"]) + u16(v["t2"]) + bytes(11), v["lhole"])
    fcells = [u16(c) for c in cells]
    temp = u16(v["t1"])
    if v["idv"] is not None:
        ident = v["idv"]
    else:
        ident = b"\xff\xff" if k == "f0513_noid" else (
            F0513_ID_14 if v["model"] in (2, 3) else F0513_ID)
    return model, rom, msg, live, fcells, temp, ident


def to_line(v):
    model, rom, msg, live, fcells, temp, ident = image(v)
    return (model + rom + msg + live + b"".join(fcells) + temp + ident).hex()


def desk_bridge(v):
    """FakeBridge answering each frame with what the firmware's serviceBridge() returns."""
    model, rom, msg, live, fcells, temp, ident = image(v)
    b = FakeBridge()
    b.add(P.MODEL_CMD, model)
    b.add(P.READ_DATA_CMD, live)
    b.add(P.READ_MSG_CMD, rom + msg)                    # 0x33: ROM then payload
    for cmd, c in zip(P.F0513_VCELL_CMDS, fcells):
        b.add(cmd, c)
    b.add(P.F0513_TEMP_CMD, temp)
    b.add(P.F0513_MODEL_CMD, bytes([ident[1], ident[0]]))   # bridge: rsp[0]=b2, rsp[1]=b1
    return b


# ---------------------------------------------------------------------------
# Outcome = (verdict, hw fault, group, Dec). Dec holds the decode fields both sides expose, in
# the integer units driver.cpp prints (mV, 0.1 C; rounded half away from zero like lround).
# ---------------------------------------------------------------------------
DEC_FIELDS = ["valid", "f0513", "cc", "locked", "clocked", "btv", "tcv", "pack", "c0", "c1",
              "c2", "c3", "c4", "diff", "t1", "t2", "model"]


def lround(x):
    return int(math.copysign(math.floor(abs(x) + 0.5), x))


def py_eval(v):
    r = P.read_all(desk_bridge(v), extended=False)
    ver = compute_verdict(r)
    hw, grp, _ = find_hardware_fault(r)
    cells = list(r.cell) + [0.0] * (5 - len(r.cell))
    dec = dict(valid=int(bool(r.valid)), f0513=int(r.is_f0513), cc=r.cell_count,
               locked=int(r.locked), clocked=int(r.charger_locked), btv=int(r.board_temp_valid),
               tcv=int(r.temp_cell_valid), pack=lround(r.pack_voltage * 1000.0),
               diff=lround(r.cell_diff * 1000.0), t1=lround(r.temp_cell * 10.0),
               t2=lround(r.temp_mosfet * 10.0), model=r.model)
    for i in range(5):
        dec["c%d" % i] = lround(cells[i] * 1000.0)
    return ver, hw, grp, dec


def cpp_eval(vecs):
    data = "\n".join(to_line(v) for v in vecs) + "\n"
    r = subprocess.run([EXE], input=data, capture_output=True, text=True, check=True)
    res = []
    for ln in r.stdout.split("\n"):
        if not ln.strip():
            continue
        f = ln.split(" ")
        n = list(map(int, f[:19]))
        dec = dict(zip(DEC_FIELDS[:-1], n[3:19]))
        dec["model"] = bytes.fromhex(f[19]).decode("latin-1") if len(f) > 19 else ""
        res.append((CPP_VERDICT[n[0]], CPP_HW[n[1]], n[2], dec))
    assert len(res) == len(vecs), (len(res), len(vecs))
    return res


def compare(fw, desk):
    """Names of what differs, () when the two sides agree.
    'verdict': the verdict always; the hardware-fault kind + group only when one side has a
    pack (verdict != UNKNOWN) - the wizard / unlock gate never runs without one.
    Decode fields: 'valid' always; the rest only when both sides kept the read (the firmware
    leaves stale fields behind on a rejected read). Cells past the firmware's cell count, the
    board sensor without a board read, and the cell sensor marked unanswered are not compared."""
    out = []
    if not (fw[0] == Verdict.UNKNOWN and desk[0] == Verdict.UNKNOWN) and fw[:3] != desk[:3]:
        out.append("verdict")
    a, b = fw[3], desk[3]
    if a["valid"] != b["valid"]:
        out.append("valid")
    elif a["valid"]:
        for k in ("f0513", "cc", "locked", "clocked", "btv", "tcv", "pack", "diff", "model"):
            if a[k] != b[k]:
                out.append(k)
        for i in range(min(a["cc"], b["cc"])):
            if a["c%d" % i] != b["c%d" % i]:
                out.append("c%d" % i)
        if a["tcv"] and b["tcv"] and a["t1"] != b["t1"]:
            out.append("t1")
        if a["btv"] and b["btv"] and a["t2"] != b["t2"]:
            out.append("t2")
    return tuple(out)


def sig(fw, desk):
    """What a disagreement is, for grouping and for minimise(): the verdict pair when the
    verdict differs, plus the names of the differing decode fields."""
    d = compare(fw, desk)
    return (fw[:3], desk[:3]) if "verdict" in d else None, d


# ---------------------------------------------------------------------------
# Vectors
# ---------------------------------------------------------------------------
CELL_B = [0, 1, 99, 100, 101, 499, 500, 501, 1999, 2000, 2001, 2499, 2500, 2501, 3600,
          4200, 4999, 5000, 5001, 65535]
PACK_B = [0, 4999, 5000, 5001, 9999, 10000, 10001, 18000, 21999, 22000, 22001, 29560, 65535]
# 1/10 K: 2531 = -20.05 C, 2532 = -19.95 C; 3531 = 79.95 C, 3532 = 80.05 C; 2430 = -30 C pinned
TEMP_B = [0, 2430, 2530, 2531, 2532, 2533, T_25C, 3530, 3531, 3532, 3533, 65535]
# The raw window a temperature word must sit in to be a reading at all (#94 M2): 1732..5232
TEMP_W = [0, 1, 1000, 1731, 1732, 1733, 2430, 3720, 5231, 5232, 5233, 0xFDE8, 0xFFFE, 0xFFFF]
LOCK_CTX = [dict(), dict(nib=3), dict(n34=3), dict(bad=1), dict(bad=2), dict(bad=4)]
TEMP_CTX = [dict(), dict(t1=2430), dict(t2=3532), dict(t2=T_25C + 101), dict(t1=2531, t2=2532)]
KINDS3 = ["std", "d7silent", "f0513"]
KINDS5 = ["std", "d7silent", "f0513", "romonly", "f0513_noid"]


def V(**kw):
    return dict(BASE, **kw)


def boundary_vectors():
    out = []
    # A. one cell swept over every cell threshold, x pack voltage, x lock / temperature context
    for kind in KINDS3:
        packs = PACK_B if kind == "std" else [18000]
        for pos, cv, pk, lc, tc in itertools.product(range(5), CELL_B, packs, LOCK_CTX, TEMP_CTX):
            v = V(kind=kind, pack=pk, **lc, **tc)
            v["c%d" % pos] = cv
            out.append(v)
    # B. spread exact boundaries (DIFF_WARN 150 mV / DIFF_BAD 300 mV) at every magnitude: one
    #    cell at lo, the others at lo + d (the max), and the mirror (one high cell)
    for kind in KINDS3:
        for lo in range(1990, 4201):
            for d in (149, 150, 151, 299, 300, 301):
                pos = lo % 5
                v = V(kind=kind, pack=5 * lo + 4 * d)
                for i in range(5):
                    v["c%d" % i] = lo if i == pos else lo + d
                out.append(v)
                if lo % 3 == 0:
                    w = V(kind=kind, pack=5 * lo + d)
                    for i in range(5):
                        w["c%d" % i] = lo + d if i == pos else lo
                    out.append(w)
    # C. uniform low cells around 0.1 / SENSE / DEAD / MIN (no spread), std pack 5/10 V edges
    for kind in KINDS3:
        for cv in range(0, 2700, 1) if kind == "std" else range(0, 2700, 3):
            for pk in ([5000, 10000, 10001, 18000] if kind == "std" else [0]):
                out.append(V(kind=kind, c0=cv, c1=cv, c2=cv, c3=cv, c4=cv, pack=pk))
    # D. temperatures: two-sensor sweep around -20 / +80 and the 10 C spread (std),
    #    and single-sensor sweeps (d7silent / f0513)
    for t1 in range(2480, 3600):
        for d in (-101, -100, -99, 0, 99, 100, 101):
            out.append(V(t1=t1, t2=t1 + d))
            out.append(V(t1=t1 + d, t2=t1))
    for t2 in TEMP_B:
        for t1 in TEMP_B:
            out.append(V(t1=t1, t2=t2))
    for kind in ("d7silent", "f0513"):
        for t1 in list(range(2400, 3700)) + [0, 65535]:
            out.append(V(kind=kind, t1=t1, t2=0))
    # E. F0513-path pack sum around 5 V and 10 V (packVoltage = float sum of the cells)
    for kind in ("d7silent", "f0513"):
        for centre in (1000, 2000):
            for ds in itertools.product(range(-2, 3), repeat=5):
                v = V(kind=kind)
                for i in range(5):
                    v["c%d" % i] = centre + ds[i]
                out.append(v)
    # F. lock nibble x charger-lock causes x cell profiles x path
    profiles = [dict(), dict(c0=2200, c1=2200, c2=2200, c3=2200, c4=2200),
                dict(c2=1900), dict(c3=3200), dict(t1=2430), dict(t2=T_25C + 150),
                dict(c1=100, c2=100)]
    for kind in ("std", "d7silent", "romonly"):
        for nib, n34, bad, pr in itertools.product(range(16), (0, 1, 3, 15), range(8), profiles):
            out.append(V(kind=kind, nib=nib, n34=n34, bad=bad, **pr))
    # G. orchestration edges: ROM-only frame, silent F0513 id, every MODEL answer, all paths
    for kind in KINDS5:
        for model in MODELS:
            for pr in profiles + [dict(c0=65535), dict(pack=4000), dict(c4=0, pack=14400)]:
                out.append(V(kind=kind, model=model, **pr))
    # H. read plausibility (#54): every cell swept across 5 V on the D7 path, the pack field
    #    across 22 V, the F0513 cell sum across 22 V, and the issue #16 fingerprint (a
    #    marginal D7 answer whose bytes all trend to 0xFF).
    for kind in KINDS3:
        for pos in range(5):
            for cv in range(4990, 5011):
                v = V(kind=kind)
                v["c%d" % pos] = cv
                out.append(v)
    for pk in range(21950, 22051):
        out.append(V(pack=pk))
        out.append(V(pack=pk, c0=5001))
    for kind in ("d7silent", "f0513"):
        for ds in itertools.product(range(-2, 3), repeat=5):
            v = V(kind=kind)
            for i in range(5):
                v["c%d" % i] = 4400 + ds[i]
            out.append(v)
    for kind in ("std", "romonly"):
        for model in (0, 1):
            out.append(V(kind=kind, model=model, pack=29560, c0=62320, c1=63350, c2=63350,
                         c3=63480, c4=63480, t1=63482, t2=59382))
    # I. temperature-word window (#94 M2): each sensor word at the raw window edges and at the
    #    unanswered values (0xFFFF, a tail trending to 0xFF, 00 00), on every path, with a
    #    second-sensor and a lock context, 5S and 4S models
    for kind in KINDS3:
        for tw, other, model, lc in itertools.product(TEMP_W, (T_25C, 2430, 3532, 0xFFFF),
                                                      (1, 2, 0), LOCK_CTX[:3]):
            out.append(V(kind=kind, t1=tw, t2=other, model=model, **lc))
            if kind == "std":
                out.append(V(kind=kind, t1=other, t2=tw, model=model, **lc))
    # J. partial D7 answers: the tail dropped from every byte (FF and 00 fill), and every
    #    single 16-bit word missing, on 5S and 4S models and two cell profiles
    for model, pr in itertools.product((1, 2, 0), (dict(), dict(c2=1900), dict(c4=0))):
        for s in range(29):
            for fill in (0xFF, 0x00):
                out.append(V(model=model, lhole=(s, 29, fill), **pr))
                out.append(V(model=model, lhole=(s, s + 1, fill), **pr))
                if s % 2 == 0:
                    out.append(V(model=model, lhole=(s, s + 2, fill), **pr))
    # K. partial 0x33 frames: the tail dropped from every byte, and every single byte missing,
    #    FF and 00 fill, under each lock context, on the D7 and the D7-silent paths
    for kind, lc in itertools.product(("std", "d7silent"), LOCK_CTX):
        for s in range(32):
            for fill in (0xFF, 0x00):
                out.append(V(kind=kind, mhole=(s, 32, fill), **lc))
                out.append(V(kind=kind, mhole=(s, s + 1, fill), **lc))
    # L. the F0513 id read (0x31): every id answer x every MODEL answer x every path, with a
    #    fifth reading in the "4S pack, no fifth cell" band (5..10 V) and around it; the
    #    other four cells across the 2.0 V and 5.0 V edges of the firmware's 4S rule
    fifth = [0, 3600, 4999, 5000, 5001, 6500, 9999, 10000, 10001, 65535]
    four = [1999, 2000, 2001, 3600, 4200, 5000, 5001]
    for kind, model, idv in itertools.product(KINDS5, MODELS, IDVS):
        for c4 in fifth:
            out.append(V(kind=kind, model=model, idv=idv, c4=c4, pack=14400 + c4))
        for c in four:
            out.append(V(kind=kind, model=model, idv=idv, c0=c, c1=c, c2=c, c3=c, c4=6500,
                         pack=4 * c))
            out.append(V(kind=kind, model=model, idv=idv, c1=c, c4=6500, pack=3 * 3600 + c))
    return out


def random_vectors(n, seed):
    rnd = random.Random(seed)
    kinds = ["std"] * 6 + ["d7silent"] * 2 + ["f0513"] * 2 + ["romonly", "f0513_noid"]
    out = []
    for _ in range(n):
        v = V(kind=rnd.choice(kinds))
        m = rnd.random()
        for i in range(5):
            if m < 0.35:
                c = rnd.randint(3000, 4200)
            elif m < 0.7:
                c = rnd.choice([100, 500, 2000, 2500, 3600]) + rnd.randint(-3, 3)
            elif m < 0.95:
                c = rnd.randint(0, 4400)
            else:
                c = rnd.choice([0, 65535, rnd.randint(0, 65535)])
            v["c%d" % i] = max(0, c)
        if rnd.random() < 0.08:                     # a fifth reading in the 4S band
            v["c4"] = rnd.randint(5000, 10001)
        cells = [v["c%d" % i] for i in range(5)]
        r = rnd.random()
        v["pack"] = (sum(cells) & 0xFFFF if r < 0.7 else
                     rnd.choice([4999, 5000, 5001, 9999, 10000, 10001]) if r < 0.85 else
                     rnd.randint(0, 65535))
        r = rnd.random()
        if r < 0.55:
            v["t1"] = rnd.randint(2600, 3400)
            v["t2"] = v["t1"] + rnd.randint(-120, 120)
        elif r < 0.8:
            v["t1"] = rnd.choice([2430, 2531, 2532, 3531, 3532, T_25C]) + rnd.randint(-2, 2)
            v["t2"] = rnd.choice([2430, 2531, 2532, 3531, 3532, T_25C]) + rnd.randint(-2, 2)
        elif r < 0.9:
            v["t1"] = rnd.choice(TEMP_W) + rnd.randint(-1, 1) & 0xFFFF
            v["t2"] = rnd.choice(TEMP_W + [T_25C] * 4) + rnd.randint(-1, 1) & 0xFFFF
        else:
            v["t1"] = rnd.randint(0, 65535)
            v["t2"] = rnd.randint(0, 65535)
        if rnd.random() < 0.25:
            v["frame"] = rnd.getrandbits(32)
        else:
            v["nib"] = rnd.choice([0] * 6 + list(range(16)))
            v["n34"] = rnd.choice([0] * 6 + [1, 3, 15])
            v["bad"] = rnd.choice([0] * 6 + list(range(8)))
        m = rnd.random()
        v["model"] = (0 if m < 0.12 else 2 if m < 0.32 else
                      rnd.choice([3, 4, 5, 6, 7]) if m < 0.4 else 1)
        if rnd.random() < 0.2:
            v["idv"] = rnd.choice(IDVS + [bytes([rnd.getrandbits(8), rnd.getrandbits(8)])])
        if rnd.random() < 0.1:
            s = rnd.randrange(29)
            v["lhole"] = (s, rnd.choice([29, s + 1, s + 2]), rnd.choice([0xFF, 0x00]))
        if rnd.random() < 0.08:
            s = rnd.randrange(32)
            v["mhole"] = (s, rnd.choice([32, s + 1]), rnd.choice([0xFF, 0x00]))
        out.append(v)
    return out


def minimise(v, s):
    """Reset each field to BASE while the same disagreement signature persists."""
    m = dict(v)
    for k in FIELDS:
        if m[k] == BASE[k]:
            continue
        t = dict(m)
        t[k] = BASE[k]
        if sig(cpp_eval([t])[0], py_eval(t)) == s:
            m = t
    return m


# Root-cause classes still open by design, each with the document that decides it. They are
# reported in full but do not fail the run unless STRICT=1. See README.md "Known open classes".
KNOWN_OPEN = {
    "MODEL_FROM_0x31_ID": "firmware readStaticInfo() names an unlocked silent-MODEL pack from the "
                          "0x31 id read (#36); the Desk does not send that read and shows the "
                          "voltage class ('LXT 18V' / 'LXT ?')",
}


def classify(v, fw, desk):
    """Root-cause class of a disagreement (first match wins). See README.md."""
    a, b = fw[3], desk[3]
    model, rom, msg, live, fcells, temp, ident = image(v)
    if (compare(fw, desk) == ("model",) and b["model"] in ("LXT ?", "LXT 18V")
            and a["model"].startswith("BL18")):
        return "MODEL_FROM_0x31_ID"
    if msg == b"\xff" * 32 and rom != b"\xff" * 8:
        return "ROUTE_ROM_ONLY"
    if v["kind"] == "f0513_noid":
        return "F0513_SILENT_ID"
    if any(v["c%d" % i] == 100 for i in range(5)):
        return "CELL_AT_0V1"
    if v["kind"] == "std" and abs(v["t2"] - v["t1"]) == 100:
        return "TEMP_SPREAD_10C"
    return "OTHER"


def fmt(o):
    return "%s/%s/g%d" % (o[0].value, o[1].value, o[2])


def fmt_dec(o, names):
    return ",".join("%s=%r" % (k, o[3][k]) for k in names if k in o[3])


# Known answers, checked on BOTH sides before the diff, so a broken fake bus (e.g. everything
# reading UNKNOWN) cannot pass as "no disagreement".
KNOWN = [
    (V(), (Verdict.HEALTHY, HwFault.NONE, 0)),
    (V(nib=3), (Verdict.REPAIRABLE, HwFault.NONE, 0)),
    (V(n34=3), (Verdict.REPAIRABLE, HwFault.NONE, 0)),
    (V(bad=1), (Verdict.REPAIRABLE, HwFault.NONE, 0)),
    (V(c0=2200, c1=2200, c2=2200, c3=2200, c4=2200, pack=11000), (Verdict.SUSPECT, HwFault.NONE, 0)),
    (V(c2=1900), (Verdict.REAL_FAULT, HwFault.WEAK_CELL, 3)),
    (V(c3=3200), (Verdict.REAL_FAULT, HwFault.IMBALANCE, 4)),
    (V(c1=0), (Verdict.REAL_FAULT, HwFault.SENSE_WIRE, 2)),
    (V(t1=2430), (Verdict.REAL_FAULT, HwFault.THERMISTOR, 0)),
    (V(t2=T_25C + 150), (Verdict.SUSPECT, HwFault.NONE, 0)),
    (V(pack=4999), (Verdict.UNKNOWN, HwFault.NONE, 0)),
    (V(kind="d7silent", t1=2430), (Verdict.REAL_FAULT, HwFault.THERMISTOR, 0)),
    (V(kind="d7silent", t2=0), (Verdict.HEALTHY, HwFault.NONE, 0)),
    (V(kind="f0513", t1=2430, nib=3), (Verdict.HEALTHY, HwFault.NONE, 0)),
    (V(kind="f0513", c4=65535), (Verdict.UNKNOWN, HwFault.NONE, 0)),
    # #54: a D7 cell past 5 V or a pack past 22 V is no read, on every path
    (V(c4=5001), (Verdict.UNKNOWN, HwFault.NONE, 0)),
    (V(c4=5000), (Verdict.REAL_FAULT, HwFault.IMBALANCE, 1)),
    (V(pack=22000), (Verdict.HEALTHY, HwFault.NONE, 0)),
    (V(pack=22001), (Verdict.UNKNOWN, HwFault.NONE, 0)),
    (V(kind="f0513", c0=4401, c1=4401, c2=4400, c3=4400, c4=4400), (Verdict.UNKNOWN, HwFault.NONE, 0)),
    (V(pack=29560, c0=62320, c1=63350, c2=63350, c3=63480, c4=63480, t1=63482, t2=59382),
     (Verdict.UNKNOWN, HwFault.NONE, 0)),
    # #94 M2: a temperature word outside 1732..5232 (0.1 K) is no read on the D7 path and on a
    # standard pack's fallback; a genuine F0513 pack keeps the read; -100 C itself is a reading
    (V(t1=1731), (Verdict.UNKNOWN, HwFault.NONE, 0)),
    (V(t2=5233), (Verdict.UNKNOWN, HwFault.NONE, 0)),
    (V(t2=0xFDE8), (Verdict.UNKNOWN, HwFault.NONE, 0)),
    (V(t1=1732), (Verdict.REAL_FAULT, HwFault.THERMISTOR, 0)),
    (V(kind="d7silent", t1=0xFFFF), (Verdict.UNKNOWN, HwFault.NONE, 0)),
    (V(kind="f0513", t1=0xFFFF), (Verdict.HEALTHY, HwFault.NONE, 0)),
    (V(kind="f0513", t1=0), (Verdict.HEALTHY, HwFault.NONE, 0)),
    # #28 / D64: a BL14xx model is 4S on both paths (cell 5 reads 0)
    (V(model=2, c4=0, pack=14400), (Verdict.HEALTHY, HwFault.NONE, 0)),
    (V(kind="f0513", model=2, c4=0), (Verdict.HEALTHY, HwFault.NONE, 0)),
    # a D7 tail dropped from the temperature words on: no read
    (V(lhole=(14, 29, 0xFF)), (Verdict.UNKNOWN, HwFault.NONE, 0)),
    (V(lhole=(18, 29, 0xFF)), (Verdict.HEALTHY, HwFault.NONE, 0)),
]


def self_check():
    cres = cpp_eval([v for v, _ in KNOWN])
    ok = True
    for (v, want), c in zip(KNOWN, cres):
        p = py_eval(v)
        same = (lambda o: o[0] == want[0]) if want[0] == Verdict.UNKNOWN else (lambda o: o[:3] == want)
        if not (same(c) and same(p)):     # hw fault is not compared without a pack (see compare())
            ok = False
            print("SELF-CHECK FAILED: %s want=%s fw=%s desk=%s" % (
                {k: v[k] for k in FIELDS if v[k] != BASE[k]}, fmt(want), fmt(c), fmt(p)))
    if not ok:
        sys.exit(2)


def main():
    subprocess.run(["sh", os.path.join(HERE, "build.sh")], check=True,
                   env=dict(os.environ, FW_DIR=FW_DIR))
    self_check()
    seed = int(os.environ.get("SEED", "20261008"))
    nrand = int(os.environ.get("N_RANDOM", "60000"))
    max_out = int(os.environ.get("MAX_GROUPS", "6"))
    strict = os.environ.get("STRICT", "0") == "1"
    bvec = boundary_vectors()
    rvec = random_vectors(nrand, seed)
    vecs = bvec + rvec
    cres = cpp_eval(vecs)
    bad = []
    for v, c in zip(vecs, cres):
        p = py_eval(v)
        if compare(c, p):
            bad.append((v, c, p))
    print("vectors: %d (boundary %d, random %d, seed %d)" % (len(vecs), len(bvec), len(rvec), seed))
    cover = {}
    for c in cres:
        cover[(c[0].value, c[1].value)] = cover.get((c[0].value, c[1].value), 0) + 1
    print("firmware outcome coverage: " + ", ".join(
        "%s/%s=%d" % (a, b, n) for (a, b), n in sorted(cover.items())))
    dcov = {}
    for c in cres:
        d = c[3]
        if d["valid"]:
            k = ("F0513" if d["f0513"] else "std", "%dS" % d["cc"],
                 "LXT ?" if d["model"] == "LXT ?" else "model", "tcv" if d["tcv"] else "t--")
            dcov[k] = dcov.get(k, 0) + 1
    print("firmware decode coverage (valid reads): " + ", ".join(
        "%s=%d" % ("/".join(k), n) for k, n in sorted(dcov.items())))
    print("disagreements: %d" % len(bad))
    classes = {}
    for v, c, p in bad:
        classes.setdefault(classify(v, c, p), {}).setdefault(sig(c, p), []).append((v, c, p))
    failing = 0
    for cls, outs in sorted(classes.items(), key=lambda kv: -sum(map(len, kv[1].values()))):
        total = sum(map(len, outs.values()))
        nverd = sum(len(vs) for (vp, d), vs in outs.items() if vp is not None and vp[0][0] != vp[1][0])
        known = cls in KNOWN_OPEN
        if not known or strict:
            failing += total
        print("\n== %s%s: %d vectors (%d with a different verdict), %d outcome groups"
              % (cls, " (known, open)" if known else "", total, nverd, len(outs)))
        if known:
            print("   " + KNOWN_OPEN[cls])
        for s, vs in sorted(outs.items(), key=lambda kv: -len(kv[1]))[:max_out]:
            m = min((minimise(v, s) for v, _, _ in vs[:3]),
                    key=lambda m: sum(m[k] != BASE[k] for k in FIELDS))
            diff = {k: m[k] for k in FIELDS if m[k] != BASE[k]}
            fw, desk = cpp_eval([m])[0], py_eval(m)
            names = [n for n in s[1] if n != "verdict"]
            extra = ("  [%s] fw{%s} desk{%s}" % (",".join(names), fmt_dec(fw, names),
                                                fmt_dec(desk, names))) if names else ""
            print("  [%d] fw=%s desk=%s%s\n      minimal: %s"
                  % (len(vs), fmt(fw), fmt(desk), extra, diff))
        if len(outs) > max_out:
            print("  ... %d more outcome groups (raise MAX_GROUPS)" % (len(outs) - max_out))
    print("\nBASE = std pack, 5 x 3600 mV, pack 18000 mV, t1/t2 2982/2987 (25.05/25.55 C), "
          "clean frame, ASCII model BL1850B, default F0513 id")
    return 1 if failing else 0


if __name__ == "__main__":
    sys.exit(main())
