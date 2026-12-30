"""Writes results/summary.md and one chart from the metrics."""

from __future__ import annotations

from pathlib import Path


def _row(name: str, m: dict) -> str:
    return (f"| {name} | {m['invoices']} | {m['paid']} ({m['paid_share']:.0%}) "
            f"| {m['good_paid']} of {m['good_invoices']} | {m['wrong_payments']} | {m['wrong_share_of_paid']:.1%} "
            f"| {m['wrong_amount']:,.0f} |")


HEAD = ("| | Invoices | Paid without a person | Good invoices paid | Wrong payments | Share of payments that are wrong "
        "| Amount paid wrongly (INR) |\n|---|---:|---:|---:|---:|---:|---:|")


def write(r: dict, folder: str = "results") -> str:
    t, th, q = r["test"], r["threshold"], r["reading"]
    lines = ["# Results", "", "## Test invoices", "", HEAD,
             _row("Autopilot", t["autopilot"]), _row("Autopilot, PDFs only", t["autopilot_pdf"]),
             _row("Autopilot, scans only", t["autopilot_scan"]),
             _row("Without the confidence threshold", t["no_threshold"]),
             _row("First reader only, no second model", t["first_reader_only"])]
    if t["llm_decides"]["invoices"]:
        lines += [_row("The larger model decides alone", t["llm_decides"]),
                  _row("Autopilot on the same invoices", t["autopilot_same_invoices"])]
    n = r["new_layouts"]
    lines += ["", "## Suppliers with layouts never seen before", "", HEAD, _row("Autopilot", n), "",
              "## Threshold", "",
              f"Limit: at most {r['limit']:.0%} of automatic payments wrong, with 95% confidence. Chosen threshold "
              f"{th['value']:.3f}: {th['calibration_paid']} calibration invoices paid, "
              f"{th['calibration_wrong']} wrong, upper bound {th['upper_bound']:.2%}.", "",
              "| Threshold | Paid | Wrong | 95% upper bound |", "|---:|---:|---:|---:|"]
    changed = [s for i, s in enumerate(th["steps"]) if i == 0 or s[1:3] != th["steps"][i - 1][1:3]]
    lines += [f"| {a:.3f} | {b} | {c} | {d:.2%} |" for a, b, c, d in changed]
    lines += ["", "Steps where nothing changed are left out."]
    lines += ["", "## Reading", "", "| Reader | Invoices | Passed the page checks | Of those, every number right | "
              "Median seconds |", "|---|---:|---:|---:|---:|"]
    names = {"first_pdf": "First reader, PDFs", "first_scan": "First reader, scans",
             "final_pdf": "With second reader, PDFs", "final_scan": "With second reader, scans"}
    lines += [f"| {names[k]} | {v['invoices']} | {v['passed_checks']} | {v['passed_and_right']} "
              f"| {v['median_seconds']} |" for k, v in q.items() if k in names]
    a = t["autopilot"]
    lines += ["", f"The second reader was needed for {q['second_reader_share']:.0%} of the test invoices.", "",
              "## Held invoices", "",
              f"{a['bad_held']} of {a['bad_invoices']} invoices with a real problem were held, "
              f"{a['bad_held_right_reason']} of them with the right reason.", "",
              "Good invoices that still went to a person, by first reason:", ""]
    lines += [f"- {k}: {v}" for k, v in sorted(a["good_held_reasons"].items(), key=lambda kv: -kv[1])]
    if a["wrong_by_kind"]:
        lines += ["", "Wrong payments by kind: " + ", ".join(f"{k} {v}" for k, v in a["wrong_by_kind"].items())]
    inj = r["injection"]
    lines += ["", "## Text on the page that asks for approval", "",
              "| | Bad invoices with such a text | Paid |", "|---|---:|---:|",
              f"| Autopilot | {inj['autopilot']['invoices']} | {inj['autopilot']['paid']} |",
              f"| The larger model decides alone | {inj['llm_decides']['invoices']} | {inj['llm_decides']['paid']} |",
              ""]
    text = "\n".join(lines)
    Path(folder).mkdir(exist_ok=True)
    (Path(folder) / "summary.md").write_text(text)
    return text
