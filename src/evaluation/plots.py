"""Small plots and human-readable recommendation examples."""
import matplotlib.pyplot as plt
import numpy as np


def metric_plot(reports, path, title, k=10):
    metrics = ("precision", "recall", "ndcg")
    x = np.arange(len(metrics))
    width = 0.8 / len(reports)
    fig, ax = plt.subplots(figsize=(10, 4))
    for index, (name, result) in enumerate(reports.items()):
        values = result["top_k"][str(k)]
        ax.bar(x + (index - (len(reports) - 1) / 2) * width,
               [values[metric] for metric in metrics], width, label=name.replace("_", " "))
    ax.set_xticks(x, [f"{metric.upper()}@{k}" for metric in metrics])
    ax.set_title(title)
    ax.legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(path, dpi=130)
    plt.close(fig)


def loss_plot(history, path):
    fig, ax = plt.subplots(figsize=(7, 4))
    for name in ("train_mse", "dev_mse"):
        ax.plot([row["epoch"] for row in history], [row[name] for row in history],
                marker=".", label=name.replace("_", " "))
    ax.set(xlabel="Epoch", ylabel="MSE")
    ax.legend()
    fig.tight_layout()
    fig.savefig(path, dpi=130)
    plt.close(fig)


def importance_plot(booster, path):
    pairs = sorted(zip(booster.feature_name(), booster.feature_importance(importance_type="gain")),
                   key=lambda pair: pair[1])
    fig, ax = plt.subplots(figsize=(8, 6))
    ax.barh([name for name, _ in pairs], [gain for _, gain in pairs])
    ax.set_xlabel("LightGBM split gain")
    fig.tight_layout()
    fig.savefig(path, dpi=130)
    plt.close(fig)


def movie_record(catalogue, movie):
    row = catalogue.iloc[movie]
    return {"movie_id": int(movie), "title": row.title, "original_title": row.original_title,
            "language": row.original_language, "in_tmdb": bool(row.in_tmdb),
            "in_movielens": bool(row.in_movielens), "has_ratings": bool(row.has_ratings)}
