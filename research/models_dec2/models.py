"""Walk-forward model comparison (Dec 2 2026). Same schedule as kalshi15m.edge.walk_predict: the model that predicts
day d is fitted only on the ROLL_DAYS (35) days before d, refit every REFIT_DAYS (3), first WARM_DAYS (28) days train
only. Every model starts from the market's own logit(mid) (offset) and learns only the correction.

    PYTHONPATH=<lightgbm dir> nice -n 19 python3 research/models_dec2/models.py   -> _p_<model>.npy

Models:
  ridge        the live model (edge.walk_predict), 21 features
  ridge_micro  same ridge (pooled + per-coin shrunk) on 21 features + standardised microstructure features
               + (spread, stale, lvol, fav) x dl interactions
  gbm_base     LightGBM on the 21 features + minute + coin (categorical), heavily regularised
  gbm_micro    LightGBM on 21 features + all microstructure columns + coin
  gbm_coin     one LightGBM per coin on 21 + micro features
"""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(__file__))
import common as C                 # noqa: E402
from common import E               # noqa: E402

import lightgbm as lgb             # noqa: E402

GBP = {"objective": "binary", "learning_rate": 0.03, "num_leaves": 7, "min_data_in_leaf": 2000, "feature_fraction": 0.7,
       "bagging_fraction": 0.7, "bagging_freq": 1, "lambda_l2": 50.0, "verbose": -1, "num_threads": 1, "seed": 7}
ROUNDS = 200
RIDGE_MICRO = ["dspr1", "dmid1", "dmid3", "lag1", "lag3", "gap1", "open_mid", "kl1", "kl3", "klag1", "btc60", "btc240",
               "ask_dip", "bid_pop"]
INTER = ["spread", "stale", "lvol", "fav"]


def schedule(R):
    days = np.unique(R["day"])
    for i, d in enumerate(days):
        if i < E.WARM_DAYS:
            continue
        refit = (i - E.WARM_DAYS) % E.REFIT_DAYS == 0
        yield d, refit, (R["day"] < d) & (R["day"] >= d - E.ROLL_DAYS), R["day"] == d


def mcol(R, names):
    return np.column_stack([R["M"][:, C.MICRO.index(n)] for n in names]).astype(float)


def ridge_micro(R):
    A = mcol(R, RIDGE_MICRO)
    I = mcol(R, INTER)
    dl = R["X"][:, E.FEATURES.index("dl")]
    p = np.full(len(R["y"]), np.nan)
    bc = None
    for d, refit, tr, te in schedule(R):
        if refit or bc is None:
            mu, sd = np.nanmean(A[tr], 0), np.nanstd(A[tr], 0) + 1e-9
            mi, si = np.nanmean(I[tr], 0), np.nanstd(I[tr], 0) + 1e-9
            mk = lambda m: np.column_stack([R["X"][m], np.clip(np.nan_to_num((A[m] - mu) / sd), -4, 4),
                                            np.clip(np.nan_to_num((I[m] - mi) / si), -4, 4) * dl[m, None]])
            _, bc = E.fit_all(mk(tr), R["y"][tr], R["off"][tr], R["coin"][tr])
        for c, b in bc.items():
            m = te & (R["coin"] == c)
            p[m] = E.prob(R["off"][m], mk(m), b)
    return p


def gbm(R, use_micro, per_coin=False):
    coins = sorted(set(R["coin"]))
    cidx = np.array([coins.index(c) for c in R["coin"]], float)
    F = np.column_stack([R["X"], R["j"].astype(float)] + ([R["M"].astype(float)] if use_micro else []) + [cidx])
    cat = [F.shape[1] - 1]
    p = np.full(len(R["y"]), np.nan)
    models = None
    for d, refit, tr, te in schedule(R):
        if refit or models is None:
            if per_coin:
                models = {}
                for k, c in enumerate(coins):
                    m = tr & (cidx == k)
                    ds = lgb.Dataset(F[m][:, :-1], R["y"][m], init_score=R["off"][m])
                    models[k] = lgb.train({**GBP, "min_data_in_leaf": 600}, ds, num_boost_round=ROUNDS)
            else:
                ds = lgb.Dataset(F[tr], R["y"][tr], init_score=R["off"][tr], categorical_feature=cat)
                models = lgb.train(GBP, ds, num_boost_round=ROUNDS)
            C.log(f"  fit day {d} rows {int(tr.sum())}")
        if per_coin:
            for k in models:
                m = te & (cidx == k)
                if m.any():
                    p[m] = 1 / (1 + np.exp(-(R["off"][m] + models[k].predict(F[m][:, :-1], raw_score=True))))
        else:
            p[te] = 1 / (1 + np.exp(-(R["off"][te] + models.predict(F[te], raw_score=True))))
    return p


def main():
    R = C.build()
    todo = sys.argv[1:] or ["ridge", "ridge_micro", "gbm_base", "gbm_micro", "gbm_coin"]
    if not (C.OUT / "_tdays.npy").exists() or not (C.OUT / "_p_ridge.npy").exists():
        p, td = E.walk_predict(R, log=lambda *a: None)          # the live model, unchanged
        np.save(C.OUT / "_p_ridge.npy", p)
        np.save(C.OUT / "_tdays.npy", np.array([d for d in td if d in set(R["full_days"])]))
    for name in todo:
        f = C.OUT / f"_p_{name}.npy"
        if f.exists():
            continue
        C.log("model", name)
        p = {"ridge_micro": lambda: ridge_micro(R), "gbm_base": lambda: gbm(R, False), "gbm_micro": lambda: gbm(R, True),
             "gbm_coin": lambda: gbm(R, True, per_coin=True)}[name]()
        np.save(f, p)
        C.log("saved", name)


if __name__ == "__main__":
    main()
