"""Parsers for osu!mania (.osz/.osu) and Malody (.mcz/.mc) 4K charts."""

from __future__ import annotations

from .archive import extract_chart_and_assets, inspect_archive, load_chart_from_archive
from .mc_parser import parse_mc_bytes, parse_mc_dict
from .osu_parser import parse_osu_bytes, parse_osu_text

__all__ = [
    "extract_chart_and_assets",
    "inspect_archive",
    "load_chart_from_archive",
    "parse_mc_bytes",
    "parse_mc_dict",
    "parse_osu_bytes",
    "parse_osu_text",
]
