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

    @api.post('/tickets/similar')
    @roles_required('employee', 'admin')
    def similar_tickets():
        from flask import g
        from sqlalchemy import text
        from sklearn.feature_extraction.text import TfidfVectorizer
        from sklearn.metrics.pairwise import linear_kernel

        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return jsonify(success=False, message='Enter a ticket title.'), 400
        title, detail = data.get('title'), data.get('description', '')
        if (not isinstance(title, str) or len(title.strip()) < 4 or len(title) > 255
                or not isinstance(detail, str) or len(detail) > 10000):
            return jsonify(success=False, message='Enter a descriptive title (4–255 characters).'), 400
        db = current_app.extensions['sqlalchemy']
        rows = db.session.execute(text("""
            SELECT ticket_id, title, description, status FROM tickets
            WHERE created_by=:uid ORDER BY ticket_id DESC LIMIT 200
        """), {'uid': g.current_user['user_id']}).mappings().all()
        if not rows:
            return jsonify(success=True, matches=[])

        def scores(values):
            try:
                vectors = TfidfVectorizer(analyzer='char_wb', ngram_range=(3,5),
                                          sublinear_tf=True).fit_transform(values)
            except ValueError:
                return [0.0] * len(rows)
            return linear_kernel(vectors[:1], vectors[1:])[0]

        titles = scores([title] + [r['title'] for r in rows])
        details = scores([detail] + [r['description'] or '' for r in rows])
        matches = []
        for row, ts, ds in zip(rows, titles, details):
            score = float(max(ts * .85, ts * .65 + ds * .35))
            if score < .30:
                continue
            active = row['status'] not in ('closed','resolved')
            matches.append(dict(ticket_id=row['ticket_id'], title=row['title'],
                                status=row['status'], score=round(score, 3),
                                possible_duplicate=bool(active and score >= .62)))
        matches.sort(key=lambda m: (m['possible_duplicate'], m['score']), reverse=True)
        return jsonify(success=True, matches=matches[:3])

