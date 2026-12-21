"""Figures, comparison tables and reports from measured scores."""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from src.artifacts import read_json, write_json


def render(folder, audit, tests, choices, six, config):
    modes = ("movie", "personal")
    valid = {m: read_json(folder / f"{m}_validation.json") for m in modes}
    diagnostics = {m: read_json(folder / f"{m}_diagnostics.json")["validation"] for m in modes}
    trials = {m: read_json(folder / f"{m}_trials.json") for m in modes}
    metrics, rows = {}, []
    for mode in modes:
        chosen = choices[mode]["selection"]["selected"]
        metrics[mode] = {"selection": chosen, "validation": valid[mode]["metrics"][chosen],
                         "heldout": tests[mode]["metrics"][chosen]}
        for split, report in (("validation", valid[mode]), ("heldout", tests[mode])):
            for method, result in report["metrics"].items():
                rows.append(dict(mode=mode, split=split, method=method,
                                 **{k: v for k, v in result.items() if not isinstance(v, dict)}))
    pd.DataFrame(rows).to_csv(folder / "ranking_benchmark.csv", index=False)
    write_json(folder / "paired_statistics.json", {mode: tests[mode]["comparisons"] for mode in modes})
    write_json(folder / "latency_and_memory.json", {mode: dict(validation=valid[mode]["latency"],
               heldout=tests[mode]["latency"]) for mode in modes})
    write_json(folder / "segments.json", {mode: {name: item["slices"] for name, item in tests[mode]["metrics"].items()}
                                          for mode in modes})

    def plot(name, label, draw):
        fig, axes = plt.subplots(1, 2, figsize=(14, 6.5))
        for ax, mode in zip(axes, modes, strict=True):
            draw(ax, mode)
            ax.set_title(mode.capitalize())
            ax.set_xlabel(label)
            ax.tick_params(axis="y", labelsize=8)
        fig.tight_layout()
        fig.savefig(folder / f"{name}.png", dpi=135)
        plt.close(fig)

    def bars(ax, values):
        data = [(key, v) for key, v in values.items() if v is not None]
        if data:
            ax.barh([k for k, _ in data], [v for _, v in data], color="#217a88")
        else:
            ax.text(.5, .5, "No eligible observations", transform=ax.transAxes, ha="center")

    def compare(ax, mode):
        values = {key: six[mode]["metrics"][key]["ndcg10"] for key in ("04+04", "05+05", "06+06")}
        values["07 single"] = tests[mode]["metrics"]["06/single"]["ndcg10"]
        values["07 selected"] = metrics[mode]["heldout"]["ndcg10"]
        bars(ax, values)

    plot("notebooks_04_to_07", "Held-out NDCG@10", compare)
    for field, label in (("candidate_recall", "Candidate recall"), ("efficiency", "NDCG@10 / oracle NDCG@10"),
                         ("ndcg10", "Single-stage and two-stage held-out NDCG@10"),
                         ("popularity", "Mean log base popularity at 10")):
        plot(field, label, lambda ax, mode: bars(ax, {key: v[field] for key, v in tests[mode]["metrics"].items()}))

    def quantiles(ax, mode, kind):
        records = diagnostics[mode][kind]
        for label, row in records.items():
            if kind == "distributions" and not label.startswith("rank_"):
                continue
            if row["quantiles"]:
                ax.plot([5, 25, 50, 75, 95], row["quantiles"], marker="o", label=label)
        if ax.lines:
            ax.legend(fontsize=8)
        ax.set_ylabel("Rank" if kind == "distributions" else "Notebook 06 prediction")
    for kind in ("distributions", "score_distributions"):
        plot(kind, "Validation percentile", lambda ax, mode: quantiles(ax, mode, kind))
    plot("feature_importance", "LightGBM gain", lambda ax, mode: bars(
        ax, {key: row["gain"] for key, row in trials[mode]["permutation"].items()}))
    for filename, prefixes in (("feature_ablations", ("no_", "natural", "training_pool04", "simulated", "positive_injection")),
                               ("negative_sampling", ("random", "popularity", "semantic", "collaborative", "legacy",
                                                      "source", "mixed", "retrieval", "natural")),
                               ("objectives", ("objective_", "natural", "search"))):
        plot(filename, "Validation NDCG@10", lambda ax, mode: bars(ax, {
            row["name"]: row["ndcg10"] for row in trials[mode]["trials"] if row["name"].startswith(prefixes)}))
    for field in ("ndcg10", "p95", "retention"):
        def sizes(ax, mode):
            pairs = sorted((int(name.split("_")[-1]), row[field]) for name, row in valid[mode]["metrics"].items()
                           if "stage2_" in name and row[field] is not None)
            if pairs:
                ax.plot(*zip(*pairs), marker="o")
            ax.set_ylabel("P95 (ms)" if field == "p95" else field)
        plot("shortlist_" + field, "Shortlist size on validation", sizes)
    plot("legacy_features", "Feature P95 (ms)", lambda ax, mode: bars(ax, {
        name: row["features2"]["p95_ms"] for name, row in valid[mode]["latency"].items() if name.endswith("05")}))
    for filename, segment in (("cold_movie", "cold_movie_targets"), ("long_tail", "long_tail_targets")):
        plot(filename, "Held-out segment NDCG@10", lambda ax, mode: bars(ax, {
            name: row["slices"].get(segment, {}).get("ndcg10") for name, row in tests[mode]["metrics"].items()}))
    fig, axes = plt.subplots(1, 2, figsize=(14, 6.5))
    for ax, key in zip(axes, ("known_user", "cold_user"), strict=True):
        bars(ax, {name: row["slices"].get(key, {}).get("ndcg10") for name, row in tests["personal"]["metrics"].items()})
        ax.set_title("Personalized, " + key.replace("_", " "))
        ax.set_xlabel("Held-out NDCG@10")
    fig.tight_layout()
    fig.savefig(folder / "personal_factor_availability.png", dpi=135)
    plt.close(fig)

    def timing(ax, mode):
        records = tests[mode]["latency"]
        left = np.zeros(len(records))
        for field in ("retrieval", "features1", "ranking1", "features2", "ranking2"):
            data = [r[field]["p50_ms"] for r in records.values()]
            ax.barh(list(records), data, left=left, label=field)
            left += data
        ax.legend(fontsize=8)
    plot("latency_breakdown", "Component median (ms)", timing)

    def frontier(ax, mode):
        points = sorted((row["p95"], row["ndcg10"], name) for name, row in valid[mode]["metrics"].items())
        best, edge = -1, []
        for x, y, name in points:
            ax.scatter(x, y)
            if y > best:
                edge.append((x, y))
                ax.annotate(name, (x, y), fontsize=7)
                best = y
        ax.plot(*zip(*edge), color="#217a88")
        ax.set_ylabel("Validation NDCG@10")
    plot("pareto_frontier", "Direct request P95 (ms)", frontier)

    def intervals(ax, mode):
        for i, (name, row) in enumerate(tests[mode]["comparisons"].items()):
            score = row["04/04"]["ndcg10"]
            ax.hlines(i, *score["ci95"])
            ax.scatter(score["delta"], i)
        ax.set_yticks(range(len(tests[mode]["comparisons"])), list(tests[mode]["comparisons"]))
        ax.axvline(0., color="gray")
    plot("paired_intervals", "Change vs 04/04 with 95% paired interval", intervals)

    lines = ["# Model selection", "", "Each pair names retrieval first and ranking second. Selections use validation only.", ""]
    diagnosis = []
    for mode in modes:
        selected = choices[mode]["selection"]
        winner = selected["selected"]
        result = metrics[mode]["heldout"]
        support = tests[mode]["comparisons"][winner]["04/04"]["ndcg10"]["ci95"]
        lines.extend([f"## {mode.capitalize()}", "",
                      f"Validation quality leader **{selected['quality_leader']}**. Selected pair **{winner}**. "
                      f"Held-out NDCG@10 {result['ndcg10']:.5f}, candidate recall {result['candidate_recall']:.2%}, "
                      f"direct P95 {result['p95']:.2f} ms. The 95% interval versus 04 is [{support[0]:+.5f}, {support[1]:+.5f}].", ""])
        if not selected["supported_challenger"] or support[0] <= 0 or result["p95"] > config["max_p95_ms"]:
            lines.extend(["The evidence does not support replacing the production control under the stated budget.", ""])
        else:
            lines.extend(["The validation selection also cleared the held-out comparison and latency budget. Review before deployment.", ""])
        d = diagnostics[mode]
        examples = d["rows"]
        cold = sum(row["cold_targets"] for row in examples)
        retrieved = sum(row["cold_retrieved"] for row in examples)
        hits = sum(row["cold_top10"] for row in examples)
        diagnosis.append(f"- {mode.capitalize()} validation had {d['zero_positive_queries']} groups without positives "
                         f"among {d['queries']} groups. The diagnostic sample had {cold} cold target pairs, "
                         f"{retrieved} reached the candidate pool and {hits} reached the top ten. "
                         f"The shortlist and single-stage results appear in ranking_benchmark.csv.")
    (folder / "model_selection_report.md").write_text("\n".join(lines), encoding="utf-8")
    (folder / "engineering_report.md").write_text("\n".join([audit, "", "## Validation diagnostics", "",
        *diagnosis, "", *lines]), encoding="utf-8")
    return metrics
