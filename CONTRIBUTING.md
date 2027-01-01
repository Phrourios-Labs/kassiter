# Contributing to Kassiter

Bug reports with a project archive attached are the most useful thing you can send. For anything
larger than a bug fix, open an issue first. Security problems go through [SECURITY.md](SECURITY.md).

## Set up

You need Python 3.11 or newer and Node 22 or newer.

```sh
python3 -m venv .venv
. .venv/bin/activate
pip install -e "server[dev]"
npm --prefix web ci
./scripts/check.sh
```

Tests that need `arduino-cli` or `tsci` skip when the tool is missing. For UI work, run the server
and `npm --prefix web run dev`.

## Rules

- Read the invariants in [AGENTS.md](AGENTS.md). The main ones: nothing loads from a remote host,
  numbers come from solvers and datasheets, and writing to hardware needs a person to confirm it.
- Board pins and positions live in the JSON files in `server/kassiter_server/`, one per board. To add
  a two-row board, copy `raspberry_pi_pico.json`, load it in `boards.py` and `web/src/scene/layout.ts`,
  add its Blink pin in `store.py` and `BoardTemplateId` in `web/src/types.ts`, add its core and FQBN
  to `BOARD_TARGETS` in `firmware_compile.py`, and test the pin order against an independent source,
  such as the maker's guide or its KiCad footprint.
- Bench modules are JSON files in `server/kassiter_server/modules/`, one per breakout board. Record the
  header pins with positions from the top-left corner, supply range, logic voltage and the source you
  checked. Run `server/tests/test_modules_catalog.py`; see [docs/MODULES.md](docs/MODULES.md).
- Do not copy code, models or artwork from a project without a permissive licence.
  [docs/REFERENCES.md](docs/REFERENCES.md) lists the ones to stay clear of.
- Add a test for new behavior, and a line in [CHANGELOG.md](CHANGELOG.md) when users will notice.
- Write plainly, and say what you did not check. No AI attribution in commits or pull requests.

You keep the copyright on what you send. It comes in under [Apache-2.0](LICENSE), section 5.
