# Changelog

## Unreleased

### Changed

- The project is now called Kassiter; it was Padstack. Environment variables start with `KASSITER_`,
  data lives in `~/.local/share/kassiter`, and casing packages use `kassiter-casing/v1`. Move your
  data folder and export old casings again.

### Security

- The server refuses unknown host names and requests from other websites. Before this, a page open
  in the same browser could reach a running Kassiter. If you publish Kassiter through a proxy or
  `tailscale serve`, add its name to `KASSITER_ALLOWED_HOSTS` or it will answer 400.

### Fixed

- The Uno R3 now matches KiCad's footprint in the bench, PCB and casing. Boards and cases exported
  before 2026-12-29 have the wrong positions: export them again.
- The casing lets the USB socket through, and parts on the shield stay clear of it.

### Added

- Printable fit check on Letter and A4, a board layout that shows without an export, and pin hints.

## 0.2.0

The first working bench: breadboard, DC solver, meter, five lessons, schematic, firmware compile and
Blink simulation, shield export, casing generation and review, build review, bench probe and local
agent.
