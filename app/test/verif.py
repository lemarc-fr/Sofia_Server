#!/usr/bin/env python3
"""
Détecte les trous dans les données de génération Sofia/Lemarc.
Usage: python check_gaps.py
"""

import requests
from datetime import datetime, timedelta
from utils import parse_iso_z

# ── Configuration ──────────────────────────────────────────────────────────────
URL = "http://localhost:8000/generation"  # URL de l'endpoint à tester
PARAMS = {
    "from_date": "2026-01-04T00:00:00.000Z",
    "to_date":   "2026-05-20T00:00:00.000Z",
    "bmu_ids":   ["T_SOFOW-11", "T_SOFOW-12", "T_SOFOW-21", "T_SOFOW-22", "T_HEYM11"],
}
EXPECTED_INTERVAL = timedelta(minutes=30)   # intervalle attendu entre chaque point

# ── Fetch ──────────────────────────────────────────────────────────────────────
print(f"Récupération des données depuis {URL} …")
resp = requests.get(URL, params=PARAMS)
resp.raise_for_status()
data = resp.json()
print(f"{len(data)} enregistrements reçus.\n")

# ── Parse & sort ───────────────────────────────────────────────────────────────
records = sorted(data, key=lambda r: r["time_from"])

# ── Détection des trous ────────────────────────────────────────────────────────
gaps = []

for i in range(len(records) - 1):
    cur_end   = parse_iso_z(records[i]["time_to"])
    next_start = parse_iso_z(records[i + 1]["time_from"])
    delta = next_start - cur_end

    if delta > timedelta(seconds=1):          # tolérance 1 s pour arrondi
        gaps.append({
            "gap_start": cur_end,
            "gap_end":   next_start,
            "duration":  delta,
            "before":    records[i],
            "after":     records[i + 1],
        })

# ── Détection des plages de production négative ───────────────────────────────
negative_periods = []
in_negative = False
neg_start = None
neg_end = None

for r in records:
    if r["total_mw"] < 0:
        if not in_negative:
            in_negative = True
            neg_start = parse_iso_z(r["time_from"])
        neg_end = parse_iso_z(r["time_to"])
    else:
        if in_negative:
            negative_periods.append({
                "start":    neg_start,
                "end":      neg_end,
                "duration": neg_end - neg_start,
            })
            in_negative = False

# Clôturer une période négative qui irait jusqu'au dernier point
if in_negative:
    negative_periods.append({
        "start":    neg_start,
        "end":      neg_end,
        "duration": neg_end - neg_start,
    })

# ── Résumé ─────────────────────────────────────────────────────────────────────
total_start = parse_iso_z(records[0]["time_from"])
total_end   = parse_iso_z(records[-1]["time_to"])
total_span  = total_end - total_start
expected_count = int(total_span / EXPECTED_INTERVAL)

print(f"Plage couverte   : {total_start}  →  {total_end}")
print(f"Durée totale     : {total_span}")
print(f"Points reçus     : {len(records)}")
print(f"Points attendus  : {expected_count}  (intervalles de {EXPECTED_INTERVAL})")
print(f"Trous détectés   : {len(gaps)}\n")

if gaps:
    print("=" * 70)
    print(f"{'N°':>4}  {'Début du trou':>30}  {'Fin du trou':>30}  {'Durée':>12}")
    print("=" * 70)
    for idx, g in enumerate(gaps, 1):
        nb_missing = int(g["duration"] / EXPECTED_INTERVAL)
        print(
            f"{idx:>4}  {str(g['gap_start']):>30}  {str(g['gap_end']):>30}  "
            f"{str(g['duration']):>12}  (~{nb_missing} intervalle(s) manquant(s))"
        )
    total_missing_time = sum((g["duration"] for g in gaps), timedelta())
    print("=" * 70)
    print(f"Durée totale manquante : {total_missing_time}")
else:
    print("✅ Aucun trou détecté — la série est continue.")

# ── Affichage des plages négatives ─────────────────────────────────────────────
print()
print(f"Plages de production négative : {len(negative_periods)}\n")

if negative_periods:
    print("=" * 75)
    print(f"{'N°':>4}  {'Début':>30}  {'Fin':>30}  {'Durée':>12}")
    print("=" * 75)
    for idx, p in enumerate(negative_periods, 1):
        print(f"{idx:>4}  {str(p['start']):>30}  {str(p['end']):>30}  {str(p['duration']):>12}")
    total_neg_time = sum((p["duration"] for p in negative_periods), timedelta())
    print("=" * 75)
    print(f"Durée totale en négatif : {total_neg_time}")
else:
    print("✅ Aucune production négative détectée.")