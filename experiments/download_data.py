"""Download verbatim TSPLIB files and verify published optima."""
import concurrent.futures
import gzip
from html import unescape
import json
import re
from urllib.request import Request, urlopen
from common import DATA, INSTANCES, write_json

SITE = "https://comopt.ifi.uni-heidelberg.de/software/TSPLIB95/tsp/"
MIRROR = "https://raw.githubusercontent.com/mastqe/tsplib/master/"
RAW = DATA / "raw"


def fetch(url):
    req = Request(url, headers={"User-Agent": "TSPLIB-course-project/1.0"})
    with urlopen(req, timeout=15) as response:
        return response.read()


def download(name, previous):
    destination = RAW / f"{name}.tsp"
    if name in previous and destination.is_file():
        return name, previous[name]
    errors = {}
    for url in (SITE + f"{name}.tsp.gz", MIRROR + f"{name}.tsp"):
        try:
            body = fetch(url)
            if body.startswith(b"\x1f\x8b"):
                body = gzip.decompress(body)
            match = re.search(rb"(?mi)^\s*NAME\s*:\s*(\S+)", body)
            if match is None or match[1].decode().casefold().removesuffix('.tsp') != name.casefold():
                raise ValueError("Unexpected TSPLIB NAME")
            destination.write_bytes(body)
            return name, {"url": url, "fallback_errors": errors}
        except (OSError, ValueError) as error:
            errors[url] = str(error)
    raise RuntimeError(f"{name}: {errors}")


def main():
    RAW.mkdir(parents=True, exist_ok=True)
    best = RAW / "TSP-BEST.html"
    if not best.exists():
        best.write_bytes(fetch(SITE + best.name))
    html = best.read_bytes().decode("latin1")
    lines = unescape(re.sub(r"<[^>]+>", "\n", html))
    for name, (_, optimum, _) in INSTANCES.items():
        pattern = rf"(?i)\b{re.escape(name)}\s*:\s*([0-9]+)"
        found = re.search(pattern, lines)
        if not found or int(found[1]) != optimum:
            raise ValueError(f"Official optimum differs or missing: {name}, {found}")
    provenance = RAW / "sources.json"
    results = json.loads(provenance.read_text("utf-8")) if provenance.exists() else {}
    failures = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        pending = [pool.submit(download, name, results) for name in INSTANCES]
        for future in concurrent.futures.as_completed(pending):
            try:
                name, source = future.result()
                results[name] = source
                write_json(provenance, dict(sorted(results.items())))
                print(name, source["url"], flush=True)
            except RuntimeError as error:
                failures.append(str(error))
    if failures:
        raise SystemExit("\n".join(failures))


if __name__ == "__main__":
    main()
