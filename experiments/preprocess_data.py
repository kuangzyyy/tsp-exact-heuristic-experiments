"""Parse TSPLIB without replacing official distance conventions."""
import csv
import json
import math
from common import DATA, INSTANCES, digest, write_json


def geo_radians(value):
    degree = math.trunc(value)
    return 3.141592 * (degree + 5 * (value - degree) / 3) / 180


def parse(path):
    head, sections = {}, {}
    section = None
    for raw in path.read_text(encoding="latin1").splitlines():
        line = raw.strip()
        if line == "EOF":
            break
        if line.endswith("_SECTION"):
            section = line
            sections[section] = []
        elif section and line:
            sections[section].append(line.split())
        elif ":" in line:
            k, v = line.split(":", 1)
            head[k.strip()] = v.strip()
    n = int(head["DIMENSION"])
    coordinates = {int(row[0]): [float(v) for v in row[1:]]
                   for row in sections.get("NODE_COORD_SECTION", [])}
    ids = sorted(coordinates) if coordinates else list(range(1, n + 1))
    matrix = [[0] * n for _ in ids]
    weight_type = head["EDGE_WEIGHT_TYPE"]
    weight_format = head.get("EDGE_WEIGHT_FORMAT", "")
    if weight_type == "EXPLICIT":
        positions = {
            "FULL_MATRIX": lambda: ((i, j) for i in range(n) for j in range(n)),
            "UPPER_ROW": lambda: ((i, j) for i in range(n) for j in range(i + 1, n)),
            "LOWER_ROW": lambda: ((i, j) for i in range(n) for j in range(i)),
            "UPPER_DIAG_ROW": lambda: ((i, j) for i in range(n) for j in range(i, n)),
            "LOWER_DIAG_ROW": lambda: ((i, j) for i in range(n) for j in range(i + 1)),
            "UPPER_COL": lambda: ((i, j) for j in range(n) for i in range(j)),
            "LOWER_COL": lambda: ((i, j) for j in range(n) for i in range(j + 1, n)),
            "UPPER_DIAG_COL": lambda: ((i, j) for j in range(n) for i in range(j + 1)),
            "LOWER_DIAG_COL": lambda: ((i, j) for j in range(n) for i in range(j, n)),
        }
        values = (int(x) for row in sections["EDGE_WEIGHT_SECTION"] for x in row)
        for (i, j), w in zip(positions[weight_format](), values, strict=True):
            matrix[i][j] = w
            if weight_format != "FULL_MATRIX":
                matrix[j][i] = w
    elif weight_type in {"EUC_2D", "CEIL_2D", "ATT", "GEO"}:
        for i, node in enumerate(ids):
            x, y = coordinates[node]
            for j in range(i):
                u, v = coordinates[ids[j]]
                if weight_type == "GEO":
                    lat1, lon1, lat2, lon2 = map(geo_radians, (x, y, u, v))
                    q1 = math.cos(lon1 - lon2)
                    q2 = math.cos(lat1 - lat2)
                    q3 = math.cos(lat1 + lat2)
                    angle = math.acos(max(-1, min(1, 0.5 * ((1 + q1) * q2 - (1 - q1) * q3))))
                    d = int(6378.388 * angle + 1)
                elif weight_type == "ATT":
                    d = math.ceil(math.sqrt(((x - u)**2 + (y - v)**2) / 10))
                else:
                    dist = math.sqrt((x - u)**2 + (y - v)**2)
                    d = math.ceil(dist) if weight_type == "CEIL_2D" else int(dist + 0.5)
                matrix[i][j] = matrix[j][i] = d
    else:
        raise ValueError(f"Unsupported EDGE_WEIGHT_TYPE {weight_type}")
    if len(ids) != n or any(matrix[i][i] != 0 for i in range(n)):
        raise ValueError(f"Invalid dimension or diagonal in {path}")
    if any(matrix[i][j] < 0 or matrix[i][j] != matrix[j][i] for i in range(n) for j in range(n)):
        raise ValueError(f"Invalid symmetric distances in {path}")
    return head, ids, coordinates, matrix


def main():
    raw = DATA / "raw"
    sources = json.loads((raw / "sources.json").read_text("utf-8"))
    out = DATA / "processed"
    out.mkdir(parents=True, exist_ok=True)
    rows = []
    for name, (n, optimum, split) in INSTANCES.items():
        path = raw / f"{name}.tsp"
        head, ids, coordinates, matrix = parse(path)
        if len(ids) != n:
            raise ValueError(name)
        (out / f"{name}.txt").write_text(
            f"{n}\n" + "\n".join(" ".join(map(str, row)) for row in matrix) + "\n", encoding="ascii")
        write_json(out / f"{name}.json", {"original_ids": ids, "coordinates": coordinates})
        rows.append(dict(instance_id=name, source=sources[name]["url"], sha256=digest(path),
                         matrix_sha256=digest(out / f"{name}.txt"), city_count=n,
                         edge_weight_type=head["EDGE_WEIGHT_TYPE"],
                         edge_weight_format=head.get("EDGE_WEIGHT_FORMAT", ""),
                         optimal_length=optimum, split=split))
    with (DATA / "manifest.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    main()
