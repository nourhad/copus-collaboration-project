"""Fusionne dataset_scopus_full.json + dataset_scopus_missing.json en un dataset final couvrant les 215 chercheurs."""
import csv
import json
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent.parent / "data" / "output"

full = json.loads((DATA_DIR / "dataset_scopus_full.json").read_text(encoding="utf-8"))
missing = json.loads((DATA_DIR / "dataset_scopus_missing.json").read_text(encoding="utf-8"))

merged = full + missing

names_covered = {r["enseignant_chercheur"] for r in merged}
print(f"Lignes totales: {len(merged)} | chercheurs distincts couverts: {len(names_covered)}")

out_json = DATA_DIR / "dataset_scopus_final.json"
out_csv = DATA_DIR / "dataset_scopus_final.csv"

out_json.write_text(json.dumps(merged, ensure_ascii=False, indent=2), encoding="utf-8")

fieldnames = sorted({k for row in merged for k in row.keys()})
with out_csv.open("w", newline="", encoding="utf-8") as f:
    writer = csv.DictWriter(f, fieldnames=fieldnames)
    writer.writeheader()
    for row in merged:
        writer.writerow(row)

print(f"Ecrit: {out_json} / {out_csv}")
