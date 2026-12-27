"""Train regularized biased latent factors on sparse rating triples."""
import time

import numpy as np
import torch
from torch import nn
from tqdm.auto import tqdm

from src.artifacts import write_json
from src.evaluation.protocol import eligible, top_ids
from src.models.content import get_device


class BiasedMF(nn.Module):
    def __init__(self, users, items, dims, global_mean):
        super().__init__()
        self.users = nn.Embedding(users, dims, sparse=True)
        self.items = nn.Embedding(items, dims, sparse=True)
        self.user_bias = nn.Embedding(users, 1, sparse=True)
        self.item_bias = nn.Embedding(items, 1, sparse=True)
        self.global_bias = nn.Parameter(torch.tensor(global_mean, dtype=torch.float32))
        nn.init.normal_(self.users.weight, std=0.05)
        nn.init.normal_(self.items.weight, std=0.05)
        nn.init.zeros_(self.user_bias.weight)
        nn.init.zeros_(self.item_bias.weight)

    def forward(self, user, item, mixed=False):
        u, v = self.users(user), self.items(item)
        dot = ((u.bfloat16() * v.bfloat16()).float() if mixed else u * v).sum(dim=1)
        bu, bi = self.user_bias(user).flatten(), self.item_bias(item).flatten()
        penalty = (u.square().sum(1) + v.square().sum(1) + bu.square() + bi.square()).mean()
        return self.global_bias + bu + bi + dot, penalty


def encode_ids(values, keys):
    values = np.asarray(values)
    locations = np.searchsorted(keys, values)
    if not len(keys):
        return np.full(values.shape, -1, dtype=np.int32)
    safe = locations.clip(max=len(keys) - 1)
    return np.where(keys[safe] == values, safe, -1).astype(np.int32)


def rating_baseline(user, item, ratings, n_users, n_items, regularization):
    mean = float(ratings.mean(dtype=np.float64))
    users = np.bincount(user, weights=ratings - mean, minlength=n_users)
    users /= np.bincount(user, minlength=n_users) + regularization
    items = np.bincount(item, weights=ratings - mean - users[user], minlength=n_items)
    items /= np.bincount(item, minlength=n_items) + regularization
    return mean, users.astype(np.float32), items.astype(np.float32)


def atomic_torch_save(value, path):
    temporary = path.with_suffix(".part")
    torch.save(value, temporary)
    temporary.replace(path)


def fit_mf(train, dev, path, config, identity):
    if int(train.timestamp.max()) >= int(dev.timestamp.min()):
        raise ValueError("MF development ratings must follow the last fitting rating.")
    if config["mf_epochs"] < 1 or config["mf_batch_size"] < 1 or config["patience"] < 1:
        raise ValueError("Epochs, patience and batch size must be positive.")
    torch.manual_seed(config["seed"])
    device = get_device(torch, config["require_gpu"] and not config["smoke"])
    use_bf16 = bool(device == "cuda" and config["mixed_precision"] and torch.cuda.is_bf16_supported())
    if device == "cuda":
        torch.cuda.reset_peak_memory_stats()
    users, items = (np.sort(train[name].unique()).astype(np.int32) for name in ("user_id", "movie_id"))
    u, v = encode_ids(train.user_id, users), encode_ids(train.movie_id, items)
    r = train.rating.to_numpy(dtype=np.float32)
    mean, bias_u, bias_i = rating_baseline(u, v, r, len(users), len(items), config["bias_regularization"])
    du, dv = encode_ids(dev.user_id, users), encode_ids(dev.movie_id, items)
    valid = (du >= 0) & (dv >= 0)
    if not valid.any():
        raise ValueError("No warm development ratings for MF early stopping.")
    dr = dev.rating.to_numpy(dtype=np.float32)[valid]
    du, dv = du[valid], dv[valid]
    model = BiasedMF(len(users), len(items), config["mf_dims"], mean).to(device)
    sparse_optimizer = torch.optim.SparseAdam(
        [*model.users.parameters(), *model.items.parameters(), *model.user_bias.parameters(),
         *model.item_bias.parameters()], lr=config["mf_lr"])
    dense_optimizer = torch.optim.Adam([model.global_bias], lr=config["mf_lr"])
    signature = dict(identity=identity, dims=config["mf_dims"], lr=config["mf_lr"], seed=config["seed"],
                     reg=config["mf_regularization"], batch=config["mf_batch_size"], bf16=use_bf16,
                     device=device, patience=config["patience"])
    resume_path = path.parent / ".mf_resume.pt"
    best_path = path / "mf_best.pt"
    history, start, best, stale = [], 0, np.inf, 0
    if config["resume"] and resume_path.is_file() and best_path.is_file():
        resume = torch.load(resume_path, map_location=device, weights_only=True)
        if resume["signature"] == signature:
            model.load_state_dict(resume["model"])
            sparse_optimizer.load_state_dict(resume["sparse_optimizer"])
            dense_optimizer.load_state_dict(resume["dense_optimizer"])
            history = resume["history"]
            start, best, stale = len(history), resume["best"], resume["stale"]
        del resume
    began = time.perf_counter()
    batch = config["mf_batch_size"]
    previous_elapsed = history[-1]["elapsed_s"] if history else 0
    epochs = range(start, config["mf_epochs"]) if stale < config["patience"] else ()
    for epoch in epochs:
        model.train()
        order = np.random.default_rng(config["seed"] + epoch).permutation(len(r))
        error_sum = torch.zeros((), device=device)
        for offset in tqdm(range(0, len(r), batch), desc=f"MF epoch {epoch + 1}"):
            rows = order[offset:offset + batch]
            user, item, rating = (torch.from_numpy(column[rows]).to(device) for column in (u, v, r))
            sparse_optimizer.zero_grad(set_to_none=True)
            dense_optimizer.zero_grad(set_to_none=True)
            predicted, penalty = model(user, item, use_bf16)
            mse = nn.functional.mse_loss(predicted, rating)
            (mse + config["mf_regularization"] * penalty).backward()
            sparse_optimizer.step()
            dense_optimizer.step()
            error_sum += mse.detach() * len(rows)
        model.eval()
        dev_error = torch.zeros((), device=device)
        with torch.no_grad():
            for offset in range(0, len(dr), batch):
                sl = slice(offset, offset + batch)
                user, item, rating = (torch.from_numpy(column[sl]).to(device) for column in (du, dv, dr))
                predicted, _ = model(user, item)
                dev_error += (predicted - rating).square().sum()
        loss = float(dev_error.item() / len(dr))
        if not np.isfinite(loss):
            raise ValueError("Nonfinite development loss. Try lowering mf_lr.")
        history.append(dict(epoch=epoch + 1, train_mse=float(error_sum.item() / len(r)), dev_mse=loss,
                            elapsed_s=previous_elapsed + time.perf_counter() - began))
        if loss < best:
            best, stale = loss, 0
            atomic_torch_save(dict(model=model.state_dict(), dimensions=config["mf_dims"],
                                   users=len(users), items=len(items), epoch=epoch + 1,
                                   signature=signature), best_path)
        else:
            stale += 1
        if config["resume"]:
            atomic_torch_save(dict(signature=signature, model=model.state_dict(),
                                   sparse_optimizer=sparse_optimizer.state_dict(),
                                   dense_optimizer=dense_optimizer.state_dict(), history=history,
                                   best=best, stale=stale), resume_path)
        if stale >= config["patience"]:
            break
    checkpoint = torch.load(best_path, map_location="cpu", weights_only=True)
    if checkpoint["signature"] != signature or not history:
        raise ValueError("Best checkpoint does not belong to this fit.")
    best_model = checkpoint["model"]
    np.savez(path / "mf_factors.npz", user_ids=users, movie_ids=items, users=best_model["users.weight"].numpy(),
             items=best_model["items.weight"].numpy(), user_bias=best_model["user_bias.weight"].numpy().ravel(),
             item_bias=best_model["item_bias.weight"].numpy().ravel(), global_bias=best_model["global_bias"].numpy(),
             baseline_mean=np.float32(mean), baseline_user=bias_u, baseline_item=bias_i,
             rating_count=np.bincount(v, minlength=len(items)).astype(np.int32))
    write_json(path / "mf_history.json", history)
    summary = {"training_seconds_this_run": time.perf_counter() - began,
               "training_seconds_across_epochs": history[-1]["elapsed_s"], "best_epoch": checkpoint["epoch"],
               "best_dev_rmse": float(np.sqrt(best)), "warm_dev_rows": int(valid.sum()),
               "base_train_end": int(train.timestamp.max()), "base_dev_end": int(dev.timestamp.max()),
               "device": device, "bf16": use_bf16}
    if device == "cuda":
        summary["gpu_peak_allocated_gib"] = torch.cuda.max_memory_allocated() / 2**30
    return history, summary


class Factors:
    def __init__(self, path, release):
        with np.load(path / "mf_factors.npz", allow_pickle=False) as arrays:
            self.__dict__.update({key: arrays[key] for key in arrays.files})
        if (len(self.movie_ids) != len(self.items) or len(self.user_ids) != len(self.users)
                or np.any(self.movie_ids < 0) or np.any(self.movie_ids >= len(release))
                or np.any(np.diff(self.movie_ids) <= 0) or np.any(np.diff(self.user_ids) <= 0)
                or self.users.shape[1] != self.items.shape[1]
                or not np.isfinite(self.items).all() or not np.isfinite(self.users).all()):
            raise ValueError("MF weights and IDs are inconsistent.")
        self.release = release
        self.movie_rows = np.full(len(release), -1, np.int32)
        self.movie_rows[self.movie_ids] = np.arange(len(self.movie_ids), dtype=np.int32)
        self.user_rows = {int(uid): index for index, uid in enumerate(self.user_ids)}
        self.unit_items = self.items / np.maximum(np.linalg.norm(self.items, axis=1, keepdims=True), 1e-12)
        self.counts = np.zeros(len(release), dtype=np.int32)
        self.counts[self.movie_ids] = self.rating_count
        self.popular = np.lexsort((np.arange(len(release)), -self.counts)).astype(np.int32)

    def popularity(self, query, k):
        if k <= 0:
            return np.empty(0, dtype=np.int32)
        results = []
        for offset in range(0, len(self.popular), 1024):
            ids = self.popular[offset:offset + 1024]
            results.extend(ids[eligible(ids, query, self.release)][:k - len(results)])
            if len(results) >= k:
                break
        return np.asarray(results, dtype=np.int32)

    def item_profile(self, query):
        rows = self.movie_rows[list(query.anchors)]
        rows = rows[rows >= 0]
        if not len(rows):
            return None
        vector = self.unit_items[rows].mean(axis=0)
        return vector / max(np.linalg.norm(vector), 1e-12)

    def scores(self, query, ids, baseline=False, min_history=1):
        user = self.user_rows.get(query.user) if query.history_size >= min_history else None
        profile = self.item_profile(query)
        rows = self.movie_rows[ids]
        known = rows >= 0
        sim = np.full(len(ids), np.nan, np.float32)
        rating = sim.copy()
        if profile is not None:
            sim[known] = self.unit_items[rows[known]] @ profile
        if user is not None:
            rr = rows[known]
            if baseline:
                rating[known] = self.baseline_mean + self.baseline_user[user] + self.baseline_item[rr]
            else:
                rating[known] = (self.global_bias + self.user_bias[user] + self.item_bias[rr]
                                 + self.items[rr] @ self.users[user])
        return sim, rating

    def candidates(self, query, k, baseline=False, min_history=1):
        ids = self.movie_ids
        user = self.user_rows.get(query.user) if query.history_size >= min_history else None
        profile = self.item_profile(query)
        if user is None and profile is None:
            return np.empty(0, dtype=np.int32)
        if user is not None:
            score = (self.baseline_item if baseline else self.item_bias + self.items @ self.users[user])
        else:
            score = self.unit_items @ profile
        mask = eligible(ids, query, self.release)
        return top_ids(ids[mask], score[mask], k)

    def rating_errors(self, frame):
        u, v = encode_ids(frame.user_id, self.user_ids), self.movie_rows[frame.movie_id]
        actual = frame.rating.to_numpy(dtype=np.float32)
        sums = {name: np.zeros(2) for name in ("mf", "bias", "global_mean")}
        warm = {name: np.zeros(2) for name in sums}
        warm_count = 0
        for left in tqdm(range(0, len(frame), 100_000), desc="Rating errors"):
            sl = slice(left, left + 100_000)
            users, items = u[sl], v[sl]
            known_u, known_i = users >= 0, items >= 0
            both = known_u & known_i
            warm_count += int(both.sum())
            pred = np.full(len(users), self.global_bias, dtype=np.float32)
            pred[known_u] += self.user_bias[users[known_u]]
            pred[known_i] += self.item_bias[items[known_i]]
            pred[both] += np.einsum("ij,ij->i", self.users[users[both]], self.items[items[both]])
            bias = np.full(len(users), self.baseline_mean, dtype=np.float32)
            bias[known_u] += self.baseline_user[users[known_u]]
            bias[known_i] += self.baseline_item[items[known_i]]
            for name, values in (("mf", pred), ("bias", bias), ("global_mean", self.baseline_mean)):
                err = np.clip(values, 0.5, 5) - actual[sl]
                sums[name] += [np.sum(err**2, dtype=np.float64), np.sum(np.abs(err), dtype=np.float64)]
                warm[name] += [np.sum(err[both]**2, dtype=np.float64), np.sum(np.abs(err[both]), dtype=np.float64)]
        def summarize(values, count):
            return {"rows": count, **{name: {"rmse": float(np.sqrt(value[0] / count)),
                      "mae": float(value[1] / count)} for name, value in values.items()}} if count else {"rows": 0}
        return {"all": summarize(sums, len(frame)), "warm": summarize(warm, warm_count)}
