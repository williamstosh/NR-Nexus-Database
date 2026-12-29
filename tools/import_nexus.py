"""Project a local Nexus measurement onto public numeric fields. Never imports rules."""

import argparse
from pathlib import Path
import sys

from catalog import Invalid, canonical, check, digest, public, read_json, require


KINDS = ("motion-cold", "motion-warm", "native-sr", "present-nr", "layers", "camera",
         "display", "hud", "static", "turn", "performance-turn", "carrier")


def motion_pair(pair, arm):
    """Cross-check the two independent starts. A saved hint alone is insufficient."""
    cold, warm = pair["cold"], pair["warm"]
    require(cold["process"]["pid"] != warm["process"]["pid"]
            and cold["build"]["sha256"] == warm["build"]["sha256"]
            and cold["source_sha"] == warm["source_sha"]
            and cold["seed"] is None and cold["saved"] == warm["seed"] == warm["saved"],
            "not a matched restart pair")
    session = pair[arm]
    for run, expected_hint in ((cold, "engine"), (warm, "config")):
        start, proof = run["proof"]
        require(start["Event"] == "start" and proof["Event"] == "proven"
                and all(start[k] == proof[k] for k in ("StartQpc", "Layout", "Format", "Hint"))
                and proof["Hint"] == expected_hint and proof["ByMovers"] == "false"
                and proof["FlipKnown"] == "true" and int(proof["Pairs"]) > 0
                and run["process"]["pid"] == run["build"]["pid"],
                "missing independent motion verification")
        require(isinstance(run["saved"], str)
                and run["saved"].startswith(proof["Format"] + ":")
                and run["saved"].endswith(f"@screen2/{int(proof['Layout']):016x}"),
                "saved layout or format does not match proof")
    first, second = cold["proof"][1], warm["proof"][1]
    require(first["Turned"] == second["Turned"] and first["Best"] == second["Best"] == second["Expected"],
            "selected readings differ")
    proof = session["proof"][1]
    audit = session["last"]["dx11"]
    sweep = session["windows"]["sweep"]
    hardware = sweep["physical"]
    return {
        "motion_pairs": int(proof["Pairs"]), "motion_skipped": int(proof["Skipped"]),
        "motion_format": int(proof["Format"]), "motion_reading": int(proof["Best"]),
        "motion_deliveries": audit["audit"]["motion_deliveries"],
        "sr_attempts": audit["attempts"], "sr_commits": audit["commits"],
        "sweep_sr": sweep["sr"], "sweep_sr_real": sweep["sr_real"],
        "hardware_frames": hardware["n"], "display_fps": hardware["fps"],
        "median_ms": hardware["median"], "p95_ms": hardware["p95"], "p99_ms": hardware["p99"],
    }


def project(kind, raw):
    """Only these fixed keys and measured numbers can cross the private boundary."""
    if kind in ("motion-cold", "motion-warm"):
        return motion_pair(raw, kind.split("-")[1])
    if kind in ("native-sr", "present-nr"):
        require(raw["schema"] == "scene-feed-consumption/1" and len(raw["trials"]) == 1,
                "expected one consumption trial")
        windows = raw["trials"][0]["windows"]
        require([w["sample"] for w in windows] == ["01-static", "02-turn"], "unexpected windows")
        if kind == "native-sr":
            require(all(w["native_call"]["kind"] == "DLSS SR" for w in windows),
                    "missing native DLSS calls")
            return {"static_sr_successes": windows[0]["native_call"]["instance_success_delta"],
                    "turn_sr_successes": windows[1]["native_call"]["instance_success_delta"]}
        return {"static_nr": windows[0]["stages"]["Present"]["delta"],
                "turn_nr": windows[1]["stages"]["Present"]["delta"]}
    if kind == "camera":
        raw, = raw
        require(raw["independent"] is True, "expected independent camera replay")
        return {"capture_frames": raw["frames"], "history_matches": raw["history_matches"],
                "camera_pairs": raw["pairs_measured"], "camera_wins": raw["wins"],
                "camera_error_ratio": raw["ratio"], "phase_error_max_px": raw["phase_error_max"]}
    if kind == "layers":
        phases = {row["phase"]: row for row in raw["phases"]}
        result = {}
        for source, name in (("off", "off"), ("on", "on"), ("off-restored", "restored")):
            before, after = phases[source + "-before"], phases[source + "-after"]
            result[name + "_bindings"] = after["bindings"] - before["bindings"]
            result[name + "_nr"] = after["actual_nr"]["accepted"] - before["actual_nr"]["accepted"]
        return result
    if kind == "carrier":
        hardware = raw["delivery"]["physical"] if "delivery" in raw else raw["physical"]
        return {"hardware_base": hardware["hardware_base"], "hardware_generated": hardware["hardware_generated"],
                "hardware_unknown": hardware["hardware_unknown"], "display_fps": hardware["hardware_fps"]}
    if kind in ("display", "hud"):
        writer = raw["writer_display"] if kind == "display" else raw["physical_writer_display"]
        return {"display_pairs": writer["complete_2x"], "hardware_pairs": writer["complete_H"]}
    if kind in ("static", "turn", "performance-turn"):
        sample = raw["periods"][-1]
        require(sample["name"].endswith("-static" if kind == "static" else "-turn"),
                "unexpected final measurement window")
        power = sample["board"] if kind == "performance-turn" else sample
        result = {"sample_seconds": sample["seconds"], "base_fps": sample["base_cadence"]["fps"],
                  "content_fps": sample["content_cadence"]["fps"],
                  "content_p95_ms": sample["content_cadence"]["p95_ms"],
                  "power_w": power["power_w"]["mean"]}
        if kind != "performance-turn":
            result.update(project("display", raw["display"]))
        return result
    raise Invalid("unknown measurement kind")


def extract(kind, raw):
    metrics = project(kind, raw)
    require(all(type(n) in (int, float) and n >= 0 for n in metrics.values()), "invalid measurement")
    public(metrics)
    # Fingerprint only the public projection. Do not export identifiers or hash private logs.
    key = "nexus-" + kind + "-" + digest(metrics)[:24]
    return {"evidence_ids": [key], "metrics": metrics}


def verify(kind, raw, report):
    projected = extract(kind, raw)
    check(report, "report")
    require(projected["evidence_ids"][0] in report["evidence_ids"]
            and projected["metrics"].items() <= report["metrics"].items(),
            "measurement differs from the report")
    if kind in ("motion-cold", "motion-warm"):
        settings = report["settings"]
        expected = f"{projected['metrics']['motion_format']}:{settings['reading']}@screen2/{settings['layout']}"
        require(raw["cold"]["saved"] == expected, "reading differs from the report")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("kind", choices=KINDS)
    cli.add_argument("input", type=Path)
    cli.add_argument("--check-report", type=Path,
                     help="verify this projection against a reviewed public report")
    args = cli.parse_args()
    try:
        raw = read_json(args.input)
        if args.check_report:
            verify(args.kind, raw, read_json(args.check_report))
        else:
            sys.stdout.buffer.write(canonical(extract(args.kind, raw)))
    except (OSError, ValueError, TypeError, LookupError, OverflowError):
        cli.error("input is incomplete, invalid or does not match the report")


if __name__ == "__main__":
    main()
