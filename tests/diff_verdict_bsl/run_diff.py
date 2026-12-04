"""Differential test: firmware verdict.cpp + reset.cpp vs packscope.gammes.hikoki.verdict.

One command (from the PackScope root):  python tests/diff_verdict_bsl/run_diff.py
Env: FW_DIR (firmware source dir, default ../PocketOBI-BSL), CXX (default g++),
     SEED, N_RANDOM.  Exit code 1 if any disagreement.  See README.md for the field mapping.
"""
import itertools
import os
import random
import re
import struct
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, ROOT)
FW_DIR = os.environ.get("FW_DIR", os.path.abspath(os.path.join(ROOT, "..", "PocketOBI-BSL")))
EXE = os.path.join(HERE, "build", "verdict_cpp" + (".exe" if os.name == "nt" else ""))

from packscope.core.verdict import Verdict                      # noqa: E402
from packscope.gammes.hikoki.model import MVBatteryData, ResetConfidence   # noqa: E402
from packscope.gammes.hikoki import verdict as V                # noqa: E402

FIELDS = ["valid", "fuse", "crit", "count", "c0", "c1", "c2", "c3", "c4", "spread", "is18",
          "bankL", "bankH", "codeFault", "survived", "codeSuspect", "faultFam", "suspectFam",
          "modelId", "f0", "f1", "f2", "f3", "f4", "f5", "f6",
          "r0", "r1", "r2", "r3", "r4", "r5", "r16", "socV"]
FLOATS = {"c0", "c1", "c2", "c3", "c4", "spread", "bankL", "bankH", "socV"}
CPP_VERDICT = {0: Verdict.UNKNOWN, 1: Verdict.HEALTHY, 2: Verdict.REPAIRABLE,
               3: Verdict.SUSPECT, 4: Verdict.REAL_FAULT}   # enum Verdict in pocketobi_bsl.h
CPP_RC = {0: ResetConfidence.NONE, 1: ResetConfidence.LIKELY, 2: ResetConfidence.FUTILE,
          3: ResetConfidence.POSSIBLE}                  # reset.h enum order (POSSIBLE since D83)
OUT_NAMES = ("verdict", "reason", "action", "resetConfidence", "nonResettable", "packLocked",
             "makerBroken", "makerKnown", "socBits", "lf0", "lf1", "lf2", "lf3", "lf4", "lf5",
             "lf6", "lockByte1016")
NAN = float("nan")
INF = float("inf")

# Model ids exercised: every family (36, 36B, 18M), unknown / non-battery ids, the characterised id.
MODELS = (0, 1, 2, 3, 7, 10, 12, 13, 16, 22, 23, 28, 255)


def f32(x):
    if x != x or x in (INF, -INF):
        return x
    return struct.unpack("f", struct.pack("f", x))[0]


def str_ids():
    """StrId enum names in order, parsed from the firmware header (names only)."""
    txt = open(os.path.join(FW_DIR, "strings_i18n.h"), encoding="utf-8").read()
    body = re.search(r"enum StrId\s*\{(.*?)\};", txt, re.S).group(1)
    body = re.sub(r"//[^\n]*", "", body)
    body = re.sub(r"/\*.*?\*/", "", body, flags=re.S)
    return [n.strip() for n in body.split(",") if n.strip()]


BASE = dict(valid=1, fuse=0, crit=0, count=5, c0=3.6, c1=3.6, c2=3.6, c3=3.6, c4=3.6,
            spread=0.0, is18=0, bankL=18.0, bankH=18.0, codeFault=0, survived=0,
            codeSuspect=0, faultFam=0, suspectFam=0, modelId=2,
            f0=0, f1=0, f2=0, f3=0, f4=0, f5=0, f6=0,
            r0=0, r1=0, r2=0, r3=0, r4=0, r5=0, r16=0, socV=18.0)
BASE = {k: (f32(v) if k in FLOATS else v) for k, v in BASE.items()}


def mv(x):  # millivolts -> float32 volts, as the decoder produces them
    return f32(x / 1000.0)


def neighbours(x):
    """x and its two float32 neighbours (1 ulp)."""
    i = struct.unpack("I", struct.pack("f", x))[0]
    return [struct.unpack("f", struct.pack("I", i + d))[0] for d in (-1, 0, 1)]


# thresholds (mV): CELL_V_DEAD 2000, CELL_V_MIN 2500, DIFF_BAD 300 (spread and bank-to-bank),
# DIFF_BANK_CHECK 60 (bank-to-bank per cell on an unlocked pack, D85)
CELL_B = sorted({mv(m) for m in (1999, 2000, 2001, 2499, 2500, 2501, 0, 1, 3600, 4200)}
                | set(neighbours(f32(2.0))) | set(neighbours(f32(2.5))) | {f32(-1.0), INF},
                key=lambda x: (x != x, x)) + [NAN]
SPREAD_B = sorted({mv(m) for m in (0, 1, 299, 300, 301, 150, 151)} | set(neighbours(f32(0.3)))
                  | {INF, f32(-0.3)}, key=lambda x: (x != x, x)) + [NAN]
SOC_B = sorted({f32(x) for x in (14.5, 16.0, 16.935, 17.93, 18.705, 19.41, 20.25)
                for x in neighbours(f32(x))} | {f32(0.0), f32(-1.0), f32(25.0), INF, -INF}
               | {f32(14.5 + 0.0137 * i) for i in range(450)},
               key=lambda x: (x != x, x)) + [NAN]

BANK_PAIRS = []
for cnt in (1, 2, 3, 4, 5):
    for d in (299, 300, 301, -299, -300, -301, 59, 60, 61, -59, -60, -61, 0):
        for avgH_mv in (3600, 2000):
            avgL = f32((avgH_mv + d) / 1000.0)
            bl = f32(avgL * cnt)
            bh = f32(avgH_mv / 1000.0 * 5)
            for nb in neighbours(bl):
                BANK_PAIRS.append((cnt, nb, bh))
BANK_PAIRS += [(0, 18.0, 18.0), (5, 0.0, 0.0), (5, NAN, 18.0), (5, 18.0, NAN),
               (5, INF, 18.0), (5, -1.0, 18.0)]
BANK_PAIRS = [(c, f32(a), f32(b)) for c, a, b in BANK_PAIRS]

RAW_VALUES = (-1, 0, 1, 2, 0x10, 0x80, 0xFF, 0x100, 0x101, 0x1FF, 0xFFFF)


def lock(**bytes_):
    return {"f%d" % i: bytes_.get("f%d" % i, 0) for i in range(7)}


def boundary_vectors():
    out = []
    # Lock contexts in register order: none, each characterised pair, both, a characterised pair
    # plus an uncharacterised bit, over-discharge-only, over-voltage, R1016[69].
    contexts = [{}, lock(f3=0x80), lock(f5=0x10), lock(f3=0x80, f5=0x10), lock(f3=0x80, f5=0x90),
                lock(f5=0x02), lock(f5=0x02, f0=0x08), lock(f1=0x01), lock(f0=0x01), lock(f6=0x01),
                dict(lock(f3=0x80), survived=1), dict(codeSuspect=1, suspectFam=6),
                dict(lock(f5=0x10), codeSuspect=1, suspectFam=7),
                dict(codeFault=1, faultFam=2), dict(is18=1), dict(valid=0),
                {"c%d" % i: f32(2.2) for i in range(5)},
                dict(lock(f3=0x80), **{"c%d" % i: f32(2.2) for i in range(5)})]
    for ctx in contexts:
        for model in (2, 3, 10):
            for ci in range(5):
                for c in CELL_B:
                    v = dict(BASE, modelId=model, **ctx); v["c%d" % ci] = c; out.append(v)
            for sp in SPREAD_B:
                v = dict(BASE, modelId=model, **ctx); v["spread"] = sp; out.append(v)
        for cnt, bl, bh in BANK_PAIRS:
            for is18 in (0, 1):
                v = dict(BASE, **ctx); v.update(count=cnt, bankL=bl, bankH=bh, is18=is18)
                out.append(v)
    # Flags / codes cross product.
    for (valid, fuse, crit, cf, lk, surv, cs, is18, ffam, sfam) in itertools.product(
            (0, 1), (0, 1), (0, 1), (0, 1), (0, 1, 2, 3), (0, 1), (0, 1), (0, 1),
            (0, 1, 2, 3, 12, 13, 255), (0, 3, 5, 6, 7, 12, 255)):
        lkd = (lock(), lock(f3=0x80), lock(f5=0x02), lock(f0=0x41))[lk]
        for cell, spread in ((3.6, 0.0), (2.2, 0.0), (2.2, 0.31), (1.9, 0.0), (2.5, 0.3),
                             (2.0, 0.3)):
            v = dict(BASE, valid=valid, fuse=fuse, crit=crit, codeFault=cf, survived=surv,
                     codeSuspect=cs, is18=is18, faultFam=ffam, suspectFam=sfam,
                     spread=f32(spread), **lkd)
            for i in range(5):
                v["c%d" % i] = f32(cell)
            out.append(v)
    # Every single lock bit, every model, against cells / spread / survived / suspect code.
    for model in MODELS:
        for idx in range(7):
            for bit in range(8):
                for cell, spread, surv, cs in itertools.product(
                        (3.6, 2.2, 1.9), (0.0, 0.31), (0, 1), (0, 1)):
                    v = dict(BASE, modelId=model, survived=surv, codeSuspect=cs, suspectFam=7,
                             spread=f32(spread))
                    v["f%d" % idx] = 1 << bit
                    for i in range(5):
                        v["c%d" % i] = f32(cell)
                    out.append(v)
    # Every pair of lock bits on the characterised model and three others (reason order, action).
    bits = [(i, b) for i in range(7) for b in range(8)]
    for model in (2, 3, 10, 13):
        for (i1, b1), (i2, b2) in itertools.combinations(bits, 2):
            v = dict(BASE, modelId=model)
            v["f%d" % i1] |= 1 << b1
            v["f%d" % i2] |= 1 << b2
            out.append(v)
    # Raw lock fields -> lock bytes (mvLockFlagsFrom / mvLockByte), every model.
    for model in MODELS:
        for k in range(7):
            for raw in RAW_VALUES:
                v = dict(BASE, modelId=model)
                v["r16" if k == 6 else "r%d" % k] = raw
                out.append(v)
    # State-of-charge breakpoints.
    for sv in SOC_B:
        out.append(dict(BASE, socV=sv))
    for cnt in range(0, 6):
        for fill in (0.0, 1.9, 2.2, 3.6):
            v = dict(BASE, count=cnt)
            for i in range(5):
                v["c%d" % i] = f32(fill if i < cnt else 0.0)
            for lk in (lock(), lock(f3=0x80)):
                out.append(dict(v, **lk))
    return out


def random_vectors(n, seed):
    rnd = random.Random(seed)
    out = []
    for _ in range(n):
        v = dict(BASE)
        mode = rnd.random()
        if mode < 0.4:
            cells = [rnd.randint(3000, 4200) for _ in range(5)]
        elif mode < 0.7:
            cells = [rnd.choice([1990, 2000, 2010, 2490, 2500, 2510, 3500]) + rnd.randint(-3, 3)
                     for _ in range(5)]
        else:
            cells = [rnd.randint(0, 4400) for _ in range(5)]
        cnt = rnd.choice([5, 5, 5, 4, 3, 2, 1, 0])
        for i in range(5):
            v["c%d" % i] = mv(cells[i])
        v["count"] = cnt
        used = cells[:cnt]
        if rnd.random() < 0.7 and used:
            v["spread"] = mv(max(used) - min(used))
        else:
            v["spread"] = mv(rnd.choice([0, 150, 299, 300, 301, 500, rnd.randint(0, 1500)]))
        v["is18"] = int(rnd.random() < 0.3)
        v["bankL"] = mv(sum(used)) if rnd.random() < 0.7 else mv(rnd.randint(0, 22000))
        v["bankH"] = mv(sum(cells)) if rnd.random() < 0.5 else mv(rnd.randint(0, 22000))
        v["valid"] = int(rnd.random() < 0.95)
        v["fuse"] = int(rnd.random() < 0.05)
        v["crit"] = int(rnd.random() < 0.05)
        v["codeFault"] = int(rnd.random() < 0.1)
        v["codeSuspect"] = int(rnd.random() < 0.2)
        v["survived"] = int(rnd.random() < 0.15)
        v["faultFam"] = rnd.choice([0, 1, 2, 3, 3, 12, 255])
        v["suspectFam"] = rnd.choice([0, 4, 5, 6, 7, 8, 9, 10, 255])
        v["modelId"] = rnd.choice(MODELS + (2, 2, 2))
        for i in range(7):
            v["f%d" % i] = rnd.choice([0, 0, 0, 0, 0x01, 0x02, 0x10, 0x40, 0x80, 0x90, 0x12,
                                       rnd.randint(0, 255)])
        for k in ("r0", "r1", "r2", "r3", "r4", "r5", "r16"):
            v[k] = rnd.choice(RAW_VALUES + (rnd.randint(0, 255), rnd.randint(-5, 70000)))
        v["socV"] = f32(rnd.uniform(13.0, 21.5))
        out.append(v)
    return out


def fmt(x):
    if x != x:
        return "nan"
    if x in (INF, -INF):
        return "inf" if x > 0 else "-inf"
    return x.hex()          # exact hex-float, parsed by strtod in the driver


def to_csv(v):
    return ",".join(fmt(v[k]) if k in FLOATS else str(v[k]) for k in FIELDS)


def py_eval(v):
    b = MVBatteryData()
    b.valid = bool(v["valid"])
    b.fuse_blown = bool(v["fuse"])
    b.critical_over_charge = bool(v["crit"])
    b.cell_count_l = v["count"]
    b.cell_l = [v["c%d" % i] for i in range(5)]
    b.cell_spread_l = v["spread"]
    b.is_18v = bool(v["is18"])
    b.bank_l_v = v["bankL"]
    b.bank_h_v = v["bankH"]
    b.code_fault = bool(v["codeFault"])
    b.mask_survived_reset = bool(v["survived"])
    b.code_suspect = bool(v["codeSuspect"])
    b.fault_fam = v["faultFam"]
    b.suspect_fam = v["suspectFam"]
    b.model_id = v["modelId"]
    b.lock_flags = [v["f%d" % i] for i in range(7)]
    ver = V.compute_verdict(b)
    broken, known = V.mv_maker_broken(b.model_id, b.lock_flags)
    raw = [0] * 16 + [v["r%d" % k] for k in range(6)]
    lf = V.mv_lock_flags_from(raw, b.model_id)
    lb = V.mv_lock_byte(v["r16"])
    lf[6] = lb
    soc = struct.unpack("I", struct.pack("f", V.mv_soc_pct(v["socV"])))[0]
    return (ver, V.verdict_reason(b, ver), V.verdict_action(b, ver), V.reset_confidence(b, ver),
            V.reset_non_resettable_warning(b), V.mv_pack_locked(b.model_id, b.lock_flags),
            broken, known, soc) + tuple(lf) + (lb,)


def norm(name):
    return name[2:] if name.startswith("S_") else name


def cpp_eval(vecs, names):
    data = "\n".join(to_csv(v) for v in vecs) + "\n"
    r = subprocess.run([EXE], input=data, capture_output=True, text=True, check=True)
    res = []
    for ln in r.stdout.strip().splitlines():
        x = list(map(int, ln.split()))
        res.append((CPP_VERDICT[x[0]], norm(names[x[1]]), norm(names[x[2]]), CPP_RC[x[3]],
                    bool(x[4]), bool(x[5]), bool(x[6]), bool(x[7]), x[8]) + tuple(x[9:]))
    assert len(res) == len(vecs)
    return res


def main():
    subprocess.run(["sh", os.path.join(HERE, "build.sh")], check=True,
                   env=dict(os.environ, FW_DIR=FW_DIR))
    names = str_ids()
    seed = int(os.environ.get("SEED", "20261122"))
    nrand = int(os.environ.get("N_RANDOM", "20000"))
    bvec = boundary_vectors()
    rvec = random_vectors(nrand, seed)
    vecs = bvec + rvec
    cres = cpp_eval(vecs, names)
    bad = [(v, c, p) for v, c in zip(vecs, cres) for p in [py_eval(v)] if c != p]
    print("firmware: %s" % FW_DIR)
    print("vectors: %d (boundary %d, random %d, seed %d)" % (len(vecs), len(bvec), len(rvec), seed))
    print("outputs compared per vector: %s" % ", ".join(OUT_NAMES))
    print("disagreements: %d" % len(bad))
    for v, cn, p in bad[:20]:
        diff = {k: v[k] for k in FIELDS if v[k] != BASE[k] and not (v[k] != v[k] and BASE[k] != BASE[k])}
        which = [OUT_NAMES[i] for i in range(len(OUT_NAMES)) if cn[i] != p[i]]
        print("\n  differs on %s" % which)
        print("  fw=%s\n  desk=%s" % (tuple(map(str, cn)), tuple(map(str, p))))
        print("  vector (vs BASE healthy: valid, 5 cells 3.6V, spread 0, 36V, banks 18/18, id 2): %s" % diff)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
