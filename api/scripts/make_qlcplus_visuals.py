"""Rebuild app/domains/lighting/data/qlcplus_visuals.json.gz from a QLC+ source checkout.

Every fixture definition QLC+ ships (resources/fixtures/**/*.qxf, Apache-2.0) is read with
``app.domains.lighting.qlcplus.parse_qxf`` into the 3D layouts Stagewire uses, keyed
"Manufacturer<TAB>Model". The API reads only this file, so a self-hosted Stagewire needs neither
a QLC+ checkout nor network access to fill a fixture mode's layout. Rebuild it when QLC+ adds
fixtures, and keep the NOTICE line in the data folder's README.

    git clone --depth 1 https://github.com/mcallegari/qlcplus.git /tmp/qlcplus
    python scripts/make_qlcplus_visuals.py /tmp/qlcplus/resources/fixtures
"""

import gzip
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from app.domains.lighting.qlcplus import DATA, parse_qxf  # noqa: E402


def main(root: pathlib.Path) -> None:
    out: dict[str, dict] = {}
    for path in sorted(root.rglob("*.qxf")):
        parsed = parse_qxf(path.read_bytes())
        if parsed:
            out[f"{parsed['manufacturer']}\t{parsed['model']}"] = parsed
    text = json.dumps(out, separators=(",", ":"), sort_keys=True)
    # mtime 0: the same input gives the same bytes, so a rebuild without changes leaves no diff
    with open(DATA, "wb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", mtime=0) as handle:
        handle.write(text.encode("utf-8"))
    print(f"{len(out)} fixtures -> {DATA}")


if __name__ == "__main__":
    main(pathlib.Path(sys.argv[1]))
