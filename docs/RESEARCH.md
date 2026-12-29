# Research and sources

Checked 2026-12-29. This page records the studies, specifications and tools that shape Padstack. Each source lists what it supports and how Padstack uses it. arXiv entries are preprints unless noted. Journal entries carry DOIs. Padstack cites these sources for design decisions; none of them evaluates Padstack itself.

## Method

- Queried the arXiv API on 2026-12-29 for circuit prototyping, electronics education, circuit tutoring, schematic and PCB generation, LLM-assisted EDA, personal fabrication and laboratory simulation.
- Resolved journal metadata through Crossref and OpenAlex.
- Checked tool and data-sheet URLs on 2026-12-29. Read abstracts, not every full paper.
- Selected sources that change a Padstack feature, test or safety rule. Sources that only repeat the premise were dropped.

## What the evidence changes

| Area | Evidence | Padstack response |
|---|---|---|
| Learning | Retrieval practice, feedback and worked guidance improve retention [R20][R21][R22]. Interactive simulations help when tasks guide prediction and sense-making [R23][R24]. | Add predict-then-run prompts, explain state changes with solver numbers, keep hints short, and map wrong answers to likely misconceptions. |
| Circuit tutoring | CircuTutor computes before and after states and explains causal chains [R4]. AITEE reconstructs circuits, grounds answers in lecture material and SPICE, and uses Socratic dialogue [R3]. | Ground every agent answer in the project document and solver output. Show measured values next to expected values. Ask before giving a full solution. |
| Prototyping behavior | Wire Your Way shows makers build and debug in personal ways; fixed step-by-step tutorials fit poorly [R1]. | Keep Learn mode structured, but keep Lab mode open. Offer checks on demand instead of locking the bench to one path. |
| Agent reliability | Chat Debugging found useful LLM suggestions next to weak 2D/3D image reasoning and unjustified confidence [R2]. LLM explanations of EDA errors were fully correct in about 71% of sampled cases [R13]. | Never present agent claims as verified. Run the solver and compiler first, label uncertain readings and require Apply for project edits. |
| Simulation model | Modified nodal analysis is the standard foundation for voltage sources and general linear networks [R26]. CircuTutor and AITEE validate states through SPICE-compatible solvers [R3][R4]. | Keep the fast DC solver for the bench, expose its assumptions, and cross-check against ngspice before adding transient or AC claims. Plan a SPICE layer for reactive and nonlinear cases. |
| Schematic and PCB | Structured representations with deterministic verification outperform raw geometry or unchecked generation [R6][R7]. JSON-style PCB text gave the highest benchmark accuracy in PCB-QA [R10]. Schematic-to-netlist extraction still misses about 15% of connections end to end [R11]. | Treat the netlist as the source of truth for exports. Validate topology before layout. Add KiCad schematic and netlist handoff with ERC and DRC gates. |
| Prototype to production | PCB-ready breakout boards identify the gap between breadboard prototypes and production boards [R14]. Printegrated Circuits shows printed enclosures with embedded PCBs [R15]. | Build a path from solved circuit to netlist, BOM, build sheet, KiCad handoff and enclosure model. Keep each export inspectable. |
| Hardware diagnostics | In-situ validation on an augmented breadboard helps makers debug their own builds [R1]. Digital lab tools complement physical labs when they add measurement and feedback [R18]. | Add a read-only serial bench probe. Compare measured pin and rail voltages with solver expectations. Require explicit approval for any future output or programming action. |
| Accessibility | WCAG 2.2 sets keyboard, focus, contrast and touch requirements [R35]. | Keyboard paths for tools and dialogs, visible focus, 44px touch targets, 16px mobile inputs, responsive layout and a readable fallback when WebGL is unavailable. |

## Simulation scope and electrical model

Padstack currently solves a DC operating point for 5 V, 3.3 V, D13, resistors, LEDs and buttons. It uses nodal conductances, piecewise LED forward drops and fixed supply series resistance. This is useful for checking a breadboard lesson, a short or an overcurrent fault. It is not SPICE.

Sources:

- Ho, Ruehli and Brennan define modified nodal analysis, which adds voltage-source currents and handles ideal sources cleanly [R26].
- ngspice documents device models, transient integration and operating-point analysis [R31].
- CircuTutor and AITEE run SPICE or SPICE-compatible solvers so displayed states match circuit physics [R3][R4].
- GSEIM shows the value of an open educational simulator with inspectable element models [R17].
- Falstad CircuitJS and Wokwi elements show two common browser approaches: a compact educational simulator and reusable part visuals [R32][R33].

Product decisions:

1. Show voltage, current, resistance and power with units on every node and part. Keep the reference ground explicit.
2. Add a virtual multimeter and two-point probe for voltage, branch current, resistance and continuity. Compute values from the solver, not from a separate hand-coded table.
3. State the solver limits in the UI. Do not label DC values as transient or AC results.
4. Add a SPICE cross-check suite with known circuits: voltage divider, series LEDs, parallel loads, short, open, reversed LED and button states.
5. Add capacitors, inductors, diodes, transistors and a transient engine behind a SPICE layer. Keep the simple DC check fast for live dragging.

## Learning design

Sources:

- Retrieval practice improves long-term retention more than repeated study; testing is a learning event [R20].
- Feedback works best when it answers three questions: where am I going, how am I going and where do I go next [R21].
- Cognitive load theory warns that extraneous interface work competes with schema building [R22].
- PhET studies show interactive simulations improve conceptual learning when tasks guide exploration and sense-making [R23][R24].
- Engelhardt and Beichner provide the DIRECT concept inventory and document persistent DC circuit misconceptions [R25].
- A breadboard lab with multimeters and resistor combinations supports Ohm's law and equivalent-resistance reasoning [R19].
- Lahme et al. surveyed 79 physics lab instructors in three countries; instructors valued simulations and digital tools alongside hands-on work [R18].

Product decisions:

1. Before a learner presses Power, ask for a prediction: LED state, current range or likely fault. Compare the prediction with the solver result.
2. Use feedback on the work, not praise. Name the node, the value and the next check.
3. Explain state changes with a cause chain: change in resistance, change in series current, change in LED current.
4. Build lessons around specific misconceptions: a resistor in the wrong column, a missing ground, an LED in reverse, parallel paths that share current.
5. Add short lessons for Ohm's law, series resistors, parallel resistors and LED current limiting. Use the solver to grade checks.
6. Keep a free Lab mode. Do not force experienced users through lesson steps.
7. Use DIRECT concepts as an assessment blueprint. Do not copy protected test items.

## Agent and debugging behavior

Sources:

- AITEE combines circuit reconstruction, retrieval over course material, parallel SPICE and Socratic questioning [R3].
- CircuTutor turns answer differences into likely misconceptions and adaptive follow-up tasks [R4].
- Chat Debugging found that students used text and images with LLMs, received some useful debugging ideas and also met overconfident wrong answers and weak image reasoning [R2].
- LLM explanations of EDA synthesis errors were correct and complete about 71% of the time for novice learners [R13].
- Yang and Lin show students and engineers can miss technical accuracy and readability errors in AI-assisted technical writing [R5].
- The EDA survey by Xu et al. records both the breadth and the reliability limits of LLM use in hardware workflows [R12].

Product decisions:

1. Give the agent structured project state, solver readings, compiler diagnostics and a netlist. Do not ask it to infer values from a screenshot when the document has them.
2. Require tool results for claims about current, voltage, pin state or compile status.
3. Show proposed edits as patches. Require Apply and keep undo.
4. When the agent reads a photo, keep the original, separate observed marks from inferred marks and state camera limits.
5. Evaluate the agent on fixed bench tasks: find an open ground, find a reversed LED, fix a compile error and explain a divider. Record failures.
6. Keep the agent local. No project data leaves the machine or tailnet.

## Schematic, PCB and fabrication handoff

Sources:

- SchGen encodes schematics with relative placement and pin-name wiring and reports better connectivity and function than weaker representations [R6].
- PCBSchemaGen uses a deterministic structural verifier with pin-level error localization and reports 81.3% task pass rate with a 31B model on its benchmarks [R7].
- Schemato converts netlists to LTSpice `.asc` schematics with up to 76% compile success on its test set [R8].
- EEschematic builds a multimodal agent for analog schematic generation [R9].
- PCB-QA provides 480 PCB question-answer pairs and reports 93% accuracy for one model using a JSON-based text format [R10].
- PCBnet provides more than 300 real designs with annotated pins and paired SPICE netlists; its schematic-to-netlist pipeline reaches 84.47% end-to-end connectivity accuracy [R11].
- Garza and Swanson argue for PCB-ready breakout boards that connect prototyping to production [R14].
- Li formulates stripboard layout as declarative synthesis and multi-objective optimization [R16].
- Child et al. demonstrate 3D-printed objects with embedded PCBs [R15].

Product decisions:

1. Add a canonical netlist model with board, part, pin, net, value and footprint fields. Make exports read this model. The Uno shield implementation is in `docs/PCB.md`.
2. Generate a human-readable schematic from the same model. Keep schematic and breadboard in sync through the project document.
3. Add KiCad schematic export, netlist export and `kicad-cli` ERC and DRC runs as separate checks. Never claim electrical sign-off from Padstack's own check. `tscircuit` exports a KiCad project today; direct `kicad-cli` ERC and DRC runs remain open.
4. Use constraint checks and deterministic verifiers before any generative schematic or layout suggestion.
5. Keep BOM fields useful for real purchasing: reference, kind, value, package, notes and optional manufacturer part number.
6. Add layout assistance later: stripboard and PCB placement with explicit geometric and electrical constraints. The casing exchange and fit review are documented in `docs/CASING.md`.

## Firmware, emulation and hardware probes

Sources and tools:

- avr8js emulates AVR instructions and peripherals in JavaScript under the MIT licence [R27].
- Arduino CLI builds sketches from the command line; Padstack pins `arduino:avr:uno` and `arduino-cli` 1.6.1 on the server [R28].
- The Arduino Uno R3 documentation and ATmega328P datasheet define pin and timer behavior [R29][R30].
- KiCad CLI documentation defines ERC, DRC, BOM and fabrication exports [R34].
- Wokwi elements and tscircuit show reusable part visuals and electronics-as-code schemas [R33][R36].

What Padstack proves now:

- The server compiles the saved Blink sketch with `arduino-cli` and returns Intel HEX.
- `avr8js` executes the returned HEX at 16 MHz with Timer0/1/2 enabled.
- A browser test checks PB5 toggles at one second intervals and D13 updates the DC check.
- The compile check reports 924 bytes of program storage and 9 bytes of global variables for the default Blink sketch.

Limits and next steps:

1. Only the ATmega328P on an Uno is compiled and simulated. Do not imply ESP32 emulation exists.
2. Move long simulations to a Web Worker before adding RP2040 or ESP32 targets.
3. Add a serial monitor and simulated GPIO inputs before calling the firmware workflow complete.
4. Treat a physical ESP32 as a measurement device, not a trusted source. Use a defined serial JSON protocol, 3.3 V-safe inputs, resistor dividers for higher voltages and clear channel labels.
5. Compare live readings with solver expectations and label differences as findings, not automatic proof of a wiring fault. Protocol 1 and the ESP32 hardware limits are in `docs/HARDWARE.md`.

## Accessibility and delivery

Sources:

- Web Content Accessibility Guidelines 2.2 defines focus, keyboard, target size, contrast and status rules [R35].
- Existing Padstack checks enforce local-only runtime assets: `scripts/check_local_only.py` reports no external origins.
- Headless captures on 2026-12-29 covered 1920x1080, 1440x900, 390x844, 320x568 and 844x390 landscape. The phone layout has no horizontal overflow at 320px.

Product decisions:

1. Every tool and panel action has a keyboard path and visible focus.
2. A WebGL failure shows a readable bench fallback while projects, firmware and exports stay usable.
3. Phone layouts keep the 3D bench above a scrollable tabbed dock sheet with 44px controls and 16px inputs.
4. Keep runtime requests same-origin. The app shell can cache offline; project data stays on the local server.

## Reference list

### Papers and preprints

- [R1] P. Lertjaturaphat, J. Rhee, J. You and A. Bianchi. "Wire Your Way: Hardware-Contextualized Guidance and In-situ Tests for Personalized Circuit Prototyping." arXiv:2603.05085, 2026-03-05. https://arxiv.org/abs/2603.05085
- [R2] J. Hu and A. Ash. "Chat Debugging: An Exploratory Study of Human-AI Collaboration to Debug Analog Circuits." arXiv:2608.02955, 2026-08-03. https://arxiv.org/abs/2608.02955
- [R3] C. Knievel, A. Bernhardt and C. Bernhardt. "AITEE - Agentic Tutor for Electrical Engineering." arXiv:2505.21582, 2025-05-27. https://arxiv.org/abs/2505.21582
- [R4] Z. Luo, X. Ma, L. Chen and X. Chen. "CircuTutor: Transforming Static Circuit Problems into Intelligent and Dynamic Tutoring." arXiv:2609.08254, 2026-09-08. https://arxiv.org/abs/2609.08254
- [R5] M. Yang and F. Lin. "When Students Write with AI: Lessons from Power Electronics Education." arXiv:2611.35472, 2026-11-26. https://arxiv.org/abs/2611.35472
- [R6] Q. Luo, R. Ma, X. Zhang and L. Qiu. "SchGen: PCB Schematic Generation with Semantic-Grounded Code Representations." arXiv:2605.30345, 2026-05-28. https://arxiv.org/abs/2605.30345
- [R7] H. Zou, P. Han, E. Nazerian, M. Zhang, Z. Guo and A. Q. Huang. "PCBSchemaGen: Reward-Guided LLM Code Synthesis for Printed Circuit Boards (PCB) Schematic Design with Structured Verification." arXiv:2602.00510, 2026-01-31. https://arxiv.org/abs/2602.00510
- [R8] R. Matsuo et al. "Schemato - An LLM for Netlist-to-Schematic Conversion." arXiv:2411.13899, 2024-11-21. https://arxiv.org/abs/2411.13899
- [R9] C. Liu and D. Chitnis. "EEschematic: Multimodal-LLM Based AI Agent for Schematic Generation of Analog Circuit." arXiv:2510.17002, 2025-10-19. https://arxiv.org/abs/2510.17002
- [R10] S. Srinivasan, B. Tan, B. Turnbull and H. Pearce. "PCB-QA: Evaluating LLMs over the First Printed Circuit Board Design Question-Answer Dataset." arXiv:2606.23704, 2026-06-10. https://arxiv.org/abs/2606.23704
- [R11] Z. Huang et al. "PCBnet: A Dataset and Automatic Construction of SPICE Netlists from Schematic Images." arXiv:2608.27923, 2026-08-28. https://arxiv.org/abs/2608.27923
- [R12] K. Xu et al. "Large Language Models (LLMs) for Electronic Design Automation (EDA)." arXiv:2508.20030, 2025-08-27. https://arxiv.org/abs/2508.20030
- [R13] S. Qiu, B. Tan and H. Pearce. "LLM-aided explanations of EDA synthesis errors." arXiv:2404.07235, 2024-04-07. https://arxiv.org/abs/2404.07235
- [R14] J. Garza and S. Swanson. "PCB-ready breakout boards: Bridging the gap between electronics prototyping and production." arXiv:2303.06620, 2023-03-12. https://arxiv.org/abs/2303.06620
- [R15] O. Child, O. Hanton, J. Dawson, S. Hodges and M. Fraser. "Printegrated Circuits: Personal Fabrication of 3D Printed Devices with Embedded PCBs." arXiv:2509.08459, 2025-09-10. https://arxiv.org/abs/2509.08459
- [R16] F. Li. "Declarative Synthesis and Multi-Objective Optimization of Stripboard Circuit Layouts Using Answer Set Programming." arXiv:2512.04910, 2025-12-04. https://arxiv.org/abs/2512.04910
- [R17] M. B. Patil, V. V. S. P. K. Hari, R. D. Korgaonkar and K. Appaiah. "An open-source simulation package for power electronics education." arXiv:2204.12924, 2022-04-25. https://arxiv.org/abs/2204.12924
- [R18] S. Z. Lahme et al. "Physics lab courses under digital transformation: A tri-national survey among university lab instructors about the role of new digital technologies and learning objectives." arXiv:2305.08515, 2023-05-15. https://arxiv.org/abs/2305.08515
- [R19] K. Rogers and L. Fleischfresser. "An Electric Circuit Lab for General Physics Classes." arXiv:1006.5157, 2010-06-26. https://arxiv.org/abs/1006.5157
- [R20] H. L. Roediger III and J. D. Karpicke. "Test-Enhanced Learning: Taking Memory Tests Improves Long-Term Retention." Psychological Science 17(3), 249-255, 2006. DOI: 10.1111/j.1467-9280.2006.01693.x
- [R21] J. Hattie and H. Timperley. "The Power of Feedback." Review of Educational Research 77(1), 81-112, 2007. DOI: 10.3102/003465430298487
- [R22] J. Sweller. "Cognitive Load During Problem Solving: Effects on Learning." Cognitive Science 12(2), 257-285, 1988. DOI: 10.1207/s15516709cog1202_4
- [R23] K. Perkins, W. Adams, M. Dubson, N. Finkelstein, S. Reid, C. Wieman and R. LeMaster. "PhET: Interactive Simulations for Teaching and Learning Physics." The Physics Teacher 44, 18-23, 2006. DOI: 10.1119/1.2150754
- [R24] C. E. Wieman, W. K. Adams and K. K. Perkins. "PhET: Simulations That Enhance Learning." Science 322, 682-683, 2008. DOI: 10.1126/science.1161948
- [R25] P. V. Engelhardt and R. J. Beichner. "Students' understanding of direct current resistive electrical circuits." American Journal of Physics 72(1), 98-115, 2004. DOI: 10.1119/1.1614813
- [R26] C. W. Ho, A. E. Ruehli and P. A. Brennan. "The Modified Nodal Approach to Network Analysis." IEEE Transactions on Circuits and Systems 22(6), 504-509, 1975. DOI: 10.1109/TCS.1975.1084079

### Tools, specifications and guides

- [R27] Wokwi. avr8js repository and simulator library, v0.21.2. https://github.com/wokwi/avr8js
- [R28] Arduino. Arduino CLI documentation. https://arduino.github.io/arduino-cli/latest/
- [R29] Arduino. Uno R3 hardware documentation. https://docs.arduino.cc/hardware/uno-rev3/
- [R30] Microchip. ATmega328P datasheet, DS40002061B. https://ww1.microchip.com/downloads/en/DeviceDoc/ATmega328P-Data-Sheet-DS40002061B.pdf
- [R31] ngspice. Documentation and manual. https://ngspice.sourceforge.io/docs.html
- [R32] P. Falstad. Circuit Simulator Applet and CircuitJS1. https://www.falstad.com/circuit/ and https://github.com/pfalstad/circuitjs1
- [R33] Wokwi. Wokwi Elements web components. https://github.com/wokwi/wokwi-elements
- [R34] KiCad. Documentation and KiCad 9 CLI. https://docs.kicad.org/ and https://docs.kicad.org/9.0/en/cli/cli.html
- [R35] W3C. Web Content Accessibility Guidelines 2.2. https://www.w3.org/TR/WCAG22/
- [R36] tscircuit. Electronics as code with Circuit JSON. https://github.com/tscircuit/tscircuit

## Open questions and checks to run

1. Cross-check every DC result and every diode/LED branch against ngspice on fixed fixtures. Record absolute error in volts and milliamps.
2. Add SPICE transient and AC simulations only after the DC probe layer is stable. Define which results the UI labels as DC, transient or AC.
3. Evaluate Padstack with students using a pre/post concept check informed by DIRECT concepts and a short build-and-debug task.
4. Test the physical ESP32 bench probe for input protection, divider tolerance and ADC calibration. Do not publish a fault diagnosis without a measured calibration record.
5. Measure agent accuracy on a local set of buggy circuits and compile errors. Treat mistakes in voltage, current or pin claims as test failures.
6. Keep the licence boundary clear. Prior projects with no licence remain behavior references only; licensed libraries keep their notices.
