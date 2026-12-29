"""Guided DC lessons graded from solved circuit readings and nets."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .boards import BoardTemplate, pin_anchor

LESSON_IDS: tuple[str, ...] = (
    "blink-uno",
    "ohms-law",
    "series-resistors",
    "parallel-resistors",
    "led-current",
)

_LESSON_INFO: dict[str, tuple[str, str]] = {
    "ohms-law": (
        "Ohm's law",
        "Wire one resistor from 5V to GND and compare the current with I = V / R.",
    ),
    "series-resistors": (
        "Series resistors",
        "Wire two resistors in series from 5V to GND and check the current through both.",
    ),
    "parallel-resistors": (
        "Parallel resistors",
        "Wire two resistors across 5V and GND and check both branches and the total current.",
    ),
    "led-current": (
        "LED current",
        "Wire a resistor and an LED from 5V to GND and keep the LED current between 5 and 25 mA.",
    ),
}

CURRENT_REL_TOL = 0.05
CURRENT_ABS_TOL_MA = 0.5
VOLTAGE_REL_TOL = 0.05
VOLTAGE_ABS_TOL_V = 0.1


@dataclass(frozen=True)
class _Context:
    net_of: dict[str, str]
    resistors: list[dict[str, Any]]
    leds: list[dict[str, Any]]
    resistor_results: dict[str, dict[str, Any]]
    led_results: dict[str, dict[str, Any]]
    five_v_nets: set[str]
    gnd_nets: set[str]
    supply_voltage: float
    powered: bool
    has_error: bool


def _lesson_step(step_id: str, title: str, done: bool, hint: str) -> dict[str, Any]:
    return {"id": step_id, "title": title, "done": bool(done), "hint": hint}


def _pin_net(part: dict[str, Any], pin: str, net_of: dict[str, str]) -> str | None:
    pins = part.get("pins")
    if not isinstance(pins, dict):
        return None
    anchor = pins.get(pin)
    if not isinstance(anchor, str):
        return None
    return net_of.get(anchor)


def _nets(part: dict[str, Any], net_of: dict[str, str]) -> tuple[str | None, str | None]:
    return _pin_net(part, "a", net_of), _pin_net(part, "b", net_of)


def _bridges(
    resistor: dict[str, Any],
    nets_a: set[str],
    nets_b: set[str],
    net_of: dict[str, str],
) -> bool:
    a, b = _nets(resistor, net_of)
    if a is None or b is None:
        return False
    return (a in nets_a and b in nets_b) or (b in nets_a and a in nets_b)


def _current_matches(measured_ma: float, expected_ma: float) -> bool:
    tolerance = max(abs(expected_ma) * CURRENT_REL_TOL, CURRENT_ABS_TOL_MA)
    return abs(measured_ma - expected_ma) <= tolerance


def _currents_match(first_ma: float, second_ma: float) -> bool:
    tolerance = max(
        max(abs(first_ma), abs(second_ma)) * CURRENT_REL_TOL,
        CURRENT_ABS_TOL_MA,
    )
    return abs(first_ma - second_ma) <= tolerance


def _voltage_matches(measured_v: float, expected_v: float) -> bool:
    tolerance = max(abs(expected_v) * VOLTAGE_REL_TOL, VOLTAGE_ABS_TOL_V)
    return abs(measured_v - expected_v) <= tolerance


def _supply_nets(
    board_map: dict[str, BoardTemplate],
    board_order: list[str],
    net_of: dict[str, str],
) -> tuple[set[str], set[str]]:
    five_v: set[str] = set()
    gnd: set[str] = set()
    for board_id in board_order:
        template = board_map.get(board_id)
        if template is None:
            continue
        anchor = pin_anchor(board_id, "5V")
        if anchor in net_of:
            five_v.add(net_of[anchor])
        for gnd_pin in template.get("gnd_pins", ()):
            gnd_anchor = pin_anchor(board_id, gnd_pin)
            if gnd_anchor in net_of:
                gnd.add(net_of[gnd_anchor])
    return five_v, gnd


def _five_volts(
    board_map: dict[str, BoardTemplate], board_order: list[str]
) -> float:
    for board_id in board_order:
        template = board_map.get(board_id)
        if template is None:
            continue
        supply = template.get("supply_pins", {}).get("5V")
        if supply is not None:
            return float(supply["voltage"])
    return 5.0


def _series_joined(
    resistors: list[dict[str, Any]],
    five_v_nets: set[str],
    gnd_nets: set[str],
    net_of: dict[str, str],
) -> bool:
    for first in resistors:
        a, b = _nets(first, net_of)
        for five_net, junction in ((a, b), (b, a)):
            if five_net not in five_v_nets or junction is None:
                continue
            if junction in five_v_nets or junction in gnd_nets:
                continue
            for second in resistors:
                if second["part_id"] == first["part_id"]:
                    continue
                if junction in _nets(second, net_of):
                    return True
    return False


def _series_chain(
    resistors: list[dict[str, Any]],
    five_v_nets: set[str],
    gnd_nets: set[str],
    net_of: dict[str, str],
) -> tuple[dict[str, Any], dict[str, Any]] | None:
    for first in resistors:
        a, b = _nets(first, net_of)
        for five_net, junction in ((a, b), (b, a)):
            if five_net not in five_v_nets or junction is None:
                continue
            if junction in five_v_nets or junction in gnd_nets:
                continue
            for second in resistors:
                if second["part_id"] == first["part_id"]:
                    continue
                c, d = _nets(second, net_of)
                if (c == junction and d in gnd_nets) or (
                    d == junction and c in gnd_nets
                ):
                    return first, second
    return None


def _led_chains(
    resistors: list[dict[str, Any]],
    leds: list[dict[str, Any]],
    five_v_nets: set[str],
    net_of: dict[str, str],
) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    chains: list[tuple[dict[str, Any], dict[str, Any]]] = []
    for resistor in resistors:
        a, b = _nets(resistor, net_of)
        for five_net, other in ((a, b), (b, a)):
            if five_net not in five_v_nets or other is None:
                continue
            for led in leds:
                if _pin_net(led, "anode", net_of) == other:
                    chains.append((resistor, led))
    return chains


def _build_blink(
    board_map: dict[str, BoardTemplate],
    board_order: list[str],
    net_of: dict[str, str],
    resistors: list[dict[str, Any]],
    leds: list[dict[str, Any]],
    led_results: list[dict[str, Any]],
    warnings: list[dict[str, Any]],
    powered: bool,
) -> dict[str, Any]:
    d13_nets = {
        net_of[pin_anchor(board_id, "D13")]
        for board_id in board_order
        if pin_anchor(board_id, "D13") in net_of
    }
    gnd_nets = {
        net_of[pin_anchor(board_id, gnd_pin)]
        for board_id in board_order
        for gnd_pin in board_map[board_id]["gnd_pins"]
        if pin_anchor(board_id, gnd_pin) in net_of
    }

    resistor_choices = [
        resistor
        for resistor in resistors
        if 100 <= resistor["value"] <= 1000
    ]
    led_choices = list(leds)
    led_by_id = {result["part_id"]: result for result in led_results}

    step_resistor = bool(resistor_choices)
    step_led = bool(led_choices)
    step_d13 = False
    step_resistor_to_led = False
    step_led_to_gnd = False
    chain_led_ids: set[str] = set()

    for resistor in resistor_choices:
        pin_a_net = net_of.get(resistor["pins"]["a"])
        pin_b_net = net_of.get(resistor["pins"]["b"])
        for first_net, other_net in ((pin_a_net, pin_b_net), (pin_b_net, pin_a_net)):
            if first_net not in d13_nets:
                continue
            step_d13 = True
            for led in led_choices:
                anode_net = net_of.get(led["pins"]["anode"])
                cathode_net = net_of.get(led["pins"]["cathode"])
                if anode_net != other_net:
                    continue
                step_resistor_to_led = True
                if cathode_net in gnd_nets:
                    step_led_to_gnd = True
                    chain_led_ids.add(led["part_id"])

    has_error = any(warning["severity"] == "error" for warning in warnings)
    step_current = False
    if powered and not has_error:
        for led_id in chain_led_ids:
            result = led_by_id.get(led_id)
            if result is None:
                continue
            if result["on"] and 5.0 <= result["current_ma"] <= 25.0:
                step_current = True
                break

    steps = [
        _lesson_step(
            "resistor",
            "Place a resistor",
            step_resistor,
            "Which part limits the current? Add a resistor between 100 and 1000 ohms.",
        ),
        _lesson_step(
            "led",
            "Place an LED",
            step_led,
            "Which part should light up? Add an LED to the breadboard.",
        ),
        _lesson_step(
            "d13_to_resistor",
            "Wire D13 to the resistor",
            step_d13,
            "Where should the signal from D13 go? Connect D13 to one resistor pin.",
        ),
        _lesson_step(
            "resistor_to_led",
            "Wire the resistor to the LED",
            step_resistor_to_led,
            "Which LED pin must current enter? Join the other resistor pin to the LED anode.",
        ),
        _lesson_step(
            "led_to_gnd",
            "Wire the LED to ground",
            step_led_to_gnd,
            "Where must the current return? Connect the LED cathode to a GND pin.",
        ),
        _lesson_step(
            "power_and_current",
            "Power the LED",
            step_current,
            "Is the bench power on, and does the LED draw 5 to 25 mA? Turn power on and check.",
        ),
    ]
    return {
        "id": "blink-uno",
        "complete": all(step["done"] for step in steps),
        "steps": steps,
    }


def _build_ohms_law(ctx: _Context) -> list[dict[str, Any]]:
    resistors = ctx.resistors
    has_resistor = bool(resistors)
    on_five = any(
        net in ctx.five_v_nets
        for resistor in resistors
        for net in _nets(resistor, ctx.net_of)
        if net is not None
    )
    across = [
        resistor
        for resistor in resistors
        if _bridges(resistor, ctx.five_v_nets, ctx.gnd_nets, ctx.net_of)
    ]
    candidate = across[0] if across else None
    check_done = False
    check_hint = (
        "Can current flow from 5V to GND through one resistor? Wire one resistor pin to 5V "
        "and the other pin to GND, turn bench power on, then compare the current with I = V / R."
    )
    if candidate is not None:
        ohms = float(candidate["value"])
        expected_ma = ctx.supply_voltage / ohms * 1000.0
        result = ctx.resistor_results.get(candidate["part_id"])
        if result is None:
            check_hint = (
                f"I = V / R predicts {expected_ma:.2f} mA for {ohms:g} ohm at "
                f"{ctx.supply_voltage:g} V. Check the resistor pins on 5V and GND."
            )
        elif not ctx.powered:
            check_hint = (
                f"I = V / R predicts {expected_ma:.2f} mA for {ohms:g} ohm at "
                f"{ctx.supply_voltage:g} V. Turn bench power on, then check the "
                "resistor between 5V and GND."
            )
        else:
            measured = float(result["current_ma"])
            drop = float(result["voltage_drop_v"])
            check_done = (
                not ctx.has_error
                and measured > 0.0
                and _current_matches(measured, expected_ma)
                and _voltage_matches(drop, ctx.supply_voltage)
            )
            if ctx.has_error:
                check_hint = (
                    f"I = V / R predicts {expected_ma:.2f} mA, but the solver reports an error. "
                    "Check that 5V reaches one resistor pin and GND the other."
                )
            else:
                check_hint = (
                    f"I = V / R = {ctx.supply_voltage:g} V / {ohms:g} ohm = "
                    f"{expected_ma:.2f} mA. The solver reads {measured:.2f} mA and "
                    f"{drop:.2f} V across the resistor. Check the 5V pin and the GND pin."
                )

    return [
        _lesson_step(
            "resistor",
            "Place a resistor",
            has_resistor,
            "Which part carries the current? Add one resistor to the breadboard and measure its current.",
        ),
        _lesson_step(
            "wire_5v",
            "Wire 5V to the resistor",
            on_five,
            "Which board pin supplies 5 V? Connect the Uno 5V pin to one resistor pin.",
        ),
        _lesson_step(
            "wire_gnd",
            "Wire the resistor to GND",
            bool(across),
            "Which net returns the current? Connect the other resistor pin to a GND pin.",
        ),
        _lesson_step(
            "power",
            "Power the bench",
            ctx.powered,
            "Is bench power on? Turn it on before reading the current; no current flows while it is off.",
        ),
        _lesson_step(
            "check_current",
            "Check I = V / R",
            check_done,
            check_hint,
        ),
    ]


def _build_series_resistors(ctx: _Context) -> list[dict[str, Any]]:
    resistors = ctx.resistors
    placed = len(resistors) >= 2
    on_five = any(
        net in ctx.five_v_nets
        for resistor in resistors
        for net in _nets(resistor, ctx.net_of)
        if net is not None
    )
    joined = _series_joined(resistors, ctx.five_v_nets, ctx.gnd_nets, ctx.net_of)
    chain = _series_chain(resistors, ctx.five_v_nets, ctx.gnd_nets, ctx.net_of)
    check_done = False
    check_hint = (
        "Where does the current go? In series the path runs 5V to R1, R1 to R2 at one junction, "
        "then R2 to GND. R total = R1 + R2 and I = V / (R1 + R2)."
    )
    if chain is not None:
        first, second = chain
        r1 = float(first["value"])
        r2 = float(second["value"])
        total = r1 + r2
        expected_ma = ctx.supply_voltage / total * 1000.0
        first_result = ctx.resistor_results.get(first["part_id"])
        second_result = ctx.resistor_results.get(second["part_id"])
        if first_result is not None and second_result is not None:
            first_ma = float(first_result["current_ma"])
            second_ma = float(second_result["current_ma"])
            if not ctx.powered:
                check_hint = (
                    f"R total = R1 + R2 = {r1:g} + {r2:g} = {total:g} ohm, so "
                    f"I = V / R total = {expected_ma:.2f} mA from 5V to GND. Turn bench power on, "
                    "then check the current through both resistors."
                )
            elif ctx.has_error:
                check_hint = (
                    f"R total = R1 + R2 = {total:g} ohm predicts {expected_ma:.2f} mA, "
                    "but the solver reports an error. Check 5V on R1, the junction "
                    "between R1 and R2, and GND on R2."
                )
            else:
                check_done = (
                    first_ma > 0.0
                    and second_ma > 0.0
                    and _currents_match(first_ma, second_ma)
                    and _current_matches(first_ma, expected_ma)
                    and _current_matches(second_ma, expected_ma)
                )
                check_hint = (
                    f"R total = R1 + R2 = {r1:g} + {r2:g} = {total:g} ohm, so "
                    f"I = V / R total = {expected_ma:.2f} mA. The solver reads "
                    f"{first_ma:.2f} mA and {second_ma:.2f} mA. Check that R1 and R2 "
                    "share one junction, with 5V on the first resistor and GND on the second."
                )

    return [
        _lesson_step(
            "resistors",
            "Place two resistors",
            placed,
            "Which two resistors should share the current? Add two resistors to the breadboard.",
        ),
        _lesson_step(
            "wire_5v",
            "Wire 5V to the first resistor",
            on_five,
            "Where does the series path start? Connect 5V to one pin of the first resistor.",
        ),
        _lesson_step(
            "join",
            "Join the two resistors",
            joined,
            "Which net joins the pair? Wire the other pin of the first resistor to one pin of the second.",
        ),
        _lesson_step(
            "wire_gnd",
            "Wire the second resistor to GND",
            chain is not None,
            "Where does the path end? Wire the free pin of the second resistor to a GND pin.",
        ),
        _lesson_step(
            "power",
            "Power the bench",
            ctx.powered,
            "Is bench power on? Turn it on so current flows through both resistors.",
        ),
        _lesson_step(
            "check_current",
            "Check series current",
            check_done,
            check_hint,
        ),
    ]


def _build_parallel_resistors(ctx: _Context) -> list[dict[str, Any]]:
    resistors = ctx.resistors
    placed = len(resistors) >= 2
    across = [
        resistor
        for resistor in resistors
        if _bridges(resistor, ctx.five_v_nets, ctx.gnd_nets, ctx.net_of)
    ]
    pair = across[:2]
    wired = len(across) >= 2
    drops_done = False
    total_done = False
    drops_hint = (
        "Does each resistor have one pin on 5V and the other on GND? "
        "In parallel each branch sees 5 V."
    )
    total_hint = (
        "What is the total current? In parallel I total = V / R1 + V / R2 = "
        "V x (1 / R1 + 1 / R2). Wire both resistors from 5V to GND."
    )
    if len(pair) == 2:
        first, second = pair
        r1 = float(first["value"])
        r2 = float(second["value"])
        first_result = ctx.resistor_results.get(first["part_id"])
        second_result = ctx.resistor_results.get(second["part_id"])
        if first_result is not None and second_result is not None:
            first_drop = float(first_result["voltage_drop_v"])
            second_drop = float(second_result["voltage_drop_v"])
            first_ma = float(first_result["current_ma"])
            second_ma = float(second_result["current_ma"])
            expected_total = (
                ctx.supply_voltage * (1.0 / r1 + 1.0 / r2) * 1000.0
            )
            if not ctx.powered:
                drops_hint = (
                    "In parallel each branch sees the full 5 V. Turn bench power on, "
                    "then read the drop across each resistor."
                )
                total_hint = (
                    f"I total = V x (1 / R1 + 1 / R2) = {expected_total:.2f} mA for "
                    f"{r1:g} and {r2:g} ohm at {ctx.supply_voltage:g} V. Turn bench power on, "
                    "then check that both resistors reach 5V and GND."
                )
            elif ctx.has_error:
                drops_hint = (
                    "The solver reports an error. Check that each resistor has one pin on 5V "
                    "and the other on GND."
                )
                total_hint = (
                    f"I total = V x (1 / R1 + 1 / R2) predicts {expected_total:.2f} mA, "
                    "but the solver reports an error. Check that both resistors reach 5V and GND."
                )
            else:
                drops_done = (
                    first_drop > 0.0
                    and second_drop > 0.0
                    and first_ma > 0.0
                    and second_ma > 0.0
                    and _voltage_matches(first_drop, ctx.supply_voltage)
                    and _voltage_matches(second_drop, ctx.supply_voltage)
                )
                total_measured = first_ma + second_ma
                total_done = (
                    drops_done
                    and _current_matches(total_measured, expected_total)
                )
                drops_hint = (
                    f"In parallel each branch sees the full {ctx.supply_voltage:g} V. "
                    f"The solver reads {first_drop:.2f} V at {first_ma:.2f} mA and "
                    f"{second_drop:.2f} V at {second_ma:.2f} mA. Check that each resistor "
                    "has one pin on 5V and one pin on GND."
                )
                total_hint = (
                    f"I total = V x (1 / R1 + 1 / R2) = {ctx.supply_voltage:g} V x "
                    f"(1/{r1:g} + 1/{r2:g}) ohm = {expected_total:.2f} mA. The solver reads "
                    f"{total_measured:.2f} mA ({first_ma:.2f} + {second_ma:.2f} mA). "
                    "Check that both resistors reach 5V and GND."
                )
    elif len(across) == 1:
        drops_hint = (
            "One resistor is across 5V and GND. Wire the second resistor the same way "
            "so both branches see 5 V."
        )
        total_hint = (
            "One resistor is across 5V and GND. Add the second resistor with one pin on 5V "
            "and the other on GND."
        )

    return [
        _lesson_step(
            "resistors",
            "Place two resistors",
            placed,
            "Which two resistors should sit side by side? Add two resistors to the breadboard.",
        ),
        _lesson_step(
            "wire_parallel",
            "Wire each resistor across 5V and GND",
            wired,
            "Does each resistor have a path from 5V to GND? Wire one pin of each resistor to 5V "
            "and the other pin to GND.",
        ),
        _lesson_step(
            "power",
            "Power the bench",
            ctx.powered,
            "Is bench power on? Turn it on so both branches carry current.",
        ),
        _lesson_step(
            "drops",
            "Check both voltage drops",
            drops_done,
            drops_hint,
        ),
        _lesson_step(
            "total",
            "Check total current",
            total_done,
            total_hint,
        ),
    ]


def _build_led_current(ctx: _Context) -> list[dict[str, Any]]:
    resistors = ctx.resistors
    leds = ctx.leds
    has_resistor = bool(resistors)
    has_led = bool(leds)
    on_five = any(
        net in ctx.five_v_nets
        for resistor in resistors
        for net in _nets(resistor, ctx.net_of)
        if net is not None
    )
    chains = _led_chains(resistors, leds, ctx.five_v_nets, ctx.net_of)
    wired_to_led = bool(chains)
    grounded = [
        (resistor, led)
        for resistor, led in chains
        if _pin_net(led, "cathode", ctx.net_of) in ctx.gnd_nets
    ]
    check_done = False
    check_hint = (
        "Why does the LED need a resistor? I = (V - Vf) / R. With 220 ohm on 5 V, "
        "a red LED draws about 14 mA; aim for 5 to 25 mA."
    )
    if grounded:
        resistor, led = grounded[0]
        ohms = float(resistor["value"])
        result = ctx.led_results.get(led["part_id"])
        vf = float(result["vf"]) if result is not None else 1.8
        expected_ma = (ctx.supply_voltage - vf) / ohms * 1000.0
        if result is None:
            check_hint = (
                f"A resistor limits the LED current: I = (V - Vf) / R. With {ohms:g} ohm "
                f"and Vf {vf:.1f} V, expect about {expected_ma:.1f} mA. Aim for 5 to 25 mA."
            )
        elif not ctx.powered:
            check_hint = (
                f"A resistor limits the LED current: I = (V - Vf) / R. With {ohms:g} ohm "
                f"and Vf {vf:.1f} V, expect about {expected_ma:.1f} mA. Turn bench power on "
                "and keep the LED between 5 and 25 mA."
            )
        else:
            measured = float(result["current_ma"])
            lit = bool(result["on"])
            check_done = not ctx.has_error and lit and 5.0 <= measured <= 25.0
            if ctx.has_error:
                check_hint = (
                    "A resistor limits the LED current: I = (V - Vf) / R. "
                    f"With {ohms:g} ohm the solver reads {measured:.2f} mA and reports an error. "
                    "Check the 5V pin, the resistor, the LED anode and the GND pin; "
                    "a larger resistor lowers the current."
                )
            else:
                advice = ""
                if measured < 5.0:
                    advice = " Use a smaller resistor such as 220 ohm."
                elif measured > 25.0:
                    advice = " Use a larger resistor to lower the current."
                check_hint = (
                    "A resistor limits the LED current: I = (V - Vf) / R = "
                    f"({ctx.supply_voltage:g} V - {vf:.1f} V) / {ohms:g} ohm = "
                    f"{expected_ma:.1f} mA. The solver reads {measured:.2f} mA. "
                    f"Aim for 5 to 25 mA; 220 ohm is a good series resistor.{advice}"
                )

    return [
        _lesson_step(
            "resistor",
            "Place a resistor",
            has_resistor,
            "Which part limits the current? Add a resistor in series with the LED.",
        ),
        _lesson_step(
            "led",
            "Place an LED",
            has_led,
            "Which part should light up? Add an LED to the breadboard.",
        ),
        _lesson_step(
            "wire_5v",
            "Wire 5V to the resistor",
            on_five,
            "Which board pin supplies 5 V? Connect the Uno 5V pin to one resistor pin.",
        ),
        _lesson_step(
            "resistor_to_led",
            "Wire the resistor to the LED anode",
            wired_to_led,
            "Which LED pin must current enter? Join the other resistor pin to the LED anode.",
        ),
        _lesson_step(
            "led_to_gnd",
            "Wire the LED cathode to GND",
            bool(grounded),
            "Which LED pin returns the current? Connect the LED cathode to a GND pin.",
        ),
        _lesson_step(
            "power_and_current",
            "Power the LED",
            check_done,
            check_hint,
        ),
    ]


def build_lesson(
    lesson_id: Any,
    *,
    board_map: dict[str, BoardTemplate],
    board_order: list[str],
    net_of: dict[str, str],
    resistors: list[dict[str, Any]],
    leds: list[dict[str, Any]],
    resistor_results: list[dict[str, Any]],
    led_results: list[dict[str, Any]],
    warnings: list[dict[str, Any]],
    powered: bool,
) -> dict[str, Any] | None:
    if not isinstance(lesson_id, str):
        return None
    if lesson_id == "blink-uno":
        return _build_blink(
            board_map,
            board_order,
            net_of,
            resistors,
            leds,
            led_results,
            warnings,
            powered,
        )
    if lesson_id not in _LESSON_INFO:
        return None

    five_v_nets, gnd_nets = _supply_nets(board_map, board_order, net_of)
    ctx = _Context(
        net_of=net_of,
        resistors=resistors,
        leds=leds,
        resistor_results={item["part_id"]: item for item in resistor_results},
        led_results={item["part_id"]: item for item in led_results},
        five_v_nets=five_v_nets,
        gnd_nets=gnd_nets,
        supply_voltage=_five_volts(board_map, board_order),
        powered=powered,
        has_error=any(
            warning.get("severity") == "error" for warning in warnings
        ),
    )
    builders = {
        "ohms-law": _build_ohms_law,
        "series-resistors": _build_series_resistors,
        "parallel-resistors": _build_parallel_resistors,
        "led-current": _build_led_current,
    }
    steps = builders[lesson_id](ctx)
    title, summary = _LESSON_INFO[lesson_id]
    return {
        "id": lesson_id,
        "title": title,
        "summary": summary,
        "complete": all(step["done"] for step in steps),
        "steps": steps,
    }
