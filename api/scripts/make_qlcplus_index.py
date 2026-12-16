"""Rebuild app/domains/lighting/data/qlcplus_fixtures.json from a QLC+ source checkout.

The index holds only names: manufacturer -> model -> {mode name: channel count}, read from the
fixture definitions QLC+ ships (resources/fixtures/**/*.qxf, Apache-2.0). The QLC+ 5 export uses it
to write a fixture as the real QLC+ fixture only when maker, model and mode match exactly.

    git clone --depth 1 https://github.com/mcallegari/qlcplus.git /tmp/qlcplus
    python scripts/make_qlcplus_index.py /tmp/qlcplus/resources/fixtures
"""

import json
import pathlib
import sys
from xml.etree import ElementTree

NS = "{http://www.qlcplus.org/FixtureDefinition}"
OUT = (
    pathlib.Path(__file__).resolve().parent.parent
    / "app"
    / "domains"
    / "lighting"
    / "data"
    / "qlcplus_fixtures.json"
)


def main(root: pathlib.Path) -> None:
    index: dict[str, dict[str, dict[str, int]]] = {}
    for path in sorted(root.rglob("*.qxf")):
        node = ElementTree.parse(path).getroot()
        maker = (node.findtext(f"{NS}Manufacturer") or "").strip()
        model = (node.findtext(f"{NS}Model") or "").strip()
        modes = {
            m.get("Name"): len(m.findall(f"{NS}Channel"))
            for m in node.findall(f"{NS}Mode")
            if m.get("Name")
        }
        if maker and model and modes:
            index.setdefault(maker, {})[model] = modes
    OUT.write_text(
        json.dumps(index, separators=(",", ":"), sort_keys=True, ensure_ascii=False),
        encoding="utf-8",
    )
    print(f"{sum(len(v) for v in index.values())} fixtures from {len(index)} makers -> {OUT}")


if __name__ == "__main__":
    main(pathlib.Path(sys.argv[1]))
