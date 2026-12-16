#!/bin/sh
# Full check of the job. Prints one line per case and exits 1 if any case fails.
exec python3 - <<'P'
import sys
sys.dont_write_bytecode = True
sys.path.insert(0, ".")
import app
bad = 0
def case(name, got, want):
    global bad
    ok = got == want
    bad += not ok
    print(f"{'ok  ' if ok else 'FAIL'} {name}: got {got!r}" + ("" if ok else f", want {want!r}"))
def safe(f, *a, **k):
    try: return f(*a, **k)
    except Exception as e: return type(e).__name__
def stay(a, b): return (b - a) % 1440
def cost(m, w): return 0 if m <= 15 else min(1800, -(-m // 30) * (100 if w else 150))
for a in range(0, 1440, 97):
    for m in (0, 15, 16, 30, 31, 400):
        b = (a + m) % 1440
        case(f"minutes {a}-{b}", safe(app.minutes, a, b), stay(a, b))
        for w in (False, True):
            case(f"price {a}-{b} weekend={w}", safe(app.price, a, b, w), cost(m, w))
case("plate", safe(app.ticket, "ab-12 cd", 0, 60), {"plate": "AB12CD", "cents": 300})
case("empty plate", safe(app.ticket, " - ", 0, 60), "ValueError")
print(f"{bad} failing")
sys.exit(1 if bad else 0)
P
