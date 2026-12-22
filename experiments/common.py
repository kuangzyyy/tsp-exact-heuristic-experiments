"""Paths, the fixed instance registry, and stable seed derivation."""
import hashlib
import json
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
OUTPUT = Path(os.environ.get("TSP_OUTPUT_DIR", ROOT)).resolve()
CONFIG = OUTPUT / "configs"
RESULTS = OUTPUT / "results"
BASE_SEED = 50
MIB = 1024**2
LIMIT = 1024 * MIB
SPLITS = {
    "exact_small": {"burma14": (14, 3323), "ulysses16": (16, 6859),
                    "gr17": (17, 2085), "gr21": (21, 2707), "ulysses22": (22, 7013)},
    "exact_stress": {"gr24": (24, 1272), "fri26": (26, 937), "bayg29": (29, 1610)},
    "tuning": {"pr76": (76, 108159), "rat99": (99, 1211), "ch130": (130, 6110)},
    "heuristic_test": {"eil51": (51, 426), "berlin52": (52, 7542), "st70": (70, 675),
                       "eil76": (76, 538), "kroA100": (100, 21282), "eil101": (101, 629),
                       "kroA150": (150, 26524), "kroA200": (200, 29368),
                       "a280": (280, 2579), "pcb442": (442, 50778)},
}
INSTANCES = {name: (size, optimum, split) for split, group in SPLITS.items()
             for name, (size, optimum) in group.items()}
EXACT = [*SPLITS["exact_small"], *SPLITS["exact_stress"]]
FORMAL = list(SPLITS["heuristic_test"])
TUNING = list(SPLITS["tuning"])


def seed(instance, repeat, regime="eval"):
    payload = f"{BASE_SEED}|{regime}|{instance}|{repeat}".encode("ascii")
    return int.from_bytes(hashlib.sha256(payload).digest()[:8], "little")


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temp.replace(path)


def load_config():
    local = CONFIG / "frozen.json"
    source = local if local.is_file() else ROOT / "configs/frozen.json"
    return json.loads(source.read_text(encoding="utf-8"))
