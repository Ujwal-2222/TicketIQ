"""Train two local demo models. Run with python ml/train.py."""
from pathlib import Path
import joblib
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, classification_report, f1_score
from sklearn.pipeline import make_pipeline

ROOT = Path(__file__).resolve().parent
OUT = ROOT / 'trained_models'


def main():
    df = pd.read_csv(ROOT / 'datasets' / 'tickets.csv')
    if df.isna().any().any() or df.duplicated(['title', 'description']).any():
        raise ValueError('Check missing values or duplicate examples')
    train = df['split'] == 'train'
    test = df['split'] == 'test'
    for field in ['title', 'description']:
        if set(df.loc[train, field]) & set(df.loc[test, field]):
            raise ValueError('Overlapping train/test ' + field)
    print(f'Synthetic examples: {len(df)} | Train: {train.sum()} | Test: {test.sum()}')
    print(pd.crosstab(df.department, df.priority).to_string())
    OUT.mkdir(exist_ok=True)
    texts = df.title + ' ' + df.description
    for target in ['department', 'priority']:
        model = make_pipeline(
            TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True),
            LogisticRegression(C=6, max_iter=1000)
        )
        model.fit(texts[train], df.loc[train, target])
        actual = df.loc[test, target]
        predicted = model.predict(texts[test])
        print(target, 'accuracy', round(accuracy_score(actual, predicted), 3),
              'macro F1', round(f1_score(actual, predicted, average='macro'), 3))
        print(classification_report(actual, predicted, zero_division=0))
        joblib.dump(model, OUT / (target + '.joblib'))
    print('Saved both models in ml/trained_models')


if __name__ == '__main__':
    main()
