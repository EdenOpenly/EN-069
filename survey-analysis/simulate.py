#!/usr/bin/env python3
"""Simulated LimeSurvey export for testing analyse.py. Every value is invented; no real response is used.

Usage: python3 simulate.py out.csv [n] [seed]
Headings follow LimeSurvey's "question code" export: Q1[GA], Q7B[TAB], etc. Answer codes, not text.
"""
import csv, random, sys
sys.path.insert(0, __file__.rsplit("/", 1)[0])
from analyse import MULTI, SINGLE, Q7B_ITEMS, Q7B_ANS

def header():
    h = ["id", "submitdate", "lastpage", "startlanguage", "C1", "S1", "S2", "S3", "S4", "C2"]
    for q, opts in MULTI.items():
        h += [f"{q}[{c}]" for c, _ in opts]
        if q == "Q7": h += [f"Q7B[{c}]" for c, _ in Q7B_ITEMS]
    h += [q for q in SINGLE] + ["Q14", "Q15", "HP"]
    return h

def row(i, rnd):
    r = {k: "" for k in header()}
    r.update(id=str(i), startlanguage=rnd.choice(["ko", "ko", "ko", "en"]), lastpage="9",
             submitdate="2027-01-01 00:00:00")   # placeholder; LimeSurvey's anonymised mode writes 1980-01-01
    u = rnd.random()
    if u < 0.04: r["C1"] = "N"; r["submitdate"] = ""; return r
    r["C1"] = "Y"
    r.update(S1="Y", S2="Y", S3="Y", S4="N")
    if u < 0.09: r[rnd.choice(["S1", "S2", "S3"])] = "N"; r["submitdate"] = ""; return r
    if u < 0.10: r["S4"] = "Y"; r["submitdate"] = ""; return r
    if u < 0.13: r["C2"] = "N"; r["submitdate"] = ""; return r
    r["C2"] = "Y"
    if u < 0.15: return r                                 # submitted, answered nothing
    if u < 0.16: r["HP"] = "http://spam.example"          # honeypot
    ga = rnd.random() < 0.7
    if ga: r["Q1[GA]"] = "Y"
    else: r[f"Q1[{rnd.choice(['MENO', 'GYN', 'FERT', 'OTH', 'PNS'])}]"] = "Y"
    for q, opts in SINGLE.items():
        if rnd.random() < 0.08: continue                  # skipped
        r[q] = rnd.choice([c for c, _ in opts])
    tried = [c for c in ("TAB", "GEL", "OTH") if rnd.random() < 0.4]
    if not tried: r["Q7[NEITHER]"] = "Y"
    for c in tried:
        r[f"Q7[{c}]"] = "Y"
        if rnd.random() > 0.05: r[f"Q7B[{c}]"] = rnd.choice([a for a, _ in Q7B_ANS])
    for q, reasons in (("Q8", ["CLOT", "SMOKE", "CVD", "LIVER", "DRADV", "SIDEFX"]), ("Q9", ["CANTGET", "SKIN", "LOW", "PRACT"])):
        v = rnd.random()
        if v < 0.07: continue                             # skipped
        if v < 0.45: r[f"{q}[NONE]"] = "Y"
        elif v < 0.55: r[f"{q}[DK]"] = "Y"
        else:
            for c in rnd.sample(reasons, rnd.randint(1, 2)): r[f"{q}[{c}]"] = "Y"
    if rnd.random() < 0.2: r["Q14"] = "SIMULATED FREE TEXT DO NOT PUBLISH"
    if rnd.random() < 0.1: r["Q15"] = "SIMULATED FREE TEXT DO NOT PUBLISH"
    return r

def main(path, n=400, seed=20261124):
    rnd = random.Random(seed)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=header()); w.writeheader()
        for i in range(1, n + 1): w.writerow(row(i, rnd))

if __name__ == "__main__":
    a = sys.argv[1:]
    main(a[0], int(a[1]) if len(a) > 1 else 400, int(a[2]) if len(a) > 2 else 20261124)
