"""
Cree un membrecoco_missing.json contenant uniquement les chercheurs non trouves
lors du run initial, pour re-traitement avec le script corrige.
"""
import json
from pathlib import Path

MISSING_NAMES = {
    "AMAL.YALID", "ABDELTIF.MORSAD", "ABDERRAHIM.AITHSSI", "LALLAMALIKA.AADJOUR",
    "MOHAMED.ELHILALI", "TAOUFIQNAIMA.BACHIRI", "OMAR.AITSIDIAHMED", "MOHAMMED.BENNISS",
    "AHMED.ELMOUKHTARI", "HOUDA.ELHAJOUJI", "RHIMOU.ELHAMOUMI", "SANAA.AITHAMOU",
    "SOUAD.ELAMRANI", "ELMEHDI.LOTFI", "MOSTAFA.ELHAFFARI", "MOUNIR.ELOUARRACHI",
    "Laila.ELAARABI", "ALJHANANN.SALIH", "AMAL.ELHAMSASELYOUBI", "FATIMAZAHRA.KEHAILOU",
    "HASSANIAHMED.ADLOUNI", "IMANE.ELOUAHABI", "SALIM.AROUSS",
}

DATA_DIR = Path(__file__).resolve().parent.parent / "data"

data = json.loads((DATA_DIR / "input" / "membrecoco.json").read_text(encoding="utf-8"))
subset = [m for m in data["membres"] if m["enseignant_chercheur"] in MISSING_NAMES]
print(f"{len(subset)} / {len(MISSING_NAMES)} chercheurs retrouves dans membrecoco.json")

(DATA_DIR / "input" / "membrecoco_missing.json").write_text(
    json.dumps({"membres": subset, "nombre_enregistrements": len(subset)}, ensure_ascii=False, indent=2),
    encoding="utf-8",
)
