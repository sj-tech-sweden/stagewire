# Roadmap

Only what is still open, on hold or decided against. Finished work is in the
[CHANGELOG](CHANGELOG.md) and the git history; how the app works today is in the
[README](README.md) and [docs/architecture.md](docs/architecture.md). Each open item has an issue
with the details.

## Open

- [ ] Stockwire fields for projectors (`proj_throw_ratio_min/max`, `proj_aspect_ratio`), pending
  agreement on the Stockwire side ([docs/stockwire-integration-spec.md](docs/stockwire-integration-spec.md) §3.7).
- [ ] Check on real hardware what was built against fakes and offline consoles:
  - Mixing Station on a CQ-18T and a GLD-80: PAFL follow, live mutes, the clip warning and the
    console check (#336, #338; [docs/hardware-test-checklist.md](docs/hardware-test-checklist.md));
  - the lighting network check and RDM check on a real rig (#392);
  - the lighting console patch export in grandMA3 and QLC+ 5 (#393).
- [ ] Mixing Station scenes: see and edit them, and load a scene from an Ontime cue (#185).
- [ ] Lighting: a live DMX monitor through Link (#399).
- [ ] Lighting: simple looks from Link for small gigs, an experiment after trying QLC+ (#396).
- [ ] 3D models from Stockwire in the 3D view (the product's own model, or a generic one) (#418).

## On hold

- Pixel map and LED wall for the video suite (decided 2026-12-16).

## Decided against

- The FreeShow bridge: removed (#385, 2026-12-16).
- Deriving graph edges per changed node instead of for the whole job: the whole-job derive stays,
  made faster and guarded by a parity test (#401, 2026-12-16).
- Removing the acoustics, the 3D view, the camera and lens maths, NetBox or the report designer:
  all kept (review 2026-12-16).
