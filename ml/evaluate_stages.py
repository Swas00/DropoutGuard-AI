"""Stage-wise evaluation of dropout-risk models on the UCI "Predict Students' Dropout and Academic Success" data.

Usage (from the repo root):  python ml/evaluate_stages.py [uci_csv] [out_json]

Runs, with fixed seeds and stratified 5-fold cross-validation on the RAW UCI columns (not the 8 engineered features
used by train.py): (1) LR / RF / gradient boosting at three prediction points (enrolment, +semester 1, +semester 2),
(2) probability calibration (ECE, Brier), (3) Dropout-vs-Graduate sensitivity, (4) subgroup recall under one global
threshold, (5) the 8-feature pipeline of train.py under the same CV, (6) model-implied counterfactuals on actionable
variables. Counterfactuals are associations in observational data, not causal effects.
"""
import sys, json, warnings, itertools
import numpy as np, pandas as pd
from sklearn.model_selection import StratifiedKFold
from sklearn.pipeline import make_pipeline
from sklearn.compose import ColumnTransformer
from sklearn.preprocessing import StandardScaler, OneHotEncoder
from sklearn.linear_model import LogisticRegression
from sklearn.ensemble import RandomForestClassifier, HistGradientBoostingClassifier
from sklearn.calibration import CalibratedClassifierCV
from sklearn.metrics import roc_auc_score, average_precision_score, brier_score_loss, accuracy_score

warnings.filterwarnings("ignore")
import os
HERE = os.path.dirname(os.path.abspath(__file__))
path = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "dataset", "uci_student_dropout.csv")
out = sys.argv[2] if len(sys.argv) > 2 else os.path.join(HERE, "results", "stage_evaluation.json")
os.makedirs(os.path.dirname(out), exist_ok=True)
df = pd.read_csv(path, sep=";", encoding="utf-8-sig")
df.columns = [c.replace("\t", "").strip() for c in df.columns]
y_all = (df["Target"] == "Dropout").astype(int).values

sem1 = [c for c in df.columns if c.startswith("Curricular units 1st sem")]
sem2 = [c for c in df.columns if c.startswith("Curricular units 2nd sem")]
enroll = [c for c in df.columns if c not in sem1 + sem2 + ["Target"]]
CATS = ["Marital status", "Application mode", "Course", "Previous qualification", "Nacionality",
        "Mother's qualification", "Father's qualification", "Mother's occupation", "Father's occupation"]
STAGES = {"S0_enrollment": enroll, "S1_plus_sem1": enroll + sem1, "S2_plus_sem2": enroll + sem1 + sem2}


def mk_lr(cols):
    cat = [c for c in cols if c in CATS]
    num = [c for c in cols if c not in CATS]
    ct = ColumnTransformer([("c", OneHotEncoder(handle_unknown="ignore", min_frequency=15), cat),
                            ("n", StandardScaler(), num)])
    return lambda: make_pipeline(ct, LogisticRegression(max_iter=3000, class_weight="balanced"))


def mk_rf(_):
    return lambda: RandomForestClassifier(n_estimators=300, min_samples_leaf=3, class_weight="balanced_subsample",
                                          n_jobs=-1, random_state=0)


def mk_gb(_):
    return lambda: HistGradientBoostingClassifier(max_iter=200, learning_rate=0.05, max_depth=4, random_state=0)


MODELS = {"LR": mk_lr, "RF": mk_rf, "GB": mk_gb}


def cv_oof(make_model, X, y, seed=0):
    skf = StratifiedKFold(5, shuffle=True, random_state=seed)
    oof = np.zeros(len(y)); aucs = []
    for tr, te in skf.split(X, y):
        m = make_model(); m.fit(X.iloc[tr], y[tr])
        p = m.predict_proba(X.iloc[te])[:, 1]
        oof[te] = p; aucs.append(roc_auc_score(y[te], p))
    return oof, aucs


def topk(y, p, frac):
    k = int(round(frac * len(y)))
    return float(y[np.argsort(-p)[:k]].sum() / y.sum())


def ece(y, p, bins=10):
    edges = np.linspace(0, 1, bins + 1); tot = 0.0
    for i in range(bins):
        m = (p >= edges[i]) & (p < edges[i + 1] if i < bins - 1 else p <= edges[i + 1])
        if m.sum():
            tot += m.sum() / len(y) * abs(y[m].mean() - p[m].mean())
    return float(tot)


res = {"n": int(len(df)), "dropout_rate": float(y_all.mean())}

# 1. Stage x model comparison (5-fold CV)
res["stages"] = {}; oof_store = {}
for sname, cols in STAGES.items():
    X = df[cols]
    for mname, mk in MODELS.items():
        oof, aucs = cv_oof(mk(cols), X, y_all)
        oof_store[(sname, mname)] = oof
        res["stages"][f"{sname}|{mname}"] = {
            "auc_mean": float(np.mean(aucs)), "auc_sd": float(np.std(aucs)),
            "pr_auc": float(average_precision_score(y_all, oof)),
            "brier": float(brier_score_loss(y_all, oof)),
            "recall_top10": topk(y_all, oof, 0.10), "recall_top20": topk(y_all, oof, 0.20),
            "recall_top30": topk(y_all, oof, 0.30)}
        print(sname, mname, {k: round(v, 3) for k, v in res["stages"][f"{sname}|{mname}"].items()}, flush=True)

# 2. Calibration (isotonic, nested) for RF and GB at S1 and S2
res["calibration"] = {}
for sname in ["S1_plus_sem1", "S2_plus_sem2"]:
    cols = STAGES[sname]; X = df[cols]
    for mname in ["RF", "GB"]:
        base = MODELS[mname](cols)
        oof_c, _ = cv_oof(lambda: CalibratedClassifierCV(base(), method="isotonic", cv=5), X, y_all)
        raw = oof_store[(sname, mname)]
        res["calibration"][f"{sname}|{mname}"] = {
            "brier_raw": float(brier_score_loss(y_all, raw)), "brier_cal": float(brier_score_loss(y_all, oof_c)),
            "ece_raw": ece(y_all, raw), "ece_cal": ece(y_all, oof_c)}
        print("CAL", sname, mname, {k: round(v, 4) for k, v in res["calibration"][f"{sname}|{mname}"].items()}, flush=True)

# 3. Sensitivity: Dropout vs Graduate only (drop 'Enrolled')
mask = (df["Target"] != "Enrolled").values
res["dropout_vs_graduate"] = {}
for sname, cols in STAGES.items():
    oof, aucs = cv_oof(mk_gb(cols), df.loc[mask, cols].reset_index(drop=True), y_all[mask])
    res["dropout_vs_graduate"][sname] = {"auc_mean": float(np.mean(aucs)), "auc_sd": float(np.std(aucs)),
                                         "n": int(mask.sum())}
    print("D-vs-G", sname, res["dropout_vs_graduate"][sname], flush=True)

# 4. Subgroup recall at S1 (GB), flagging the top 20%
p = oof_store[("S1_plus_sem1", "GB")]; thr = np.quantile(p, 0.80); flag = p >= thr
res["subgroups_S1_GB_top20"] = {}
groups = {"Gender": df["Gender"], "Scholarship holder": df["Scholarship holder"], "International": df["International"],
          "Age<=20": (df["Age at enrollment"] <= 20).astype(int), "Displaced": df["Displaced"]}
for g, s in groups.items():
    for v in sorted(s.unique()):
        m = (s == v).values
        pos = (y_all[m] == 1).sum()
        res["subgroups_S1_GB_top20"][f"{g}={v}"] = {
            "n": int(m.sum()), "dropout_rate": float(y_all[m].mean()),
            "flag_rate": float(flag[m].mean()),
            "recall": float((flag[m] & (y_all[m] == 1)).sum() / pos) if pos else None}
        print("SUB", g, v, {k: (round(x, 3) if x is not None else None) for k, x in res["subgroups_S1_GB_top20"][f"{g}={v}"].items()}, flush=True)

# 5. Repo's 8 engineered features (as in ml/train.py), RF with the repo's hyper-parameters, 5-fold CV
d = df.copy()
d["current_gpa"] = (d["Curricular units 2nd sem (grade)"] / 2.0).round(2)
d["previous_gpa"] = (d["Curricular units 1st sem (grade)"] / 2.0).round(2)
d["gpa_trend"] = (d["current_gpa"] - d["previous_gpa"]).round(2)
un2 = d["Curricular units 2nd sem (enrolled)"] - d["Curricular units 2nd sem (approved)"]
un1 = d["Curricular units 1st sem (enrolled)"] - d["Curricular units 1st sem (approved)"]
d["backlogs"] = (un1 + un2).clip(lower=0).astype(int)
ev = d["Curricular units 1st sem (evaluations)"] + d["Curricular units 2nd sem (evaluations)"]
en = d["Curricular units 1st sem (enrolled)"] + d["Curricular units 2nd sem (enrolled)"]
d["assignment_rate"] = np.where(en > 0, np.clip((ev / en) * 75.0, 15, 100).round(1), 50.0)
d["attendance"] = np.where(d["Daytime/evening attendance"] == 1, 85, 65)
d["attendance"] = np.where(d["Debtor"] == 1, d["attendance"] - 15, d["attendance"])
d["attendance"] = np.where(d["Tuition fees up to date"] == 0, d["attendance"] - 20, d["attendance"]).clip(35, 98)
d["engagement"] = np.clip(d["assignment_rate"] * 0.8 + d["Scholarship holder"] * 15, 20, 98).round(1)
d["internal_marks"] = (d["Admission grade"] / 2.0).clip(30, 98).round(1)
F8 = ["attendance", "previous_gpa", "current_gpa", "assignment_rate", "internal_marks", "backlogs", "engagement", "gpa_trend"]
rf8 = lambda: RandomForestClassifier(n_estimators=120, max_depth=6, min_samples_split=4, random_state=42, class_weight="balanced")
oof8, aucs8 = cv_oof(rf8, d[F8], y_all)
res["repo_8_features_RF_cv"] = {"auc_mean": float(np.mean(aucs8)), "auc_sd": float(np.std(aucs8))}
# how much of the 8-feature signal is just the proxy construction? attendance values are a function of 3 raw columns
res["attendance_proxy_unique_values"] = sorted(map(float, d["attendance"].unique()))
print("REPO8", res["repo_8_features_RF_cv"], res["attendance_proxy_unique_values"], flush=True)

# 6. Actionable counterfactuals at S1 (GB), greedy exhaustive over <=3 levers, target risk < 0.5
cols = STAGES["S1_plus_sem1"]; X = df[cols].reset_index(drop=True)
skf = StratifiedKFold(5, shuffle=True, random_state=1)
n_high = n_flip = 0; sizes = []; kinds = {"financial_only": 0, "academic_only": 0, "both": 0}; before = []; after = []
lever_count = {}
FIN = ["Tuition fees up to date", "Debtor", "Scholarship holder"]
for tr, te in skf.split(X, y_all):
    m = HistGradientBoostingClassifier(max_iter=200, learning_rate=0.05, max_depth=4, random_state=0)
    m.fit(X.iloc[tr], y_all[tr])
    Xte = X.iloc[te].reset_index(drop=True); pte = m.predict_proba(Xte)[:, 1]
    for i in np.where(pte >= 0.5)[0]:
        row = Xte.iloc[i]; n_high += 1
        opts = {}
        if row["Tuition fees up to date"] == 0: opts["Tuition fees up to date"] = [1]
        if row["Debtor"] == 1: opts["Debtor"] = [0]
        if row["Scholarship holder"] == 0: opts["Scholarship holder"] = [1]
        enr = row["Curricular units 1st sem (enrolled)"]; app = row["Curricular units 1st sem (approved)"]
        if app < enr: opts["Curricular units 1st sem (approved)"] = list(range(int(app) + 1, int(min(app + 3, enr)) + 1))
        g = row["Curricular units 1st sem (grade)"]
        if g < 20: opts["Curricular units 1st sem (grade)"] = [min(g + s, 20) for s in (1, 2, 3)]
        names = list(opts); cands = []
        for r in (1, 2, 3):
            for sub in itertools.combinations(names, r):
                for vals in itertools.product(*[opts[k] for k in sub]):
                    cands.append((sub, vals))
        if not cands: continue
        B = pd.concat([Xte.iloc[[i]]] * len(cands), ignore_index=True)
        for j, (sub, vals) in enumerate(cands):
            for k, v in zip(sub, vals): B.loc[j, k] = v
        pr = m.predict_proba(B)[:, 1]
        ok = np.where(pr < 0.5)[0]
        if len(ok):
            best = min(ok, key=lambda j: (len(cands[j][0]), pr[j]))
            sub = cands[best][0]; n_flip += 1; sizes.append(len(sub)); before.append(pte[i]); after.append(pr[best])
            fin = [s for s in sub if s in FIN]; aca = [s for s in sub if s not in FIN]
            kinds["both" if fin and aca else ("financial_only" if fin else "academic_only")] += 1
            for s in sub: lever_count[s] = lever_count.get(s, 0) + 1
res["counterfactual_S1"] = {"high_risk_n": n_high, "flipped_n": n_flip, "flip_rate": n_flip / max(n_high, 1),
                            "median_levers": float(np.median(sizes)) if sizes else None, "mean_levers": float(np.mean(sizes)) if sizes else None,
                            "kinds": kinds, "lever_count": lever_count,
                            "mean_risk_before": float(np.mean(before)), "mean_risk_after": float(np.mean(after))}
print("CF", res["counterfactual_S1"], flush=True)

json.dump(res, open(out, "w"), indent=2)
print("saved", out)
