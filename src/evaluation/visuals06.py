"""Measured experimental figures and Notebook 06 engineering handoff."""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import lightgbm as lgb


MODES = ("movie", "personal")


def figures(path, frozen, report, selection, sweep, frontiers, ann, overlaps, ablations, latency):
    def save(fig, name):
        fig.tight_layout()
        fig.savefig(path / f"{name}.png", dpi=150)
        plt.close(fig)

    for axis, filename, ylabel in (("k", "candidate_recall_vs_budget", "Candidate budget"),
                                  ("p95_ms", "candidate_recall_vs_latency", "Retrieval P95 (ms)")):
        fig, axes = plt.subplots(1, 2, figsize=(12, 4.8))
        for mode, ax in zip(MODES, axes, strict=True):
            table = pd.DataFrame(sweep[mode])
            rows = table[table.category == "hybrid"]
            for name, group in rows.groupby("method"):
                ax.scatter(group[axis], group.candidate_recall, s=12, alpha=0.55, label=name)
            if axis == "p95_ms":
                ax.set_xscale("log")
            ax.set(title=mode.capitalize(), xlabel=ylabel, ylabel="Validation candidate recall")
        axes[-1].legend(fontsize=8)
        save(fig, filename)

    fig, axes = plt.subplots(1, 2, figsize=(12, 4.8))
    for mode, ax in zip(MODES, axes, strict=True):
        table = pd.DataFrame(sweep[mode])
        ax.scatter(table.p95_ms, table.candidate_recall, s=12, alpha=0.35)
        front = table[table.name.isin(frontiers[mode])].sort_values("p95_ms")
        ax.plot(front.p95_ms, front.candidate_recall, color="orange", marker="o", label="Pareto frontier")
        ax.set(xscale="log", title=mode.capitalize(), xlabel="Retrieval P95 (ms)", ylabel="Candidate recall")
        ax.legend()
    save(fig, "retrieval_pareto")

    fig, axes = plt.subplots(1, 2, figsize=(11, 4.5))
    for mode, ax in zip(MODES, axes, strict=True):
        results = report[mode]["metrics"]
        old4 = frozen["frozen"][mode]["ndcg10"]
        old5 = frozen["test"][mode]["native"]["optimized_lightgbm"]["quality"]["ndcg10"]
        chosen = "06+06" if "06+06" in results else "06+04"
        labels = ["Notebook 04", "Notebook 05", "06 retrieval\nchallenger", "06 selected"]
        values = [old4, old5, results[chosen]["ndcg10"], results[selection[mode]["selected"]]["ndcg10"]]
        ax.bar(labels, values, color=["#64748b", "#818cf8", "#0284c7", "#14b8a6"])
        ax.set(title=mode.capitalize(), ylabel="Held-out NDCG@10")
        ax.tick_params(axis="x", rotation=12)
    save(fig, "notebooks_04_05_06")

    fig, axes = plt.subplots(1, 2, figsize=(12, 4.7))
    for mode, ax in zip(MODES, axes, strict=True):
        rows = report[mode]["metrics"]
        for name, record in rows.items():
            ax.scatter(record["latency"]["retrieval_ms"]["p95_ms"], record["ndcg10"], label=name, s=34)
        ax.set(title=mode.capitalize(), xlabel="Test retrieval P95 (ms)", ylabel="Test NDCG@10")
        ax.legend(fontsize=8)
    save(fig, "retrieval_latency_vs_ndcg")

    fig, axes = plt.subplots(1, 2, figsize=(13, 5.5))
    for mode, ax in zip(MODES, axes, strict=True):
        budgets = overlaps[mode]
        chosen_k = str(selection[mode]["screening_configuration"]["k"])
        record = budgets.get(chosen_k, next(iter(budgets.values())))
        items = sorted(record["unique_relevant"].items(), key=lambda item: item[1])
        ax.barh([key for key, _ in items], [value for _, value in items])
        ax.set(title=mode.capitalize(), xlabel="Unique relevant query–movie pairs")
    save(fig, "source_contribution")

    fig, axes = plt.subplots(1, 2, figsize=(13, 6))
    for mode, ax in zip(MODES, axes, strict=True):
        budgets = overlaps[mode]
        chosen_k = str(selection[mode]["screening_configuration"]["k"])
        record = budgets.get(chosen_k, next(iter(budgets.values())))
        matrix = record["mean_jaccard"]
        keys = list(record["unique_relevant"])
        values = [[matrix.get(f"{x}/{y}", matrix.get(f"{y}/{x}", np.nan)) for x in keys] for y in keys]
        ax.imshow(values, vmin=0, vmax=1, cmap="Blues")
        ax.set_xticks(range(len(keys)), keys, rotation=55, ha="right", fontsize=8)
        ax.set_yticks(range(len(keys)), keys, fontsize=8)
        ax.set_title(mode.capitalize())
    save(fig, "source_overlap")

    fig, ax = plt.subplots(figsize=(10, 5))
    for row in ann:
        ax.scatter(row["p95_ms"], row["ann_recall"], marker="o" if row["full_catalogue"] else "x")
        ax.annotate(row["name"], (row["p95_ms"], row["ann_recall"]), fontsize=7)
    ax.set(xscale="log", xlabel="FAISS search P95 (ms)", ylabel="ANN recall against exact search")
    save(fig, "faiss_recall_vs_latency")

    fig, axes = plt.subplots(1, 2, figsize=(13, 5.0))
    for mode, ax in zip(MODES, axes, strict=True):
        model_path = path / f"{mode}_challenger_lightgbm.txt"
        if not model_path.exists():
            model_path = path / f"{mode}_selected_lightgbm.txt"
        model = lgb.Booster(model_file=str(model_path))
        gain = model.feature_importance(importance_type="gain")
        order = gain.argsort()[-12:]
        ax.barh(np.asarray(model.feature_name())[order], gain[order])
        ax.set(title=mode.capitalize(), xlabel="LightGBM split gain")
    save(fig, "feature_importance")

    fig, axes = plt.subplots(1, 2, figsize=(13, 5))
    for axis, metric in zip(axes, ("ndcg10", "recall10"), strict=True):
        personal = report["personal"]["metrics"]
        axis.barh(list(personal), [row[metric] for row in personal.values()])
        axis.set(xlabel=f"{metric[:-2].upper()}@10", title="Personalized held-out ranking")
    save(fig, "personalized_performance")

    fig, axes = plt.subplots(1, 2, figsize=(13, 5.4))
    for mode, ax in zip(MODES, axes, strict=True):
        rows = report[mode]["metrics"]
        contender = rows.get("06+06", rows["06+04"])
        slices = [label for label in contender["slices"] if any(word in label for word in
                  ("cold", "indian", "activity", "anchor_tmdb", "anchor_movielens", "anchor_overlap", "missing_overview"))]
        values = [contender["slices"][label]["ndcg10"] for label in slices]
        reference = [rows["04+04"]["slices"][label]["ndcg10"] for label in slices]
        positions = np.arange(len(slices))
        ax.barh(positions - 0.18, reference, height=0.35, label="04+04")
        ax.barh(positions + 0.18, values, height=0.35, label="06 challenger")
        ax.set_yticks(positions, [f"{label} (n={contender['slices'][label]['queries']})" for label in slices], fontsize=8)
        ax.set(title=mode.capitalize(), xlabel="Segment NDCG@10")
        if slices:
            ax.legend(fontsize=8)
    save(fig, "cold_start_cross_dataset")

    fig, axes = plt.subplots(1, 2, figsize=(12, 4.8))
    for mode, ax in zip(MODES, axes, strict=True):
        records = latency[mode]
        components = ("retrieval_ms", "fusion_ms", "features_ms", "ranking_ms")
        left = np.zeros(len(records))
        for component in components:
            values = [row["components"][component]["p50_ms"] for row in records.values()]
            ax.barh(list(records), values, left=left, label=component.removesuffix("_ms"))
            left += values
        ax.set(title=mode.capitalize(), xlabel="Component median (ms)")
        ax.legend(fontsize=8)
    save(fig, "latency_breakdown")

    fig, axes = plt.subplots(1, 2, figsize=(12, 5.0))
    for mode, ax in zip(MODES, axes, strict=True):
        records = ablations[mode]
        labels = list(records)
        ax.barh(labels, [records[label]["candidate_recall"] for label in labels])
        ax.set(title=mode.capitalize(), xlabel="Validation candidate recall")
    save(fig, "retrieval_ablations")

    fig, axes = plt.subplots(1, 2, figsize=(13, 5.3))
    for mode, ax in zip(MODES, axes, strict=True):
        records = report[mode]["paired"]
        rows = [(key, stat["ndcg10"]) for key, stat in records.items() if key.endswith("_vs_04+04")]
        for i, (name, value) in enumerate(rows):
            low, high = value["ci95"]
            ax.hlines(i, low, high, color="#3b82f6")
            ax.scatter(value["delta"], i, color="#0f172a")
        ax.axvline(0, linestyle="--", color="gray")
        ax.set_yticks(range(len(rows)), [name.split("_vs_")[0] for name, _ in rows])
        ax.set(title=mode.capitalize(), xlabel="Paired change in NDCG@10 and 95% interval")
    save(fig, "paired_confidence_intervals")


def engineering_report(path, audit, report, selection, specs, ann, skipped, config):
    lines = ["# Notebook 06 engineering report", "", audit, "",
             "## Validation selection and held-out results", "",
             f"Semantic index selected on validation: `{ann['name']}`. Screening accepted retrieval P95 up to "
             f"{config['retrieval_budget_ms']} ms and end-to-end P95 up to {config['end_to_end_budget_ms']} ms.", "",
             "| Mode | Pair | Queries | NDCG@10 | Candidate recall | Retrieval and fusion P95 | End-to-end P95 |",
             "| --- | --- | ---: | ---: | ---: | ---: | ---: |"]
    for mode in MODES:
        for name, row in report[mode]["metrics"].items():
            lines.append(f"| {mode} | {name} | {row['queries']} | {row['ndcg10']:.5f} | {row['candidate_recall']:.2%} | "
                         f"{row['latency']['candidate_ms']['p95_ms']:.2f} ms | {row['latency']['total_ms']['p95_ms']:.2f} ms |")
    lines.extend(["", "## Targets and model choice", ""])
    for mode in MODES:
        goal_ndcg, goal_recall = (0.080, 0.12) if mode == "movie" else (0.230, 0.25)
        chosen = selection[mode]["selected"]
        row = report[mode]["metrics"][chosen]
        lines.append(f"- {mode.capitalize()} selected {chosen} using validation. Its held-out NDCG@10 was "
                     f"{row['ndcg10']:.5f} against a {goal_ndcg:.3f} goal. Its candidate recall was "
                     f"{row['candidate_recall']:.2%} against a {goal_recall:.0%} goal. The 06 challenger used "
                     f"{specs[mode]['method']} at a unique budget of {specs[mode]['k']}.")
        if not selection[mode]["any_qualified"]:
            lines.append("  All evaluated validation pairs missed at least one selection constraint. "
                         "The report keeps Notebook 04 as the control.")
    lines.extend(["", "The saved paired intervals describe uncertainty across queries. The movie queries can share "
                  "underlying users. Results from smoke cohorts and sampled ANN corpora apply to those samples.", "",
                  "## Skipped or failed experiments", ""])
    lines.extend([f"- {item['experiment']} ({item['status']}) — {item['reason']}" for item in skipped] or ["None recorded."])
    (path / "engineering_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    choices = ["# Validation model selection", "",
               "In each pair, the first stage supplies retrieval and the second stage supplies the reranker. "
               "The paired intervals and latency gates apply to validation. Held-out metrics are reported in "
               "`end_to_end_results.json`. Notebook 04 remains the default pending review.", ""]
    for mode in MODES:
        item = selection[mode]
        choices.extend([f"## {mode.capitalize()}", "",
                        f"The validation selection is **{item['selected']}**. The highest validation NDCG@10 "
                        f"was from **{item['best_quality_validation']}**.", "",
                        "| Pair | NDCG@10 | Recall of candidate pool | Retrieval P95 | End-to-end P95 | Qualified |",
                        "| --- | ---: | ---: | ---: | ---: | --- |"])
        for name, row in item["validation"].items():
            check = item["checks"][name]
            choices.append(f"| {name} | {row['ndcg10']:.5f} | {row['candidate_recall']:.2%} | "
                           f"{check['retrieval_p95_ms']:.2f} ms | {check['end_to_end_p95_ms']:.2f} ms | "
                           f"{'yes' if check['qualified'] else 'no'} |")
        choices.append("")
    (path / "model_selection_report.md").write_text("\n".join(choices) + "\n", encoding="utf-8")
