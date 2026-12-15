"""Value masking for the shareable dry-run report.

A shape keeps structure (digit counts, punctuation, operational vocabulary, US state
codes) and hides content: every other word becomes ``Xx`` / ``X`` / ``x``, so names,
companies, addresses and amounts never leave the owner's computer.
"""

from __future__ import annotations

import re

from .normalize import STATES

VOCABULARY = frozenset(
    """
    pu del ftl ltl ptl partial spot spots sp pallet pallets plt plts pll skid skids ft feet
    rdy ready out set trip delivered pod no yet late eta cancel canceled cancelled cxl by br
    broker till til until before after from fcfs am pm a p appt stacked stack on the way lbs
    lb k kg of avail available empty trailer drop hook swap shuttle maint maintenance service
    repair tire wash move yard lmbrd lombard egv total sum rate booked receiver tracking time
    date new original city state type expected weight exp s and or to at in tbd na n
    mon tue tues wed thu thur thurs fri sat sun monday tuesday wednesday thursday friday
    saturday sunday jan feb mar apr may jun jul aug sep sept oct nov dec january february
    march april june july august september october november december
    if sumif sumifs vlookup xlookup index match iferror
    """.split()
)
MAX_SHAPE = 48
_TOKENS = re.compile(r"[A-Za-z]+|\d+|\s+|[^\sA-Za-z\d]")


def shape(value: object) -> str:
    text = "" if value is None else str(value)
    out: list[str] = []
    for token in _TOKENS.findall(text):
        if token.isspace():
            if out and out[-1] != " ":
                out.append(" ")
        elif token.isdigit():
            out.append("9" * len(token) if len(token) <= 8 else f"9{{{len(token)}}}")
        elif token.isalpha():
            if token.lower() in VOCABULARY or (len(token) == 2 and token in STATES):
                out.append(token)
            elif token.isupper() and len(token) > 1:
                out.append("X")
            elif token[0].isupper():
                out.append("Xx")
            else:
                out.append("x")
        else:
            out.append(token)
    result = "".join(out).strip()
    return result if len(result) <= MAX_SHAPE else result[: MAX_SHAPE - 1] + "…"


def formula_shape(formula: str) -> str:
    without_strings = re.sub(r'"[^"]*"', '"…"', formula)
    masked = re.sub(r"'[^']*'!", "'…'!", without_strings)

    def word(match: re.Match[str]) -> str:
        token = match.group(0)
        following = masked[match.end() : match.end() + 1]
        if following == "(" or (token.isupper() and len(token) <= 3):
            return token
        return "x"

    masked = re.sub(r"[A-Za-z_][A-Za-z_.]*", word, masked)
    masked = re.sub(r"\d+", lambda m: "9" * len(m.group(0)), masked)
    return "=" + masked[:MAX_SHAPE]
