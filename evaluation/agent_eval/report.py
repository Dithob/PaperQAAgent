"""Machine-readable trace and portable single-file report."""

from __future__ import annotations

import base64
import json
from pathlib import Path


def compare(report, baseline):
    for key in ("schema", "dataset", "k", "profile"):
        if baseline.get(key) != report[key]:
            raise ValueError("Incompatible baseline: " + key)
    old = {row["id"]: row for row in baseline["cases"]}
    if set(old) != {row["id"] for row in report["cases"]}:
        raise ValueError("Incompatible baseline case IDs")
    changes = {"metrics": {}, "regressions": [], "improvements": []}
    for key, metric in report["metrics"].items():
        previous = baseline["metrics"][key]["value"]
        if previous is None or metric["value"] is None:
            continue
        diff = round(metric["value"] - previous, 6)
        changes["metrics"][key] = diff
        if diff < 0 and key not in ("p50", "p95"):
            changes["regressions"].append(key)
    for row in report["cases"]:
        previous = old[row["id"]]["checks"]
        for name, value in row["checks"].items():
            if value != previous[name]:
                changes["improvements" if value else "regressions"].append(row["id"] + " · " + name)
    return changes


def render(report):
    template = Path(__file__).with_name("report.html").read_text(encoding="utf8")
    icon = Path(__file__).resolve().parents[2] / "apps/web/app/icon.svg"
    template = template.replace(
        "__ICON__", "data:image/svg+xml;base64," + base64.b64encode(icon.read_bytes()).decode()
    )
    payload = json.dumps(report, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    # Dataset text and answers are untrusted even in a local HTML file.
    return template.replace("__REPORT_JSON__", payload.replace("<", r"\u003c"))


def write_report(report, out):
    html = render(report)
    out.mkdir(parents=True, exist_ok=True)
    (out / "report.json").write_text(
        json.dumps(report, ensure_ascii=False, allow_nan=False, indent=2) + "\n", encoding="utf8"
    )
    (out / "index.html").write_text(html, encoding="utf8")
