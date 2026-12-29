"""Retain local titles and format whole-second chapter markers for review."""

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path


def seconds(value):
    if not re.fullmatch(r"(?:[0-9]+:[0-5][0-9]|[0-5]?[0-9]):[0-5][0-9]", value):
        raise ValueError(f"expected m:ss or h:mm:ss, received {value!r}")
    ticks = 0
    for component in value.split(":"):
        ticks = ticks * 60 + int(component)
    if ticks > 2**63 - 1:
        raise ValueError("timestamp exceeds i64")
    return ticks


def stamp(ticks):
    hours, rem = divmod(ticks, 3600)
    minutes, secs = divmod(rem, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes}:{secs:02d}"


def retime(args, lines):
    markers = []
    for line in lines:
        if not line.strip():
            continue
        fields = line.strip().split(maxsplit=1)
        if len(fields) != 2:
            raise ValueError("expected timestamp and chapter title")
        token, title = fields
        if token.startswith("(") and token.endswith(")"):
            token = token[1:-1]
        markers.append((seconds(token), title))
    plan = {
        "duration": seconds(args.duration),
        "chapters": [point for point, _ in markers],
        "cuts": [{"start": seconds(a), "end": seconds(b)} for a, b in args.cut],
        "inserts": [{"at": seconds(a), "length": seconds(b)} for a, b in args.insert],
    }
    result = subprocess.run(
        [Path(__file__).resolve().with_name("chapters")],
        input=json.dumps(plan),
        text=True,
        capture_output=True,
        check=True,
        timeout=10,
    )
    header, *rows = result.stdout.splitlines()
    if not re.fullmatch(r"duration [1-9][0-9]*", header):
        raise ValueError("invalid timeline or unexpected output")
    duration = int(header.split()[1])
    output = []
    previous = -1
    for (point, title), row in zip(markers, rows, strict=True):
        if row == f"removed {point}":
            raise ValueError(f"chapter at {stamp(point)} removed, review required")
        kind, source, destination = row.split()
        mapped = int(destination)
        if (kind, source) != (
            "chapter",
            str(point),
        ) or not previous < mapped < duration:
            raise ValueError("unexpected chapter mapping")
        previous = mapped
        output.append(f"{stamp(mapped)} {title}")
    return "\n".join(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--duration", required=True)
    parser.add_argument(
        "--insert", nargs=2, action="append", default=[], metavar=("AT", "LENGTH")
    )
    parser.add_argument(
        "--cut", nargs=2, action="append", default=[], metavar=("START", "END")
    )
    try:
        print(retime(parser.parse_args(), sys.stdin))
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        parser.error(str(exc))
