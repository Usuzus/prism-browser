#!/usr/bin/env python3
"""Run a resumable Firefox build slice and stop its process tree on timeout."""

from __future__ import annotations

import os
import signal
import subprocess
import sys
from pathlib import Path


def descendants(pid: int) -> list[int]:
    found: list[int] = []
    pending = [pid]
    while pending:
        parent = pending.pop()
        child_list = Path(f"/proc/{parent}/task/{parent}/children")
        try:
            children = [int(value) for value in child_list.read_text().split()]
        except (FileNotFoundError, ProcessLookupError, PermissionError):
            continue
        found.extend(children)
        pending.extend(children)
    return found


def signal_tree(pid: int, sig: signal.Signals) -> None:
    child_pids = descendants(pid)
    try:
        os.killpg(pid, sig)
    except ProcessLookupError:
        pass
    for child in reversed(child_pids):
        try:
            os.kill(child, sig)
        except ProcessLookupError:
            pass


def main() -> int:
    if len(sys.argv) != 2:
        print("Usage: build-chunk.py <build-completion-marker>", file=sys.stderr)
        return 2

    script_dir = Path(__file__).resolve().parent
    source = Path(os.environ.get("PRISM_FF_SRC", script_dir / "firefox-source"))
    if not source.is_absolute():
        source = Path.cwd() / source
    marker = Path(sys.argv[1])
    if not marker.is_absolute():
        marker = Path.cwd() / marker

    if marker.is_file():
        print("Firefox source build already completed.")
        return 0

    try:
        slice_seconds = int(os.environ.get("PRIZM_BUILD_SLICE_SECONDS", "2400"))
        grace_seconds = int(os.environ.get("PRIZM_BUILD_STOP_GRACE_SECONDS", "60"))
    except ValueError:
        print("Build slice and grace durations must be integers.", file=sys.stderr)
        return 2
    if slice_seconds < 1 or grace_seconds < 1:
        print("Build slice and grace durations must be positive.", file=sys.stderr)
        return 2

    try:
        process = subprocess.Popen(
            ["./mach", "build"],
            cwd=source,
            start_new_session=True,
        )
        try:
            return_code = process.wait(timeout=slice_seconds)
        except subprocess.TimeoutExpired:
            print("Compile time slice reached; stopping Firefox build processes cleanly.")
            signal_tree(process.pid, signal.SIGINT)
            try:
                process.wait(timeout=grace_seconds)
            except subprocess.TimeoutExpired:
                signal_tree(process.pid, signal.SIGKILL)
                process.wait()
            print("Build state is saved; the next workflow slice will resume it.")
            return 0
    except OSError as error:
        print(f"Could not run Firefox source build: {error}", file=sys.stderr)
        return 1

    if return_code != 0:
        print(f"Firefox source build failed with exit code {return_code}.", file=sys.stderr)
        return return_code if 0 < return_code < 126 else 1

    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.touch()
    print("Firefox source build completed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
