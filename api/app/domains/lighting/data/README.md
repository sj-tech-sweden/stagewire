# Lighting data

- `qlcplus_fixtures.json`: fixture names and mode channel counts, for the QLC+ 5 export
  (`scripts/make_qlcplus_index.py`).
- `qlcplus_visuals.json.gz`: the 3D layouts (channels, strobe and wheel ranges, pixel cells, lens,
  pan/tilt travel, shape) of every fixture, for "Fill from the QLC+ library"
  (`scripts/make_qlcplus_visuals.py`, `app/domains/lighting/qlcplus.py`).

Both are derived from the fixture definitions shipped with QLC+ (Q Light Controller Plus,
https://github.com/mcallegari/qlcplus, `resources/fixtures`), licensed under the Apache License 2.0.
Copyright the QLC+ authors and fixture definition contributors.
