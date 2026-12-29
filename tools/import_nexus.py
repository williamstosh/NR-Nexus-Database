"""Project a local Nexus measurement onto public numeric fields. Never imports rules."""

import argparse
from collections import Counter
from math import isfinite
from pathlib import Path
import re
import sys

from catalog import Invalid, canonical, check, digest, public, read_json, require


KINDS = ("motion-cold", "motion-warm", "native-sr", "present-nr", "layers", "camera",
         "display", "hud", "static", "turn", "performance-turn", "carrier", "scene-feed-cost")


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


def pacing(period):
    """H-only runs may be measurable even when the whole period has a mixed display clock."""
    source = period.get("source") or {}
    display = period.get("display") or {}
    receipts = display.get("receipts") or {}
    require(all(k in ("HB", "HG", "HR", "HU", "OB", "OG", "OR", "OU")
                and type(n) is int and n >= 0 for k, n in receipts.items()), "invalid display receipts")
    hardware = sum(n for k, n in receipts.items() if k.startswith("H"))
    os_only = sum(n for k, n in receipts.items() if k.startswith("O"))
    total = hardware + os_only
    complete = display.get("complete")
    require(complete is None or type(complete) is bool, "invalid coverage flag")
    require(not complete or hardware and not os_only and not display.get("reason"), "inconsistent hardware coverage")
    result = {"base_frames": source.get("frames"), "hardware_receipts": hardware if total else None,
              "os_only_receipts": os_only if total else None,
              "hardware_unknown_receipts": receipts.get("HU", 0) if total else None,
              "os_only_unknown_receipts": receipts.get("OU", 0) if total else None,
              "hardware_receipt_fraction": hardware / total if total else None,
              "hardware_complete": int(complete) if complete is not None else None,
              "mixed_clocks": int(hardware > 0 and os_only > 0) if total else None}
    hardware_run = display.get("hardware_content") if hardware and not display.get("reason") else None
    # The U role is unknown. An HU receipt is not evidence of an application frame.
    for prefix, sample in (("base_", source.get("cadence")), ("hardware_run_", hardware_run),
                           ("", hardware_run if complete else None)):
        stats = sample if sample and not sample.get("reason") else {}
        if prefix:
            result[prefix + "intervals"] = stats.get("n")
        result[prefix + "fps" if prefix else "display_fps"] = stats.get("fps")
        for key in ("p99_ms", "p999_ms", "stutters", "stutter_ms", "excess_ms"):
            result[prefix + key] = stats.get(key)
    for key in ("cpu_elapsed", "owner_elapsed", "gpu_copy"):
        if measured := source.get(key):
            for stat in ("n", "p99_ms", "p999_ms"):
                result["base_" + key + "_" + stat] = measured.get(stat)
    perf = period.get("performance") or {}
    if cpu := perf.get("cpu_percent_one_logical"):
        result["cpu_percent_one_logical"] = cpu.get("mean")
    if power := (perf.get("board") or {}).get("power_w"):
        result["power_w"] = power.get("mean")
    return result


def consumption(period):
    """Use the already deduplicated consumer streams, never discovery counters or hint events."""
    result = Counter()
    streams = period.get("consumer_streams") or []
    recorded = Counter()
    for stream in streams:
        name = stream["consumer"]
        if name not in ("nr", "sr", "fg"):
            continue
        frames = stream["frames"]
        require(type(frames) is int and frames > 0, "invalid consumer frame count")
        recorded[name, stream["motion"], stream["depth"]] += frames
        seen = set()
        for rule in stream.get("rules") or []:
            binding = rule.get("binding")
            if binding not in ("motion", "depth", "decode", "object_input"):
                continue
            field = "depth" if binding == "depth" else "motion"
            source = "reconstructed" if binding == "object_input" else "discovered"
            if (rule.get("field") != field or stream[field] != source
                    or rule.get("source") not in ("local", "shared", "combined")
                    or type(rule.get("direct")) is not bool or not isinstance(rule.get("method"), str)
                    or not rule["method"].strip()
                    or not re.fullmatch("[0-9a-f]{16}", rule.get("layout") or "") or int(rule["layout"], 16) == 0):
                continue
            require(binding not in seen, "ambiguous consumer binding")
            seen.add(binding)
            result[f"{name}_{binding}_binding_frames"] += frames
            result[f"{name}_{binding}_direct"] += frames if rule["direct"] else 0
    totals = {}
    for key, count in (period.get("consumers") or {}).items():
        name, motion, depth = key.split("/")
        if name in ("nr", "sr", "fg"):
            require(type(count) is int and count >= 0, "invalid consumer receipt count")
            totals[name, motion, depth] = count
    require(not recorded or not totals or recorded == totals, "consumer receipt totals differ")
    for (name, motion, depth), frames in (recorded or totals).items():
        result[name + "_frames"] += frames
        for role, signal in (("motion", motion), ("depth", depth)):
            if signal not in ("game", "native", "discovered", "reconstructed", "nvof", "amd",
                              "estimated", "plane", "none", "mixed"):
                signal = "other"
            result[f"{name}_{role}_{signal}"] += frames
        for binding in ("motion", "depth", "decode"):
            result.setdefault(f"{name}_{binding}_direct", None)
    return dict(result)


def observer_cost(period):
    """Retain the scope of counter deltas. Sampled CPU stages can overlap."""
    result = {}
    dev = period.get("dev")
    if dev:
        require(dev.get("scope") in ("inside_window", "bracketing_reads"), "unknown observer scope")
        prefix = "bracket_" if dev["scope"] == "bracketing_reads" else ""
        result[prefix + "dev_reads"] = dev["reads"]
        for group, label, keys in (
                ("taa_delta", "dx11_", ("matches", "decoded", "attempts", "commits", "failed")),
                ("audit_delta", "audit_", ("observations", "depth_frames", "motion_checks", "motion_receipts",
                                           "motion_deliveries", "motion_losses", "watch_windows")),
                ("cpu_us", "dx11_", ("decode", "gate", "evaluate", "write"))):
            if values := dev.get(group):
                for key in keys:
                    metric = key + "_cpu_us" if group == "cpu_us" else key
                    result[prefix + label + metric] = values.get(key)
        constants = dev.get("constants") or {}
        for stage in ("capture_scan", "constant_read", "observer", "unmap"):
            if values := constants.get("stages", {}).get(stage):
                for key in ("calls", "samples", "sampled_us", "mean_sample_us", "new_peak_us"):
                    result[prefix + stage + "_" + key] = values.get(key)
    cameras = period.get("cameras") or []
    if cameras:
        result["camera_observers"] = len(cameras)
    # Two observers may cover the same frames. No unique total can be inferred.
    if len(cameras) == 1:
        for key, metric in (("windows", "windows"), ("WindowFrames", "frames"), ("GpuCopies", "gpu_copies"),
                            ("GpuBytes", "gpu_bytes"), ("MappedResources", "mapped_resources"),
                            ("Skipped", "skipped"), ("Recoveries", "recoveries")):
            result["camera_" + metric] = cameras[0].get(key)
    return result


def scene_cost(raw, period):
    require(isinstance(raw, dict) and raw.get("schema") == "scene-feed-cost/1"
            and isinstance(period, str) and period and period in raw.get("periods", {}),
            "expected a named Scene Feed cost period")
    sample = raw["periods"][period]
    window = sample["window"]
    require(window["name"] == period and window["start"] < window["end"]
            and sample["seconds"] > 0 and raw["threshold_ms"] > 0, "invalid measurement period")
    result = {"sample_seconds": sample["seconds"], "stutter_threshold_ms": raw["threshold_ms"]}
    result.update(pacing(sample))
    result.update(consumption(sample))
    result.update(observer_cost(sample))
    # A learning interval may cross a period boundary or overlap a second
    # observation. Count complete proofs and retain the longest elapsed time.
    proofs = [d for d in (raw.get("learning") or {}).get("outcomes", [])
              if d.get("event") == "proven" and d.get("independently_proven") is True
              and window["start"] <= d["start"] <= d["end"] < window["end"]]
    if proofs:
        scored = [d["mismatch"] for d in proofs if type(d.get("mismatch")) is bool]
        result.update(motion_proofs=len(proofs), motion_proof_max_ms=max(d["elapsed_ms"] for d in proofs),
                      motion_prediction_checks=len(scored), motion_prediction_mismatches=sum(scored) if scored else None)
    require(any(v is not None for k, v in result.items() if k not in ("sample_seconds", "stutter_threshold_ms")),
            "period contains no measurements")
    return result


def project(kind, raw, period=None):
    """Only these fixed keys and measured numbers can cross the private boundary."""
    if kind == "scene-feed-cost":
        return scene_cost(raw, period)
    require(period is None, "period only applies to Scene Feed cost measurements")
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


def extract(kind, raw, period=None):
    metrics = project(kind, raw, period)
    require(all((kind == "scene-feed-cost" and n is None) or
                (type(n) in (int, float) and isfinite(n) and n >= 0) for n in metrics.values()), "invalid measurement")
    public(metrics)
    # Fingerprint only the public projection. Do not export identifiers or hash private logs.
    key = "nexus-" + kind + "-" + digest(metrics)[:24]
    return {"evidence_ids": [key], "metrics": metrics}


def verify(kind, raw, report, period=None):
    projected = extract(kind, raw, period)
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
    cli.add_argument("--period", help="Exact period name for a scene-feed-cost/1 measurement")
    cli.add_argument("--check-report", type=Path,
                     help="verify this projection against a reviewed public report")
    args = cli.parse_args()
    try:
        raw = read_json(args.input)
        if args.check_report:
            verify(args.kind, raw, read_json(args.check_report), args.period)
        else:
            sys.stdout.buffer.write(canonical(extract(args.kind, raw, args.period)))
    except (OSError, ValueError, TypeError, LookupError, OverflowError, AttributeError):
        cli.error("input is incomplete, invalid or does not match the report")


if __name__ == "__main__":
    main()
