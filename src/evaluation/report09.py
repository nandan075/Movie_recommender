"""Review gates, comparison plots and verified flat archive export."""

import json
import zipfile

import matplotlib.pyplot as plt
import pandas as pd

from src.artifacts import sha256
from src.evaluation.metrics09 import STAGES, TIMES
from src.evaluation.run07 import verify_archive
from src.inference.cold09 import BASE, STAGE


def failed(mode, s, ref, cfg, full_test=False):
    minimum = ref["ndcg10"] * (0.98 if mode == "movie" else 1.0)
    if full_test:
        minimum = max(minimum, 0.075294 * 0.98 if mode == "movie" else 0.214135 - 1e-6)
    reasons = []
    if s["ndcg10"] + 1e-12 < minimum:
        reasons.append("quality")
    if s["latency_ms"]["p95_ms"] >= cfg["target_ms"]:
        reasons.append("latency")
    if not s["functional"]:
        reasons.append("functional")
    for k in ("cold_shortlist_recall", "cold_top10_recall"):
        stat = s["paired"][k]
        if (
            not stat["ci95"]
            or stat["ci95"][0] <= 0
            or stat["valid_draws"] < 0.95 * cfg["bootstrap_draws"]
        ):
            reasons.append(k)
    if s["paired"]["ndcg10"]["ci95"][0] < -ref["ndcg10"] * (0.02 if mode == "movie" else 0.005):
        reasons.append("quality_uncertainty")
    return reasons


def select(mode, results, cfg):
    candidates = [
        name
        for name, s in results.items()
        if name != BASE and not failed(mode, s, results[BASE], cfg)
    ]
    if not candidates or cfg["smoke"]:
        return BASE

    def order(n):
        r = results[n]
        return (
            r["paired"]["cold_top10_recall"]["ci95"][0],
            r["ndcg10"],
            -r["latency_ms"]["p95_ms"],
        )

    return max(candidates, key=order)


def plots(frame, folder):
    for mode, rows in frame.groupby("mode"):
        fig, axes = plt.subplots(
            1, 3, figsize=(14, max(4, len(rows) * 0.35)), sharey=True, layout="constrained"
        )
        for ax, (field, label, color) in zip(
            axes,
            [
                ("ndcg10", "NDCG@10", "#08766a"),
                ("cold_top10_recall", "Cold top-10 recall", "#a14c14"),
                ("p95", "P95 (ms)", "#3955a4"),
            ],
            strict=True,
        ):
            available = rows[field].notna()
            if available.any():
                ax.barh(rows.policy[available], rows.loc[available, field], color=color)
            else:
                ax.text(0.5, 0.5, "No cold targets", transform=ax.transAxes, ha="center")
                ax.set_xticks([])
            ax.set_title(label)
            ax.grid(axis="x", alpha=0.2)
            if field == "p95":
                ax.axvline(30, ls="--", color="black")
        axes[0].invert_yaxis()
        fig.suptitle(f"{mode.capitalize()} · validation policies")
        fig.savefig(folder / f"{mode}_validation.png", dpi=115)
        plt.close(fig)


def export(folder, frames, features, reports, heldout):
    data = pd.concat(frames, ignore_index=True)
    stage_cols = [s + "_" + k for s in STAGES for k in ("size", "hits", "cold", "cold_hits")]
    keys = ["mode", "split", "policy", "query_key"]
    data[keys + ["targets", "cold_targets"] + stage_cols].to_parquet(
        folder / "candidate_stage_diagnostics.parquet", index=False, compression="zstd"
    )
    data.to_parquet(folder / "experiment_results.parquet", index=False, compression="zstd")
    pd.DataFrame(features).to_parquet(
        folder / "feature_distributions.parquet", index=False, compression="zstd"
    )
    examples = []
    for _, part in data.groupby(keys[:3]):
        for field in ("hit10", "top10_cold_hits"):
            for success in (True, False):
                for _, r in part[(part[field] > 0) == success].head(1).iterrows():
                    examples.append(
                        {
                            **{k: r[k] for k in keys},
                            "metric": field,
                            "success": success,
                            "top10": r.recommended[:10],
                            "relevant_top10": r.relevant_top10,
                            "missed_cold": r.missed_cold,
                        }
                    )
    pd.DataFrame(examples).to_parquet(folder / "examples.parquet", index=False)
    rows = []
    lines = [
        "# Cold-start review",
        "",
        "Policies were frozen on validation. No automatic promotion.",
        "This historical test has been inspected before. Independent confirmation remains necessary.",
        "",
    ]
    for mode, results in reports["validation"].items():
        for name, s in results.items():
            rows.append(
                dict(
                    mode=mode,
                    policy=name,
                    **{
                        k: s[k]
                        for k in (
                            "ndcg10",
                            "candidate_recall",
                            "shortlist_recall",
                            "cold_shortlist_recall",
                            "cold_top10_recall",
                            "top10_cold_hits",
                            "diversity",
                            "popularity_lift",
                        )
                    },
                    p95=s["latency_ms"]["p95_ms"],
                    ndcg_delta=s["paired"]["ndcg10"]["delta"],
                    gates=", ".join(s["failed"]) if name != BASE else "reference",
                )
            )
        verdict = heldout[mode]
        s = verdict["metrics"][verdict["frozen"]]
        lines.extend(
            [
                f"## {mode} / {verdict['frozen']}",
                f"Held-out NDCG@10 {s['ndcg10']:.6f}, P95 {s['latency_ms']['p95_ms']:.2f} ms.",
                f"{s['top10_cold_hits']} relevant cold hits from {s['cold_targets']} targets.",
                "Eligible for independent review."
                if verdict["passed"]
                else "Retain Notebook 08. " + ", ".join(verdict["reasons"]),
                "",
            ]
        )
    (folder / "final_summary.md").write_text("\n".join(lines), encoding="utf8")
    df = pd.DataFrame(rows)
    df.to_csv(folder / "ablation_results.csv", index=False)
    plots(df, folder)
    return {
        split: {
            mode: {key: {k: r[k] for k in TIMES} for key, r in policies.items()}
            for mode, policies in modes.items()
        }
        for split, modes in reports.items()
    }


def publish(folder, work, state):
    archive = work / (STAGE + ".zip")
    entries = [
        dict(filename=p.name, bytes=p.stat().st_size, sha256=sha256(p))
        for p in sorted(folder.iterdir())
    ]
    state.update(status="complete", archive=archive.name, artifacts=entries)
    (folder / "manifest.json").write_text(
        json.dumps(state, allow_nan=False, indent=2), encoding="utf8"
    )
    tmp = folder / "verified.tmp"
    with zipfile.ZipFile(tmp, "x", compression=zipfile.ZIP_DEFLATED) as z:
        for item in entries:
            z.write(folder / item["filename"], item["filename"])
        z.write(folder / "manifest.json", "manifest.json")
    verify_archive(tmp, state)
    if tmp.stat().st_size > state["config"]["zip_limit_mib"] * 2**20:
        raise ValueError("Archive exceeds zip_limit_mib. Use a larger limit.")
    if archive.exists() or (work / STAGE).exists():
        raise FileExistsError("Use an empty work_root")
    tmp.rename(archive)
    folder.rename(work / STAGE)
    print("Verified", archive, sha256(archive), flush=True)
