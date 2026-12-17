"""Read-only service reporting. One record per ticket, including reopened tickets."""
from flask import jsonify
from sqlalchemy import text


def register_metrics(api, db, roles_required):
    @api.get('/admin/analytics')
    @roles_required('admin')
    def analytics():
        today = str(db.session.execute(text("SELECT CURRENT_DATE")).scalar())
        rows = db.session.execute(text("""
            SELECT DATE(t.created_at) AS opened, t.status, t.priority,
                   t.department_id, t.assigned_to,
                   r.resolution_time_minutes AS minutes, r.feedback_rating AS rating
            FROM tickets t LEFT JOIN resolutions r ON r.resolution_id = (
                SELECT MAX(x.resolution_id) FROM resolutions x
                WHERE x.ticket_id = t.ticket_id
            )
        """)).mappings()
        records = []
        for row in rows:
            item = dict(row)
            item['opened'] = str(row['opened']) if row['opened'] else None
            if row['status'] not in ('closed', 'resolved'):
                item.update(minutes=None, rating=None)
            records.append(item)
        response = jsonify(success=True, today=today, records=records)
        response.headers['Cache-Control'] = 'private, no-store'
        return response
