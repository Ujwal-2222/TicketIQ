"""Compare a priority candidate to the original baseline. Use --apply to install."""
import argparse
from pathlib import Path
from datetime import datetime
import shutil
import joblib
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, f1_score, recall_score
from sklearn.pipeline import make_pipeline

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "trained_models"
LABELS = ["low", "medium", "high", "critical"]


def fit(texts, labels):
    # Support both regularization parameter names.
    params = {"alpha": 1/6} if "alpha" in LogisticRegression().get_params() else {"C": 6}
    pipe = make_pipeline(TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True),
                         LogisticRegression(max_iter=1000, **params))
    return pipe.fit(texts, labels)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    read = lambda name: pd.read_csv(ROOT / "datasets" / name)
    df, extra, check = map(read, ["tickets.csv","impact_examples.csv","priority_check.csv"])
    train, test = df[df.split=="train"], df[df.split=="test"]
    texts = (train.title + " " + train.description).tolist()
    labels = train.priority.tolist()
    baseline = fit(texts, labels)
    # Pair each impact phrase with one training title per department.
    for _, group in train.groupby("department"):
        titles = sorted(group.title.unique())
        for i, row in enumerate(extra.itertuples()):
            texts.append(titles[i % len(titles)] + " " + row.impact)
            labels.append(row.priority)
    candidate = fit(texts, labels)
    print("Training rows:",len(texts))
    for name, x, y in [("Original synthetic split", test.title+" "+test.description,test.priority),
                       ("Additional synthetic checks",check.text,check.priority)]:
        if set(x) & set(texts):
            raise ValueError("Evaluation text present in training data")
        print(name, len(y))
        for tag, model in [("Original",baseline),("Candidate",candidate)]:
            pred=model.predict(x)
            print(tag, "accuracy",round(accuracy_score(y,pred),3),
                  "macro F1", round(f1_score(y,pred,average="macro"),3))
            print("Recall:",dict(zip(LABELS,recall_score(y,pred,labels=LABELS,average=None).round(3).tolist())))
    if not args.apply:
        print("Preview only. No model files changed.")
        return
    dest=OUT/"priority.joblib"
    if not dest.exists():
        raise SystemExit("Original priority model missing. Run ml/train.py first.")
    backup=OUT/("priority-backup-"+datetime.now().strftime("%Y%m%d-%H%M%S-%f")+".joblib")
    shutil.copy2(dest,backup)
    tmp=OUT/"priority-new.joblib"
    joblib.dump(candidate,tmp)
    tmp.replace(dest)
    print("Backup:",backup)
    print("Priority updated. Restart Flask to load the model.")

if __name__=="__main__":
    main()
