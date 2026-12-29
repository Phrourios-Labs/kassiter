# Security policy

## Report a vulnerability

Use GitHub private vulnerability reporting: open the repository's Security tab and choose
"Report a vulnerability". If you cannot use GitHub, email
[security@phrourios.com](mailto:security@phrourios.com) with "Kassiter security" in the subject.
Do not open a public issue.

Include the commit or version, the steps to reproduce, and the impact you expect. The latest
commit on `main` is the supported version until the first tagged release.

## What Kassiter protects, and what it does not

- **There is no login.** Anyone who can reach the port can read and change every project. Kassiter
  binds loopback and refuses another address unless you override it. If you publish it, use a
  private network with its own access control, such as a tailnet. Do not put it on the internet.
- **Other websites are refused.** The server answers only to loopback names and to the names in
  `KASSITER_ALLOWED_HOSTS`, and refuses browser requests from another origin. A way around either
  check is a vulnerability.
- **Sketches are compiled, not run, on the server.** `arduino-cli` runs as your user. Compile only
  sketches you would compile in the Arduino IDE.
- **Imported archives and casings are untrusted input.** A path escape, an unbounded read or a
  crash from an import is a vulnerability.
- **Model output is a proposal.** The agent cannot change a circuit until you press Apply.

A wrong circuit, board or casing result is a bug, not a vulnerability, but it can still damage
hardware. Report it as a public issue.
