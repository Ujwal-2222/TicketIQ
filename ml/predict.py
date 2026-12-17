"""Use only the local models you trained yourself."""
import sys
from pathlib import Path
import joblib

if __name__ == '__main__':
    text = ' '.join(sys.argv[1:]).strip() or input('Describe the issue and its impact: ').strip()
    if not text:
        raise SystemExit('Enter a ticket first.')
    for target in ['department','priority']:
        path = Path(__file__).resolve().parent / 'trained_models' / (target + '.joblib')
        if not path.exists():
            raise SystemExit('Run python ml/train.py first.')
        model = joblib.load(path)
        if model[0].transform([text]).nnz == 0:
            raise SystemExit('No familiar terms. Review manually.')
        print(target.title() + ' suggestion:', model.predict([text])[0])
