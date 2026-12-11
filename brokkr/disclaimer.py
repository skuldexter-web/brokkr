"""One-time authorised-use agreement (GUI and CLI share the text and the record)."""

from __future__ import annotations

import getpass
import sys
import time

from .config import Config

CONSENT_VERSION = 1

TITLE = "Authorised use only"

TEXT = """Brokkr indexes, installs and launches offensive security tools.

Use them ONLY against systems, networks, applications, radio spectrum and devices that you own, or that you have explicit written permission to test (a signed scope / rules of engagement).

Unauthorised access, interception, deauthentication or jamming is a crime in most countries (for example NL Wetboek van Strafrecht art. 138ab, the UK Computer Misuse Act, the US CFAA). Transmitting on radio frequencies may need a licence.

Tools come from Kali's repositories or straight from their upstream projects. SK7LD does not audit third-party code: review it before you run it.

You alone are responsible for how you use them."""


def needs_consent(cfg: Config) -> bool:
    rec = cfg.get("consent")
    return not (isinstance(rec, dict) and rec.get("version", 0) >= CONSENT_VERSION)


def record_consent(cfg: Config, via: str) -> None:
    try:
        user = getpass.getuser()
    except Exception:
        user = "unknown"
    cfg.set("consent", {"version": CONSENT_VERSION, "accepted_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
                        "user": user, "via": via})


def cli_consent(cfg: Config) -> bool:
    """Ask on the terminal. Returns True when accepted (now or earlier)."""
    if not needs_consent(cfg):
        return True
    if not sys.stdin.isatty():
        print("Brokkr: the one-time authorised-use agreement has not been accepted yet.\n"
              "Run `brokkr` once in an interactive terminal (or start the desktop app) to accept it.",
              file=sys.stderr)
        return False
    bar = "=" * 64
    print(f"\n{bar}\n  BROKKR :: {TITLE.upper()}\n{bar}\n")
    print(TEXT)
    print(f"\n{bar}")
    try:
        answer = input("Type 'I AGREE' to continue: ").strip().lower()
    except (EOFError, KeyboardInterrupt):
        print()
        return False
    if answer in ("i agree", "iagree"):
        record_consent(cfg, "cli")
        return True
    print("Not accepted - Brokkr will not run.")
    return False
