"""Optional, offline motion audit outcomes. An index is not an executable reading."""
from __future__ import annotations

from copy import deepcopy
import re

import catalog as db
import import_nexus


def observations(report, sample, period, learning=None):
    """Select complete decisions. The reviewed report can cover a different part of the same capture."""
    if learning is None:
        return
    periods = sample["periods"]
    db.require(isinstance(learning, str) and learning in periods, "unknown motion audit window")
    outcomes = (sample.get("learning") or {}).get("outcomes", [])
    if not outcomes:
        return
    measured = import_nexus.extract("scene-feed-cost", sample, period)
    measurement, = measured["evidence_ids"]
    db.require(report["source"] == "nexus" and measurement in report["evidence_ids"]
               and measured["metrics"].items() <= report["metrics"].items(), "motion audit report mismatch")
    window = periods[learning]["window"]
    capture = periods["capture"]["window"]
    report_window = periods[period]["window"]
    hz = sample["identity"]["qpc_frequency"]
    db.require(type(hz) is int and hz > 0 and window["name"] == learning
               and capture["start"] <= window["start"] < window["end"] <= capture["end"],
               "invalid motion audit range")

    def milliseconds(ticks):
        return ticks * 1000 / hz

    def relative(tick):
        return milliseconds(tick - capture["start"])

    for outcome in outcomes:
        start, end = outcome["start"], outcome["end"]
        if not window["start"] <= start <= end < window["end"]:
            continue
        action, layout = outcome["event"], outcome["layout"]
        hint, previous = outcome["hint"], outcome["previous"]
        proven = outcome.get("independently_proven")
        db.require(action in ("proven", "direct", "lost") and previous in (None, "start", "proven", "direct", "lost")
                   and hint in ("engine", "stream", "config", "local", "database", "shader", "none")
                   and outcome.get("phase") in (None, "unseeded_learning", hint + "_recheck", "direct_" + hint)
                   and isinstance(layout, str) and re.fullmatch("[0-9a-f]{16}", layout) and int(layout, 16)
                   and type(outcome["turned"]) is bool and (proven is None or type(proven) is bool)
                   and all(type(outcome[k]) is int and 0 <= outcome[k] < 2**32
                           for k in ("format", "expected", "best", "pairs", "skipped"))
                   and (not proven or action == "proven" and previous == "start" and outcome["pairs"] > 0),
                   "invalid motion audit decision")
        expected, best = outcome["expected"], outcome["best"]
        mismatch = best != expected if proven and expected != 0xffffffff else None
        db.require((proven is None or outcome.get("mismatch") is mismatch)
                   and outcome["elapsed_ms"] == milliseconds(end - start),
                   "inconsistent motion audit comparison")
        # ReadingSignature stores the presence of a producer in bit 59.
        # Report falls back to the screen signature if there is no stable pass.
        recipe = dict(kind="algorithm", field="motion", method="motion.audit", value="hypothesis-index",
                      format=outcome["format"], turned=outcome["turned"], hint=hint,
                      layout_scope="producer" if int(layout, 16) & (1 << 59) else "screen")
        event = dict(report=report["report_id"], measurement=measurement, report_period=period,
                     windows=[learning], start_ms=relative(start), end_ms=relative(end),
                     in_report_period=report_window["start"] <= start <= end < report_window["end"],
                     event=action, previous=previous, phase=outcome.get("phase"),
                     independently_proven=proven, expected=expected, best=best, mismatch=mismatch,
                     pairs=outcome["pairs"], skipped=outcome["skipped"], elapsed_ms=outcome["elapsed_ms"])
        # scene_feed_cost.motion has already resolved one unique decoder start
        # on a discovered motion consumer. Nearby frames cannot fill this gap.
        for consumer, use in (outcome.get("first_use") or {}).items():
            if consumer not in ("nr", "sr", "fg"):
                continue
            at = use["qpc"]
            db.require(action != "lost" and end <= at < capture["end"]
                       and isinstance(use["depth"], str) and re.fullmatch("[a-z_]{1,32}", use["depth"])
                       and use["from_start_ms"] == milliseconds(at - start)
                       and use["from_decision_ms"] == milliseconds(at - end),
                       "inconsistent motion audit consumer")
            event.setdefault("first_use", {})[consumer] = {
                k: use[k] for k in ("depth", "from_start_ms", "from_decision_ms")}
        yield layout, recipe, event


def field_key(item):
    return db.canonical({k: item[k] for k in
                         ("kind", "field", "method", "value", "format", "turned", "hint", "layout_scope")})


def _samples(events):
    """One outcome may appear under overlapping selections and multiple report names."""
    samples = {}
    for event in events:
        key = event["measurement"], event["start_ms"], event["end_ms"]
        known = samples.get(key)
        if known is None:
            samples[key] = deepcopy(event)
            continue
        aliases = {"report", "other_reports", "windows"}
        db.require({k: v for k, v in known.items() if k not in aliases} ==
                   {k: v for k, v in event.items() if k not in aliases},
                   "conflicting observations of the same motion audit")
        reports = sorted({known["report"], event["report"], *known.get("other_reports", []),
                          *event.get("other_reports", [])})
        known["report"] = reports[0]
        if len(reports) > 1:
            known["other_reports"] = reports[1:]
        known["windows"] = sorted(set(known["windows"] + event["windows"]))
    return [samples[k] for k in sorted(samples)]


def field(recipe, events):
    return recipe | dict(path="temporal/scene_motion_profile.hpp", line=167,
        research_confidence={"basis": "motion-audit-receipt", "score": 100},
        detail=dict(samples=_samples(events),
                    semantics="LearnedMotion::Report records indices in the active audit orientation. "
                              "BuildHypotheses depends on the producer build, format and encoding. "
                              "TurnedReading mirrors row order and Y sign for an upside-down picture.",
                    timing="Offsets are relative to capture start. Elapsed wall times can overlap. "
                           "Only first_use links a consumer in the capture to this decision."))


def merge(known, incoming):
    result = deepcopy(known)
    result["detail"]["samples"] = _samples(known["detail"]["samples"] + incoming["detail"]["samples"])
    return result


def link(row, item, status, reports):
    """The reverse index describes observed decisions, never rule eligibility or calibration IDs."""
    status.update(state="algorithm", reason="Observed motion hypothesis selection", rules=[], observations=[])
    for event in item["detail"]["samples"]:
        for rid in [event["report"], *event.get("other_reports", [])]:
            report = reports.get(rid)
            db.require(report and report["source"] == "nexus"
                       and all(report[k] == row[k] for k in ("game_id", "api", "route"))
                       and event["measurement"] in report["evidence_ids"],
                       "motion audit references an unrelated report")
        summary = {k: event[k] for k in ("report", "other_reports", "measurement", "start_ms", "end_ms",
                                         "event", "independently_proven", "expected", "best", "mismatch") if k in event}
        summary.update({k: item[k] for k in ("format", "turned", "hint", "layout_scope")})
        summary["consumers"] = sorted(event.get("first_use", {}))
        status["observations"].append(summary)
