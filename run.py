"""Guided terminal entry point.

    py -3.15 run.py
    py -3.15 run.py --dry-run     # print the commands, don't run them

Asks for the video, the script text, the audio range and the output name,
then runs make_subs.py and offers the standard checks. Every existing script
still works on its own.
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
from pathlib import Path

from make_subs import resolve_out_base

SCRIPT_DIR = Path(__file__).resolve().parent
ROOT = SCRIPT_DIR.parent

MEDIA_EXT = {".mp4", ".mov", ".mkv", ".avi", ".m4v", ".webm", ".wav", ".mp3", ".flac"}
TC_IN_NAME = re.compile(r"(\d{2})(\d{2})(\d{2})\s+al\s+(\d{2})(\d{2})(\d{2})", re.I)


def ask(prompt: str) -> str:
    try:
        return input(prompt).strip()
    except EOFError:
        print("\nNo input available — run this in a terminal.", file=sys.stderr)
        raise SystemExit(1)


def rel(p: Path) -> str:
    return os.path.relpath(p, SCRIPT_DIR)


def py_label() -> str:
    """How to spell the current interpreter in an echoed command."""
    try:
        return rel(Path(sys.executable).resolve())
    except ValueError:
        return "py -3.15"


def shown(p: Path) -> str:
    try:
        return str(p.relative_to(ROOT))
    except ValueError:
        return str(p)


def scan(root: Path, suffixes: set[str]) -> list[Path]:
    if not root.is_dir():
        return []
    return sorted(
        (p for p in root.iterdir() if p.is_file() and p.suffix.lower() in suffixes),
        key=lambda p: p.name.lower(),
    )


def choose(label: str, candidates: list[Path]) -> Path:
    print(f"\n{label}:")
    for i, p in enumerate(candidates, 1):
        print(f"  {i}) {shown(p)}")
    while True:
        raw = ask("Pick [1] (or type a path): ")
        if not raw and candidates:
            return candidates[0]
        if raw.isdigit() and candidates and 1 <= int(raw) <= len(candidates):
            return candidates[int(raw) - 1]
        p = Path(raw).expanduser()
        if not p.is_absolute():
            p = (Path.cwd() / p).resolve()
        if p.is_file():
            return p
        print(f"  Not a file: {p}")


def norm_tc(value: str) -> str | None:
    v = value.strip().replace(" ", "")
    if re.fullmatch(r"\d{6}", v):
        v = f"{v[:2]}:{v[2:4]}:{v[4:]}"
    if re.fullmatch(r"\d{1,2}:\d{2}:\d{2}", v):
        m, s, f = (int(x) for x in v.split(":"))
        if s < 60 and f < 60:
            return f"{m:02d}:{s:02d}:{f:02d}"
    return None


def ask_range(text: Path) -> tuple[str, str]:
    m = TC_IN_NAME.search(text.stem)
    derived = (f"{m[1]}:{m[2]}:{m[3]}", f"{m[4]}:{m[5]}:{m[6]}") if m else None
    start = end = ""
    if derived:
        print(f"\nRange from filename: {derived[0]} → {derived[1]}")
        raw = ask("Enter to accept, or 'START END': ")
        if not raw:
            return derived
        parts = raw.split()
        if len(parts) == 1:
            parts.append(derived[1])
    else:
        print("\nNo 'MMSSFF al MMSSFF' in the filename.")
        parts = ask("Start and end (MM:SS:FF MM:SS:FF): ").split()
    while len(parts) != 2 or not (norm_tc(parts[0]) and norm_tc(parts[1])):
        print("  Use MM:SS:FF at 25 fps, e.g. 10:37:15 11:43:02")
        parts = ask("Start and end: ").split()
    start, end = norm_tc(parts[0]), norm_tc(parts[1])
    return start, end


def default_name(text: Path) -> str:
    stem = re.sub(r"\([^)]*\)", "", text.stem)
    return re.sub(r"[^a-z0-9]+", "", stem.lower()) or "cut"


def ask_width() -> float:
    raw = ask("\nWidth [850]: ")
    if not raw:
        return 850.0
    try:
        return float(raw)
    except ValueError:
        print("  Number expected; using 850.")
        return 850.0


def run(cmd: list[str], display: str, dry: bool) -> int:
    print(f"\n> {display}", flush=True)
    if dry:
        return 0
    return subprocess.call(cmd, cwd=SCRIPT_DIR)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "--dry-run", action="store_true", help="print commands without running them"
    )
    dry = ap.parse_args().dry_run

    print("premiere-kinetic-subs — guided run")
    print("=" * 34)
    media = choose("Video / audio", scan(ROOT, MEDIA_EXT))
    text = choose("Script text", scan(ROOT, {".txt"}))
    start, end = ask_range(text)
    name = ask(f"\nOutput name [{default_name(text)}]: ") or default_name(text)
    width = ask_width()

    out_base = resolve_out_base(name)
    out_abs = (SCRIPT_DIR / out_base).resolve()
    width_arg = f"{width:g}"

    media_d, text_d, out_d = rel(media), rel(text), rel(out_abs)
    py = py_label()
    rc = run(
        [
            sys.executable,
            str(SCRIPT_DIR / "make_subs.py"),
            "--media",
            str(media),
            "--text",
            str(text),
            "--start",
            start,
            "--end",
            end,
            "--out",
            str(out_base),
            "--model",
            "small",
            "--max-width",
            width_arg,
        ],
        f'{py} make_subs.py --media "{media_d}" --text "{text_d}" '
        f'--start {start} --end {end} --out "{out_d}" '
        f"--model small --max-width {width_arg}",
        dry,
    )
    if rc:
        print(f"\nmake_subs.py exited {rc} — skipping verification.", file=sys.stderr)
        raise SystemExit(rc)

    if ask("\nVerify? [Y/n] ").lower() not in ("", "y", "yes"):
        return

    js, srt = out_base.with_suffix(".json"), out_base.with_suffix(".srt")
    checks = [
        ([sys.executable, "review.py", str(js)], f"{py} review.py {rel(js)}"),
        ([sys.executable, "check_srt.py", str(srt)], f"{py} check_srt.py {rel(srt)}"),
        (
            [
                sys.executable,
                "verify.py",
                str(srt),
                "--media",
                str(media),
                "--start",
                start,
                "--end",
                end,
            ],
            f'{py} verify.py {rel(srt)} --media "{media_d}" '
            f"--start {start} --end {end}",
        ),
        ([sys.executable, "stats.py", str(js)], f"{py} stats.py {rel(js)}"),
    ]
    failed = [display for cmd, display in checks if run(cmd, display, dry)]
    if failed:
        print(f"\n{len(failed)} verification step(s) failed.", file=sys.stderr)
        raise SystemExit(1)
    print("\nDone. Import the SRT in Premiere at the timecode printed above.")


if __name__ == "__main__":
    main()
