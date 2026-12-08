"""Harnesses that are planned but not implemented: visible in the UI, not selectable.

Each becomes its own module (like claude.py) when it is implemented; the launch flags,
history location and instruction files must be checked against its current docs first.
"""
from .base import Harness


def _planned(id_, label, provider, binary=""):
    return type(id_.title(), (Harness,), {
        "id": id_, "label": label, "provider": provider, "icon": f"{id_}.svg",
        "binary": binary, "status": "planned"})()


PLANNED = [
]
