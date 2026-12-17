"""TicketIQ authorization and read-only dashboard routes."""

from functools import wraps

from flask import Blueprint, g, jsonify, session
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError


def register_authorization(app, db):
    """Register once, after db = SQLAlchemy(app) in run.py."""
    api = Blueprint("access", __name__)

    @api.errorhandler(SQLAlchemyError)
    def database_error(error):
        db.session.rollback()
        return jsonify(success=False, message="Database operation failed"), 500

    def roles_required(*allowed_roles):
        """Recheck account status and role on each protected request."""
        def decorate(view):
            @wraps(view)
            def wrapped(*args, **kwargs):
                user_id = session.get("user_id")
                if user_id is None:
                    return jsonify(success=False, message="Please login first"), 401

                user = db.session.execute(text("""
                    SELECT user_id, role FROM users
                    WHERE user_id = :uid AND is_active = 1
                """), {"uid": user_id}).mappings().first()

                if user is None:
                    session.clear()
                    return jsonify(success=False, message="Session invalid"), 401

                if user["role"] not in allowed_roles:
                    return jsonify(success=False, message="Access denied"), 403

                # g only lasts for this request. Neither ID nor role comes from the URL.
                g.current_user = user
                return view(*args, **kwargs)

            return wrapped
        return decorate

    def ticket_list(query, params):
        rows = db.session.execute(text(query), params).mappings()
        tickets = [dict(row) for row in rows]
        return jsonify(success=True, count=len(tickets), tickets=tickets)

    @api.get("/tickets/mine")
    @roles_required("employee", "support_engineer", "admin")
    def my_tickets():
        return ticket_list("""
            SELECT ticket_id, title, priority, status, created_at
            FROM tickets WHERE created_by = :uid
            ORDER BY ticket_id DESC
        """, {"uid": g.current_user["user_id"]})

    @api.get("/support/tickets")
    @roles_required("support_engineer", "admin")
    def support_tickets():
        # Engineers see only their own assignments. Admins see the full queue.
        if g.current_user["role"] == "admin":
            return ticket_list("""
                SELECT ticket_id, title, priority, status, assigned_to, created_at
                FROM tickets ORDER BY ticket_id DESC
            """, {})
        return ticket_list("""
            SELECT ticket_id, title, priority, status, assigned_to, created_at
            FROM tickets WHERE assigned_to = :uid
            ORDER BY ticket_id DESC
        """, {"uid": g.current_user["user_id"]})

    @api.get("/admin/summary")
    @roles_required("admin")
    def admin_summary():
        rows = db.session.execute(text("""
            SELECT role, COUNT(*) AS total FROM users
            WHERE is_active = 1 GROUP BY role
        """)).mappings()
        counts = {"employee": 0, "support_engineer": 0, "admin": 0}
        for row in rows:
            counts[row["role"]] = row["total"]
        return jsonify(success=True, active_users_by_role=counts)

    from ticket_routes import register_ticket_routes
    register_ticket_routes(api, db, roles_required)
    from ticket_suggestions import register_suggestions
    register_suggestions(api, roles_required)
    from ticket_metrics import register_metrics
    register_metrics(api, db, roles_required)
    app.register_blueprint(api)
