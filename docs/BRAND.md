# Kassiter brand and visual direction

## Name

**Kassiter**, pronounced KASS-ih-ter. From the Greek *kassiteros*, tin: the metal in solder, and what turns loose parts into a circuit. Greek names run through Phrourios Labs. Write it with a capital K in text and `kassiter` in code.

## Voice

- Plain words, short sentences, active voice.
- Lead with the action or the number. Show units (V, mA, mm, °C).
- Say what is known: observed, inferred or unknown. Never dress a guess as a measurement.
- In Learn mode, ask the next question before giving the answer.
- No hype, no exclamation marks, no anthropomorphic claims about the agent.

## Direction

An instrument bench, not a neon arcade. Dark graphite and green-black surfaces, warm paper text, copper and solder accents, FR4 green for boards, amber for heat and warnings. The 3D bench is the work surface; interface chrome stays quiet. A light drafting theme comes later for daylight and print-like views.

Avoid: purple-to-pink gradients, glassmorphism cards, floating blobs, glow on every control, remote fonts, stock 3D models.

## Tokens

| Token | Value | Use |
|---|---|---|
| `--bg` | `#0b0f0e` | app background |
| `--bg-2` | `#0e1513` | raised background |
| `--panel` | `#121816` | docks and bars |
| `--panel-2` | `#18211e` | controls and chips |
| `--line` | `#24312c` | borders and dividers |
| `--line-strong` | `#33443d` | focus and active borders |
| `--ink` | `#eae6da` | primary text |
| `--muted` | `#93a19b` | secondary text |
| `--faint` | `#66746e` | disabled text and hints |
| `--copper` | `#d98a54` | primary action, copper traces |
| `--copper-soft` | `#e8aa6f` | hover and highlight |
| `--tin` | `#cfd6d3` | the pad in the mark, nothing else |
| `--fr4` | `#1f6b4a` | board green |
| `--flux` | `#e0a33a` | warnings, flux amber |
| `--good` | `#6fc49a` | healthy state |
| `--bad` | `#df6b5f` | error, short circuit |

Mode accents shift the focus ring and the small mode mark: Learn uses copper, Lab uses a cool phosphor teal (`#68c7b5`).

## Type

- UI: system sans stack (`ui-sans-serif, system-ui, -apple-system, "Segoe UI", sans-serif`).
- Numbers, units, pin names, code: system mono stack (`ui-monospace, "SFMono-Regular", "JetBrains Mono", Menlo, monospace`).
- No webfont downloads. Tabular numbers for measurements.
- Section labels are short, sentence case, with a small mono or tracked hint only where it aids scanning.

## Layout

- Top bar: mark and name, Learn/Lab switch, local status.
- Left dock: boards, parts, project tree.
- Stage: 3D bench, full bleed. Overlays sit in corners with low chrome.
- Right dock: inspector and agent. The agent column includes camera and microphone controls.
- Bottom bar: mode state, units, server state, measurement readout.
- Mobile: stage first; docks become sheets; camera and talk controls stay in reach of the thumb.

## Motion

- Fast and functional, 120 to 200 ms. No idle motion.
- The LED glows and parts move only when they mean something.
- Respect `prefers-reduced-motion`.

## Mark

A letter K made of copper traces that meet at one tinned pad. The pad is the only silver in the palette, because tin is the name. The traces keep one width with round ends, like routed copper. Source: `web/src/components/Mark.tsx`, `web/public/icons/icon.svg` and `tools/make_icons.py`; change all three together.

## Honesty rules in the interface

- A placeholder says it is a placeholder.
- A disabled control explains why it is disabled.
- No fake data, fake readings or fake agent output.
- When a mode changes UI depth, the switch is visible and reversible.
