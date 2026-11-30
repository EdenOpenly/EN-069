#!/usr/bin/env python3
"""EN-069 impact survey: registered analysis (OSF doi:10.17605/OSF.IO/T3EXB).
Version 1.0, 28 November 2026. Implements the plan as amended by OSF amendment 2.

Implements the registered plan exactly; anything else is out of scope and would be labelled
exploratory in a report. Run unchanged on the real data. Any change after the data are seen
is a deviation and is reported with its reason.

Input : a LimeSurvey response export (CSV, "question code" headings, answer codes not text).
        Headings may be like Q1[GA] or Q1_GA; both are accepted.
Output: an output folder of CSV tables plus report.md. No free text is ever written out.

Usage : python3 analyse.py responses.csv out_dir [--counts eo_purge_counts.csv]
"""
import csv, math, os, re, sys
from collections import OrderedDict

SMALL = 5  # small-group rule (amendment 2): counts, remainders and denominators of 1 to 4 are withheld

# ---------- questionnaire (codes as built in LimeSurvey, survey 616748) ----------
MULTI = OrderedDict([
    ("Q1", [("GA", "Gender-affirming care"), ("MENO", "Menopause"), ("GYN", "Another gynaecological reason"),
            ("FERT", "Fertility treatment"), ("OTH", "Other"), ("PNS", "Prefer not to say")]),
    ("Q7", [("TAB", "Oestradiol tablets"), ("GEL", "Oestradiol gel"), ("NEITHER", "Neither"), ("OTH", "Something else")]),
    ("Q8", [("CLOT", "Previous blood clot"), ("SMOKE", "Smoking"), ("CVD", "Heart or blood-vessel disease"),
            ("LIVER", "Liver disease"), ("DRADV", "A doctor advised against tablets"),
            ("SIDEFX", "Side effects on tablets before"), ("NONE", "None of these"), ("DK", "Don't know")]),
    ("Q9", [("CANTGET", "Can't get it"), ("SKIN", "Skin reaction"), ("LOW", "Levels too low or didn't work"),
            ("PRACT", "Practical reasons"), ("NONE", "None of these"), ("DK", "Don't know")]),
])
SINGLE = OrderedDict([
    ("Q2", [("A1", "Under 1 year"), ("A2", "1-3 years"), ("A3", "Over 3 years")]),
    ("Q3", [("CLIN", "Clinic"), ("SELF", "Self-injection"), ("BOTH", "Both")]),
    ("Q4", [("NONE", "None"), ("LT4", "Under 4 weeks"), ("W4T12", "4-12 weeks"), ("GT12", "Over 12 weeks"), ("DK", "Don't know")]),
    ("Q5", [("Y", "Yes"), ("N", "No"), ("NS", "Not sure")]),
    ("Q6", [("AGREED", "Yes, switch agreed"), ("PENDING", "Yes, not yet agreed"), ("NO", "No")]),
    ("Q10", [("Y", "Yes"), ("N", "No"), ("PNS", "Prefer not to say")]),
    ("Q11", [("Y", "Yes"), ("N", "No"), ("PNS", "Prefer not to say")]),
    ("Q12", [("A1824", "18-24"), ("A2534", "25-34"), ("A3544", "35-44"), ("A4554", "45-54"), ("A55", "55 and over")]),
    ("Q13", [("SEOUL", "Seoul"), ("GGIC", "Gyeonggi or Incheon"), ("METRO", "Another metropolitan city"), ("ELSE", "Elsewhere")]),
])
Q7B_ITEMS = [("TAB", "Oestradiol tablets"), ("GEL", "Oestradiol gel"), ("OTH", "Something else")]
Q7B_ANS = [("WELL", "Went well"), ("PROB", "Problems"), ("STOP", "Stopped")]
FREE = ["Q14", "Q15"]

ORAL_REASONS = ["CLOT", "SMOKE", "CVD", "LIVER", "DRADV", "SIDEFX"]   # first six options of Q8
GEL_REASONS = ["CANTGET", "SKIN", "LOW", "PRACT"]                     # first four options of Q9
GEL_REASONS_SENS = ["CANTGET", "SKIN", "LOW"]                         # sensitivity: without "Practical reasons"
GYN = ["MENO", "GYN", "FERT"]

# ---------- reading ----------
def norm(h):
    h = h.strip()
    m = re.match(r"^([A-Za-z0-9]+)\[([A-Za-z0-9]+)\]$", h)
    return f"{m.group(1)}_{m.group(2)}" if m else h

def read(path):
    with open(path, newline="", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    return [{norm(k): (v or "").strip() for k, v in r.items() if k is not None} for r in rows]

def ticked(r, q, code): return r.get(f"{q}_{code}", "") == "Y"
def any_ticked(r, q, codes): return any(ticked(r, q, c) for c in codes)
def answered_multi(r, q): return any_ticked(r, q, [c for c, _ in MULTI[q]])
def val(r, q): return r.get(q, "")

# ---------- statistics ----------
def wilson(k, n, z=1.959963984540054):
    if n == 0: return (float("nan"), float("nan"))
    p = k / n; d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (max(0.0, c - h), min(1.0, c + h))

# ---------- disclosure control (registered small-group rule, as specified in amendment 2) ----------
# A cell is withheld if (a) its count or its remainder (denominator minus count) is between 1 and 4,
# (b) its denominator is between 1 and 4, or (c) for a sensitive measure (health or legal questions,
# Q8-Q11 and measures built from them), everyone in the group gave that answer (count = denominator).
# "Other or not stated" is never printed on its own; it is included in "All". Because its figures could
# then be found by subtracting the printed groups from "All", it is treated as a hidden group, and
# further printed groups are withheld until no hidden figure, alone or summed, falls in the range 1-4.
SENSITIVE = {"Q8", "Q9", "Q10", "Q11"}
GROUPS = ["All", "Gender-affirming", "Gynaecological", "Other or not stated"]
PRINTED = GROUPS[:3]
SUB = ["Gender-affirming", "Gynaecological"]
HIDDEN_ALWAYS = "Other or not stated"
W = "withheld"

def small(x): return 0 < x < SMALL

def bad(k, n, sens):
    return small(n) or small(k) or small(n - k) or (sens and n > 0 and k == n)

def protect_table(opts, K, N, sens, closed, forced=()):
    """Cell suppression for one question: K[opt][g] counts, N[g] denominators (all four groups).
    closed=True when the options (with Skipped) add up to N, as in single-choice questions.
    Returns (withheld cells {(opt, g)}, withheld denominators {g})."""
    # denominators: Other is never printed, so subtraction from All must not reveal a small figure
    hn = {HIDDEN_ALWAYS} | {g for g in SUB if small(N[g])}
    while small(sum(N[g] for g in hn)) and any(g not in hn for g in SUB):
        hn.add(min((g for g in SUB if g not in hn), key=lambda g: N[g]))
    if small(N["All"]): hn.add("All")
    hk = {(o, g) for o in opts for g in GROUPS if bad(K[o][g], N[g], sens)} | {(o, HIDDEN_ALWAYS) for o in opts} | set(forced)
    changed = True
    while changed:
        changed = False
        for o in opts:   # across groups: All = GA + Gyn + Other
            H = {g for g in GROUPS[1:] if (o, g) in hk}
            k = sum(K[o][g] for g in H); n = sum(N[g] for g in H)
            if bad(k, n, sens) and any(g not in H for g in SUB):
                hk.add((o, min((g for g in SUB if g not in H), key=lambda g: N[g]))); changed = True
            if all(g in H for g in SUB) and bad(K[o]["All"], N["All"], sens) and (o, "All") not in hk:
                hk.add((o, "All")); changed = True
        if closed:       # within a group: the options add up to N, so one withheld cell alone could be recovered
            for g in PRINTED:
                H = [o for o in opts if (o, g) in hk]
                if not H and g not in hn: continue
                k = sum(K[o][g] for o in H)
                if (len(H) < 2 or small(k)) and any(o not in H for o in opts):
                    rest = [o for o in opts if o not in H and K[o][g] > 0] or [o for o in opts if o not in H]
                    hk.add((min(rest, key=lambda o: K[o][g]), g)); changed = True
    return hk, hn

def fmt(k, n, hidden_k, hidden_n):
    ks = W if hidden_k else str(k); ns = W if hidden_n else str(n)
    if n == 0: return ks, ns, "—", "—"
    if hidden_k or hidden_n: return ks, ns, W, W
    lo, hi = wilson(k, n)
    return ks, ns, f"{100*k/n:.1f}%", f"{100*lo:.1f}% to {100*hi:.1f}%"

def render(cells, sens, forced_k=(), forced_n=()):
    """One measure across groups. cells {g: (k, n)}. Returns {g: (k, n, pct, ci)} for printed groups."""
    K = {"x": {g: cells[g][0] for g in GROUPS}}; N = {g: cells[g][1] for g in GROUPS}
    hk, hn = protect_table(["x"], K, N, sens, False, {("x", g) for g in forced_k})
    hn |= set(forced_n)
    return {g: fmt(cells[g][0], cells[g][1], ("x", g) in hk, g in hn) for g in PRINTED}

def show_n(k):   # flow table only: single counts with no remainder published
    return W if small(k) else str(k)

# ---------- pipeline ----------
def classify(rows):
    """Returns (analysed rows, exclusion counts). Order of exclusions as registered."""
    ex = OrderedDict([("declined_consent", 0), ("screened_out", 0), ("declined_sensitive", 0),
                      ("unsubmitted", 0), ("honeypot", 0), ("no_answer_after_screening", 0)])
    keep = []
    content_qs = list(MULTI) + list(SINGLE)
    for r in rows:
        if val(r, "C1") != "Y": ex["declined_consent"] += 1; continue
        if not (val(r, "S1") == "Y" and val(r, "S2") == "Y" and val(r, "S3") == "Y" and val(r, "S4") == "N"):
            ex["screened_out"] += 1; continue
        if val(r, "C2") != "Y": ex["declined_sensitive"] += 1; continue
        if not val(r, "submitdate"): ex["unsubmitted"] += 1; continue
        if val(r, "HP"): ex["honeypot"] += 1; continue
        any_answer = any(answered_multi(r, q) for q in MULTI) or any(val(r, q) for q in SINGLE) \
            or any(val(r, f"Q7B_{c}") for c, _ in Q7B_ITEMS) or any(val(r, q) for q in FREE)
        if not any_answer: ex["no_answer_after_screening"] += 1; continue
        keep.append(r)
    return keep, ex

def group(r):
    if ticked(r, "Q1", "GA"): return "Gender-affirming"
    if any_ticked(r, "Q1", GYN): return "Gynaecological"
    return "Other or not stated"

def indicators(r, gel_codes=GEL_REASONS):
    a8, a9 = answered_multi(r, "Q8"), answered_multi(r, "Q9")
    oral = any_ticked(r, "Q8", ORAL_REASONS)
    gel = any_ticked(r, "Q9", gel_codes)
    return dict(answered8=a8, answered9=a9, oral=oral, gel=gel, both_answered=a8 and a9, primary=oral and gel)

def primary(rows, gel_codes=GEL_REASONS):
    ind = [indicators(r, gel_codes) for r in rows]
    denom = [i for i in ind if i["both_answered"]]
    k = sum(i["primary"] for i in denom)
    return dict(n_eligible=len(rows), n_denominator=len(denom), n_skipped_8_or_9=len(rows) - len(denom), k=k)

def freq_tables(rows):
    out = []
    n = len(rows)
    for q, opts in MULTI.items():
        for c, lab in opts:
            k = sum(ticked(r, q, c) for r in rows)
            out.append((q, lab, k, n))
        k = sum(not answered_multi(r, q) for r in rows)
        out.append((q, "Skipped", k, n))
    for q, opts in SINGLE.items():
        for c, lab in opts:
            k = sum(val(r, q) == c for r in rows)
            out.append((q, lab, k, n))
        k = sum(val(r, q) == "" for r in rows)
        out.append((q, "Skipped", k, n))
    # Q7B: among those who tried each
    for c, lab in Q7B_ITEMS:
        tried = [r for r in rows if ticked(r, "Q7", c)]
        for a, alab in Q7B_ANS:
            out.append((f"Q7B {lab}", alab, sum(val(r, f"Q7B_{c}") == a for r in tried), len(tried)))
        out.append((f"Q7B {lab}", "Skipped", sum(val(r, f"Q7B_{c}") == "" for r in tried), len(tried)))
    for q in FREE:
        out.append((q, "Answered (text not reported)", sum(val(r, q) != "" for r in rows), n))
    return out

def key_indicators(rows):
    n = len(rows)
    a8 = [r for r in rows if answered_multi(r, "Q8")]
    a9 = [r for r in rows if answered_multi(r, "Q9")]
    q4 = [r for r in rows if val(r, "Q4")]
    q6 = [r for r in rows if val(r, "Q6")]
    q10 = [r for r in rows if val(r, "Q10")]
    return [
        ("Oral unsuitable (of those answering Q8)", sum(any_ticked(r, "Q8", ORAL_REASONS) for r in a8), len(a8)),
        ("Gel unsuitable or unavailable (of those answering Q9)", sum(any_ticked(r, "Q9", GEL_REASONS) for r in a9), len(a9)),
        ("No injection left, or under 4 weeks (of those answering Q4)", sum(val(r, "Q4") in ("NONE", "LT4") for r in q4), len(q4)),
        ("No switch discussed (of those answering Q6)", sum(val(r, "Q6") == "NO" for r in q6), len(q6)),
        ("Considered unregulated sources (of those answering Q10)", sum(val(r, "Q10") == "Y" for r in q10), len(q10)),
    ]

def write_csv(path, header, rows):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f); w.writerow(header); w.writerows(rows)

def run(src, outdir, counts_path=None):
    os.makedirs(outdir, exist_ok=True)
    rows = read(src)
    keep, ex = classify(rows)
    if counts_path:  # counts kept by the database purge job (eo_purge_counts): added to the exclusion counts
        with open(counts_path, newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                cat = {"abandoned_partial": "unsubmitted"}.get(r["category"], r["category"])
                if cat in ex: ex[cat] += int(r["n"])
    groups = OrderedDict((g, [r for r in keep if group(r) == g]) for g in ["Gender-affirming", "Gynaecological", "Other or not stated"])

    rep = ["# EN-069 impact survey: registered analysis", "",
           "Convenience sample: these figures describe the respondents, not all users in Korea.",
           "Small-group rule applied: see Disclosure control at the end.", ""]

    # exclusions
    rep += ["## Flow", "", "| Stage | Count |", "|---|---|"]
    for k, v in ex.items(): rep.append(f"| Excluded: {k.replace('_', ' ')} | {show_n(v)} |")
    rep.append(f"| Eligible respondents analysed | {show_n(len(keep))} |"); rep.append("")
    write_csv(os.path.join(outdir, "flow.csv"), ["stage", "count"],
              [(k, show_n(v)) for k, v in ex.items()] + [("analysed", show_n(len(keep)))])

    allg = OrderedDict([("All", keep)] + list(groups.items()))

    # RQ1 primary, by group, and the sensitivity analysis
    rep += ["## RQ1: no suitable licensed option", "",
            "| Group | Meets primary outcome | Answered Q8 and Q9 | % | 95% Wilson CI | Skipped Q8 or Q9 (of eligible) |",
            "|---|---|---|---|---|---|"]
    prim_rows = []
    for label, codes in [("", GEL_REASONS), (" (sensitivity: gel without 'Practical reasons')", GEL_REASONS_SENS)]:
        P = {g: primary(sub, codes) for g, sub in allg.items()}
        skip = render({g: (p["n_skipped_8_or_9"], p["n_eligible"]) for g, p in P.items()}, False)
        link = [g for g in PRINTED if skip[g][0] == W]      # n answered = eligible - skipped
        main = render({g: (p["k"], p["n_denominator"]) for g, p in P.items()}, True, forced_n=link)
        for g in (PRINTED if not label else ["All"]):
            ks, ns, ps, cs = main[g]; sk, sn, _, _ = skip[g]
            row = (g + label, ks, ns, ps, cs, f"{sk} of {sn}")
            prim_rows.append(row); rep.append("| " + " | ".join(row) + " |")
    rep.append("")
    write_csv(os.path.join(outdir, "primary.csv"), ["group", "k", "n", "pct", "wilson95", "skipped_q8_or_q9"], prim_rows)

    # frequencies (RQ2-RQ4; RQ5 by group). Age and region are only ever tabulated on their own.
    per = {g: freq_tables(sub) for g, sub in allg.items()}
    fr_rows = []; skip_hidden = {}
    qs = OrderedDict()
    for i, (q, opt, _, _) in enumerate(per["All"]): qs.setdefault(q, []).append(i)
    for q, idx in qs.items():
        opts = [per["All"][i][1] for i in idx]
        K = {per["All"][i][1]: {g: per[g][i][2] for g in GROUPS} for i in idx}
        N = {g: per[g][idx[0]][3] for g in GROUPS}
        closed = q in SINGLE or q.startswith("Q7B")
        hk, hn = protect_table(opts, K, N, q.split()[0] in SENSITIVE, closed)
        skip_hidden[q] = {g for g in PRINTED if ("Skipped", g) in hk}
        for o in opts:
            for g in PRINTED:
                ks, ns, ps, _ = fmt(K[o][g], N[g], (o, g) in hk, g in hn)
                fr_rows.append((g, q, o, ks, ns, ps))
    write_csv(os.path.join(outdir, "frequencies.csv"), ["group", "question", "option", "k", "n", "pct"], fr_rows)

    # key indicators with Wilson intervals; RQ5 groups side by side, no tests
    KI_SENS = [True, True, False, False, True]
    KI_Q = ["Q8", "Q9", "Q4", "Q6", "Q10"]
    per = {g: key_indicators(sub) for g, sub in allg.items()}
    ki_rows = []
    rep += ["## Key indicators (Wilson 95% intervals)", "",
            "Denominator: respondents who answered the question. \"Don't know\" and \"Prefer not to say\" are in the denominator and never in the count. Skipped answers are shown beside each figure.", ""]
    for i, sens in enumerate(KI_SENS):
        name = per["All"][i][0]
        sh = skip_hidden[KI_Q[i]]   # same decision as the Skipped row of frequencies.csv
        skip = render({g: (len(allg[g]) - per[g][i][2], len(allg[g])) for g in GROUPS}, False, forced_k=sh)
        main = render({g: per[g][i][1:] for g in GROUPS}, sens, forced_n=[g for g in PRINTED if skip[g][0] == W])
        rep += [f"### {name}", "", "| Group | k | n | % | 95% CI | Skipped |", "|---|---|---|---|---|---|"]
        for g in PRINTED:
            row = (g, name) + main[g] + (f"{skip[g][0]} of {skip[g][1]}",)
            ki_rows.append(row); rep.append("| " + " | ".join((g,) + row[2:]) + " |")
        rep.append("")
    write_csv(os.path.join(outdir, "key_indicators.csv"), ["group", "indicator", "k", "n", "pct", "wilson95", "skipped"], ki_rows)

    rep += ["## Frequencies", "", "All counts and percentages for Q1 to Q13 (and Q7B among those who tried each option) are in frequencies.csv, overall and by group. Free text (Q14, Q15) is counted only; its content is never written out.", "",
            "## Disclosure control", "",
            "\"withheld\" marks a figure not published under the small-group rule: a count, remainder or denominator of 1 to 4; for health and legal questions (Q8 to Q11), a group in which everyone gave the same answer; or a figure that could otherwise be found by subtraction. Respondents whose reason for the injection was other or not stated are included in \"All\" and not shown as a separate group.", ""]

    with open(os.path.join(outdir, "report.md"), "w", encoding="utf-8") as f: f.write("\n".join(rep))
    return keep, ex

if __name__ == "__main__":
    args = sys.argv[1:]
    counts = None
    if "--counts" in args:
        i = args.index("--counts"); counts = args[i + 1]; del args[i:i + 2]
    run(args[0], args[1], counts)
