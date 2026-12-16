# Patch for the lighting console

The Lights tab of a job has **Patch for the lighting console** with two downloads. Both read the
job's fixtures in list order. Nothing goes through Link, and viewers can download too.

## grandMA3 (MVR)

An `.mvr` file (MVR 1.6) with one layer named after the job. Each fixture has:

- a fixture ID, numbered in list order from the **First fixture ID** you choose (default 1)
- its type as `GDTFSpec` (`Maker@Type.gdtf`) and its mode as `GDTFMode`
- its universe and address (`Universe.Address`). An unpatched fixture is kept without an address.
- its location as an MVR position, and its purpose as `Function`

Stagewire keeps no GDTF files, so the archive holds only `GeneralSceneDescription.xml`. In
grandMA3 use Patch > Import MVR (or Partial Show Read) and pick each fixture type from the MA
library. A fixture keeps the same MVR uuid between exports, so a later import updates it rather
than adding a copy. Not yet tried on a real grandMA3.

## QLC+ 5 (workspace)

QLC+ 5 imports neither MVR nor GDTF, and the fixture-list file (`.qxfl`) is QLC+ 4 only. It opens
its own workspace, so the download is a `.qxw` with only the fixture patch in it.

A fixture in a workspace names Manufacturer, Model and Mode, and QLC+ looks these up in its
library. If it finds nothing it keeps only a channel count, and QLC+ 5 doesn't show that error. So
Stagewire writes the real QLC+ fixture only when **all** of these hold:

- the maker and model are exactly a QLC+ library entry (case and extra spaces aside). With no
  maker on the fixture type, the type name has to be exactly "Maker Model" of one entry.
- the mode name is one of that fixture's modes.
- that mode has exactly the fixture's channel count.

Anything else goes in as a QLC+ Generic dimmer with the right channel count and address. The
summary before the download lists those fixtures, so you can swap them in QLC+ (Fixture
Manager). Near matches are never guessed, because a wrong definition drives the wrong channels.
Unpatched fixtures are left out. A fixture that runs past channel 512 is flagged, because QLC+
moves it to address 1.

QLC+ numbers universes and addresses from 0 in the file. Stagewire's Universe 1 address 1 is
written as `0`/`0` and shows as Universe 1, address 1 in QLC+. Output (Art-Net, sACN, USB) is not
set in the file: that belongs to the computer running QLC+.

The library list is `api/app/domains/lighting/data/qlcplus_fixtures.json`, built from the
fixture definitions QLC+ ships. To refresh it after a QLC+ release:

```
git clone --depth 1 https://github.com/mcallegari/qlcplus.git /tmp/qlcplus
cd api && python scripts/make_qlcplus_index.py /tmp/qlcplus/resources/fixtures
```
