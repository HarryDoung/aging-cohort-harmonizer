"""Measure local harmonization wall time and peak working set on Windows."""

from __future__ import annotations

import argparse
import ctypes
import time
from ctypes import wintypes
from pathlib import Path

from aging_cohort_harmonizer.config import load_config
from aging_cohort_harmonizer.mapping import harmonize


def select_cohorts(config: dict, cohort: str | None) -> dict:
    """Return a config restricted to one cohort when requested."""
    if cohort is None:
        return config
    if cohort not in config["cohorts"]:
        available = ", ".join(sorted(config["cohorts"]))
        raise ValueError(f"Unknown cohort {cohort!r}. Configured cohorts: {available}")
    selected = dict(config)
    selected["cohorts"] = {cohort: config["cohorts"][cohort]}
    return selected


class ProcessMemoryCounters(ctypes.Structure):
    """Subset-compatible Windows PROCESS_MEMORY_COUNTERS structure."""

    _fields_ = [
        ("cb", wintypes.DWORD),
        ("PageFaultCount", wintypes.DWORD),
        ("PeakWorkingSetSize", ctypes.c_size_t),
        ("WorkingSetSize", ctypes.c_size_t),
        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
        ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
        ("PagefileUsage", ctypes.c_size_t),
        ("PeakPagefileUsage", ctypes.c_size_t),
    ]


def peak_working_set_mib() -> float:
    """Return this process's peak resident working set in MiB."""
    counters = ProcessMemoryCounters()
    counters.cb = ctypes.sizeof(counters)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    psapi = ctypes.WinDLL("psapi", use_last_error=True)
    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    get_memory_info = psapi.GetProcessMemoryInfo
    get_memory_info.argtypes = [
        wintypes.HANDLE,
        ctypes.POINTER(ProcessMemoryCounters),
        wintypes.DWORD,
    ]
    get_memory_info.restype = wintypes.BOOL
    process = kernel32.GetCurrentProcess()
    success = get_memory_info(process, ctypes.byref(counters), counters.cb)
    if not success:
        raise ctypes.WinError(ctypes.get_last_error())
    return counters.PeakWorkingSetSize / (1024 * 1024)


def main() -> None:
    """Run a local profile and write metadata-only timing results."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--mapping", type=Path, required=True)
    parser.add_argument("--profile", required=True)
    parser.add_argument("--cohort", help="Measure one configured cohort only")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    config = load_config(args.config, mapping_path=args.mapping, profile=args.profile)
    config = select_cohorts(config, args.cohort)
    cohort_names = ", ".join(config["cohorts"])
    started = time.perf_counter()
    harmonize(config)
    elapsed = time.perf_counter() - started
    memory = peak_working_set_mib()

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        "# Local harmonization performance\n\n"
        f"- Profile: `{args.profile}`\n"
        f"- Wall time: {elapsed:.2f} seconds\n"
        f"- Peak working set: {memory:.1f} MiB\n"
        f"- Scope: one local process; configured cohorts: {cohort_names}.\n",
        encoding="utf-8",
    )
    print(f"Wall time: {elapsed:.2f} seconds")
    print(f"Peak working set: {memory:.1f} MiB")


if __name__ == "__main__":
    main()
