"""Optional local predictions. Restart Flask after retraining."""
from functools import lru_cache
from pathlib import Path
from flask import request, jsonify, current_app

ROOT = Path(__file__).resolve().parent / 'ml' / 'trained_models'


@lru_cache(maxsize=1)
def models():
    import joblib
    return tuple(joblib.load(ROOT / (name + '.joblib'))
                 for name in ('department', 'priority'))


def suggest(title, description):
    from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS
    text = title + ' ' + description
    department, priority = models()
    vectorizer = department[0]
    terms = set(vectorizer.build_tokenizer()(text.lower()))
    known = terms.intersection(vectorizer.vocabulary_) - ENGLISH_STOP_WORDS
    if not known:
        return None
    return dict(department=str(department.predict([text])[0]),
                priority=str(priority.predict([text])[0]))


def register_suggestions(api, roles_required):
    @api.post('/tickets/suggest')
    @roles_required('employee', 'admin')
    def recommend_ticket():
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return jsonify(success=False, message='Send a title and description.'), 400
        for key, limit in [('title', 255), ('description', 10000)]:
            value = data.get(key)
            if not isinstance(value, str) or not value.strip() or len(value) > limit:
                return jsonify(success=False, message='Check the ticket ' + key + '.'), 400
        try:
            result = suggest(data['title'], data['description'])
        except Exception as exc:
            current_app.logger.warning('Suggestion unavailable (%s)', type(exc).__name__)
            return jsonify(success=False, message='Model unavailable. Choose manually.'), 503
        if result is None:
            return jsonify(success=False, message='No familiar terms. Add details or choose manually.'), 422
        return jsonify(success=True, **result)
