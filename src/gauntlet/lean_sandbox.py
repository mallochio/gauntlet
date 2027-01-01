"""Run Lean builds, exports and the comparator inside bubblewrap."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

from gauntlet.proof_outcome import ProofOutcome

_LEAN_BUILTIN_TARGETS = ("Quot", "Quot.mk", "Quot.lift", "Quot.ind")
_LEAN_LEGAL_AXIOMS = ("propext", "Quot.sound", "Classical.choice")
_LEAN_PRIMITIVE_TARGETS = (
    "Nat.add",
    "Nat.sub",
    "Nat.mul",
    "Nat.pow",
    "Nat.gcd",
    "Nat.div",
    "Nat.mod",
    "Nat.beq",
    "Nat.ble",
    "Nat.land",
    "Nat.lor",
    "Nat.xor",
    "Nat.shiftLeft",
    "Nat.shiftRight",
    "String.ofList",
    "Char.ofNat",
    "List",
    "eagerReduce",
    "Nat",
    "String",
    "String.mk",
    "Char",
    "optParam",
    "autoParam",
    "semiOutParam",
    "outParam",
)


def _export_targets(theorem: str) -> tuple[str, ...]:
    """List the theorem, permitted axioms and kernel constants Lake's comparator exports."""
    return _LEAN_BUILTIN_TARGETS + (theorem,) + _LEAN_LEGAL_AXIOMS + _LEAN_PRIMITIVE_TARGETS


def _hide_args() -> list[str]:
    """Start from a read-only root and hide home, temporary and volatile directories."""
    return [
        "--ro-bind",
        "/",
        "/",
        "--tmpfs",
        "/home",
        "--tmpfs",
        "/root",
        "--tmpfs",
        "/run/user",
        "--tmpfs",
        "/tmp",
        "--dir",
        "/tmp/home",
        "--dev",
        "/dev",
        "--proc",
        "/proc",
        "--clearenv",
        "--tmpfs",
        "/run",
        "--tmpfs",
        "/var",
    ]


def _sandbox_args(sandbox: Path, folder: Path, build: Path, tools: Path, *, writable_build: bool) -> list[str]:
    """Mount the host read-only, expose the workspace and make only the build directory writable."""
    args = [str(sandbox), *_hide_args()]
    args += ["--ro-bind", str(folder), str(folder), "--ro-bind", str(tools.parent), str(tools.parent)]
    if writable_build:
        args += ["--bind", str(build), str(build)]
    return args


def _env_args(folder: Path, lean_path: str, tools: Path, command: list[str]) -> list[str]:
    """Set the sandbox environment and run one command in the workspace."""
    return [
        "--setenv",
        "PATH",
        f"{tools}:{os.defpath}",
        "--setenv",
        "LEAN_PATH",
        lean_path,
        "--setenv",
        "HOME",
        "/tmp/home",
        "--unshare-all",
        "--die-with-parent",
        "--new-session",
        "--chdir",
        str(folder),
        "--",
        *command,
    ]


def _run_sandbox(
    sandbox: Path,
    folder: Path,
    build: Path,
    lean_path: str,
    tools: Path,
    command: list[str],
    *,
    writable_build: bool,
    timeout: float,
) -> subprocess.CompletedProcess[bytes]:
    """Run one Lean or export command under bubblewrap."""
    args = _sandbox_args(sandbox, folder, build, tools, writable_build=writable_build)
    args += _env_args(folder, lean_path, tools, command)
    return subprocess.run(args, stdin=subprocess.DEVNULL, capture_output=True, timeout=timeout)


def lean_path(build: Path, packages: list[Path], toolchain: Path) -> str:
    """Put the new build directory first, then each prebuilt package and the toolchain."""
    parts = [str(build)]
    parts.extend(str(package / ".lake" / "build" / "lib" / "lean") for package in packages)
    parts.append(str(toolchain / "lib" / "lean"))
    return ":".join(parts)


def build_module(
    sandbox: Path,
    folder: Path,
    build: Path,
    lean_path: str,
    tools: Path,
    source: Path,
    module: str,
    timeout: float,
) -> subprocess.CompletedProcess[bytes]:
    """Compile one Lean module into the writable build directory."""
    output = build / Path(*module.split(".")).with_suffix(".olean")
    output.parent.mkdir(parents=True, exist_ok=True)
    command = [str(tools / "lean"), str(source), "-o", str(output), "-i", str(output.with_suffix(".ilean"))]
    return _run_sandbox(sandbox, folder, build, lean_path, tools, command, writable_build=True, timeout=timeout)


def export_module(
    sandbox: Path,
    folder: Path,
    build: Path,
    lean_path: str,
    tools: Path,
    module: str,
    timeout: float,
) -> bytes | None:
    """Export the theorem and the comparator's fixed target list from a built module."""
    command = [str(tools / "leanexport"), module, "--", *_export_targets("gauntlet_target")]
    run = _run_sandbox(sandbox, folder, build, lean_path, tools, command, writable_build=False, timeout=timeout)
    return run.stdout if run.returncode == 0 else None


def compare(sandbox: Path, folder: Path, tools: Path, timeout: float) -> tuple[ProofOutcome, str]:
    """Run Lake's comparator over the two exports, its exit code and its rejection reason."""
    run = subprocess.run(
        [
            tools / "lake",
            "comparator",
            "--challenge-from-export",
            str(folder / "GauntletChallenge.export"),
            "--solution-from-export",
            str(folder / "GauntletSolution.export"),
        ],
        cwd=folder,
        env={"PATH": f"{tools}:{os.defpath}", "HOME": str(folder), "COMPARATOR_BWRAP": str(sandbox)},
        stdin=subprocess.DEVNULL,
        capture_output=True,
        timeout=timeout,
    )
    if run.returncode == 0 and run.stdout.endswith(b"Your solution is okay!\n"):
        return ProofOutcome.LEAN_CHECKED, ""
    lines = [line.strip() for line in run.stderr.decode(errors="replace").splitlines() if line.strip()]
    reason = next((line for line in reversed(lines) if line.startswith("error:")), lines[-1] if lines else "")
    return (ProofOutcome.REJECTED if run.returncode == 1 else ProofOutcome.ERROR), reason
