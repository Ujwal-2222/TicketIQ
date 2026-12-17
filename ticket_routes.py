"""TicketIQ ticket lifecycle. Register on the existing access Blueprint."""
from flask import g, jsonify, request
from sqlalchemy import text

ALL = ("employee", "support_engineer", "admin")
STAFF = ("support_engineer", "admin")
PRIORITIES = ("low", "medium", "high", "critical")


class TicketError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def payload(*allowed):
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or not data:
        raise TicketError("Send a non-empty JSON object")
    if set(data) - set(allowed):
        raise TicketError("Allowed fields: " + ", ".join(allowed))
    return data


def string_field(data, name, limit):
    value = data.get(name)
    if not isinstance(value, str) or not 1 <= len(value.strip()) <= limit:
        raise TicketError(f"{name} must contain 1 to {limit} characters")
    return value.strip()


def positive_id(value):
    if type(value) is not int or not 1 <= value <= 2147483647:
        raise TicketError("Expected a positive integer ID")
    return value


def register_ticket_routes(api, db, roles_required):
    """Reuse the existing role checks and SQLAlchemy error handler."""
    @api.errorhandler(TicketError)
    def invalid(error):
        db.session.rollback()
        return jsonify(success=False, message=str(error)), error.status

    def execute(sql, **params):
        return db.session.execute(text(sql), params)

    def mysql():
        return db.engine.dialect.name in ("mysql", "mariadb")

    def lock():
        return " FOR UPDATE" if mysql() else ""

    def ticket(tid, writing=False):
        # Scope each read to its owner, assigned engineer or an administrator.
        if tid > 2147483647:
            raise TicketError("Ticket not found", 404)
        actor = g.current_user
        query = """
            SELECT ticket_id, title, description, created_by, assigned_to,
                   department_id, priority, status, created_at, resolved_at
            FROM tickets WHERE ticket_id = :tid AND
            (:role = 'admin' OR created_by = :uid OR
             (:role = 'support_engineer' AND assigned_to = :uid))
        """
        row = execute(query + (lock() if writing else ""), tid=tid,
                      uid=actor["user_id"], role=actor["role"]).mappings().first()
        if row is None:
            raise TicketError("Ticket not found", 404)
        return row

    def history(tid, action, old=None, new=None):
        # The caller commits both the change and its audit record together.
        execute("""
            INSERT INTO ticket_history
                (ticket_id, changed_by, action, old_value, new_value)
            VALUES (:tid, :uid, :action, :old, :new)
        """, tid=tid, uid=g.current_user["user_id"], action=action,
                old=None if old is None else str(old), new=None if new is None else str(new))

    def staff_access(row):
        actor = g.current_user
        if actor["role"] != "admin" and row["assigned_to"] != actor["user_id"]:
            raise TicketError("Only the assigned engineer or an admin can do this", 403)

    def owner_access(row, admin=False):
        actor = g.current_user
        if actor["user_id"] != row["created_by"] and not (admin and actor["role"] == "admin"):
            raise TicketError("Only the ticket creator can do this", 403)

    def transition(row, target):
        allowed = {
            "open": {"assigned"},
            "assigned": {"in_progress"},
            "in_progress": {"resolved", "assigned"},
            "resolved": {"closed", "reopened"},
            "closed": {"reopened"},
            "reopened": {"in_progress", "assigned"},
        }
        if target not in allowed.get(row["status"], set()):
            raise TicketError(f"Cannot change {row['status']} to {target}", 409)
        execute("""
            UPDATE tickets SET status = :target,
                resolved_at = CASE WHEN :target = 'resolved' THEN CURRENT_TIMESTAMP
                                   WHEN :target = 'reopened' THEN NULL ELSE resolved_at END
            WHERE ticket_id = :tid
        """, target=target, tid=row["ticket_id"])
        history(row["ticket_id"], "status", row["status"], target)

    def saved(tid, message, code=200, **extra):
        db.session.commit()
        return jsonify(success=True, ticket_id=tid, message=message, **extra), code

    def least_busy(department):
        # create_ticket holds the department lock until commit. Use current
        # reads on MySQL even when authentication opened an earlier snapshot.
        if department is None:
            return None
        ids = execute("""
            SELECT user_id FROM users
            WHERE department_id=:d AND role='support_engineer' AND is_active=1
            ORDER BY user_id
        """ + lock(), d=department).scalars().all()
        if not ids:
            return None
        loads = {uid: 0 for uid in ids}
        for uid in ids:
            active = execute("""
                SELECT ticket_id FROM tickets WHERE assigned_to=:uid
                AND status IN ('open','assigned','in_progress','reopened')
            """ + lock(), uid=uid).scalars()
            loads[uid] = sum(1 for _ in active)
        return min(ids, key=lambda uid: (loads[uid], uid))

    @api.post("/tickets")
    @roles_required(*ALL)
    def create_ticket():
        data = payload("title", "description", "department_id", "priority")
        title = string_field(data, "title", 255)
        description = string_field(data, "description", 10000)
        priority = data.get("priority", "medium")
        if priority not in PRIORITIES:
            raise TicketError("Invalid priority")
        department = data.get("department_id")
        if department is not None:
            positive_id(department)
            if not execute("SELECT department_id FROM departments WHERE department_id=:d"
                           + lock(), d=department).first():
                raise TicketError("Unknown department")
        engineer = least_busy(department)
        result = execute("""
            INSERT INTO tickets
                (title, description, created_by, department_id, priority, status)
            VALUES (:title, :description, :uid, :department, :priority, 'open')
        """, title=title, description=description, uid=g.current_user["user_id"],
                department=department, priority=priority)
        tid = result.lastrowid
        history(tid, "created", new="open")
        if engineer is not None:
            execute("UPDATE tickets SET assigned_to=:uid WHERE ticket_id=:tid",
                    uid=engineer, tid=tid)
            history(tid, "assigned_to", new=engineer)
            transition({"ticket_id": tid, "status": "open"}, "assigned")
            return saved(tid, "Ticket automatically assigned", 201,
                         status="assigned", assigned_to=engineer)
        return saved(tid, "Ticket created", 201, status="open")

    @api.get("/tickets/<int:tid>")
    @roles_required(*ALL)
    def ticket_detail(tid):
        row = ticket(tid)
        items = execute("""
            SELECT resolution_id, resolved_by, resolution_text, resolution_time_minutes,
                   resolved_at, feedback_rating, feedback_comment
            FROM resolutions WHERE ticket_id=:tid ORDER BY resolution_id
        """, tid=tid).mappings()
        return jsonify(success=True, ticket=dict(row), resolutions=[dict(i) for i in items])

    @api.get("/tickets/<int:tid>/history")
    @roles_required(*ALL)
    def ticket_history(tid):
        ticket(tid)
        rows = execute("""
            SELECT history_id, action, changed_by, old_value, new_value, changed_at
            FROM ticket_history WHERE ticket_id=:tid ORDER BY history_id
        """, tid=tid).mappings()
        return jsonify(success=True, history=[dict(r) for r in rows])

    @api.patch("/tickets/<int:tid>")
    @roles_required(*ALL)
    def edit_ticket(tid):
        row = ticket(tid, True)
        if row["status"] in ("resolved", "closed"):
            raise TicketError("Reopen the ticket before editing", 409)
        data = payload("title", "description", "priority")
        changes = {}
        for name in ("title", "description", "priority"):
            if name not in data:
                continue
            if name == "priority":
                staff_access(row)
                if data[name] not in PRIORITIES:
                    raise TicketError("Invalid priority")
                value = data[name]
            else:
                owner_access(row, admin=True)
                value = string_field(data, name, 255 if name == "title" else 10000)
            if value != row[name]:
                changes[name] = value
        if not changes:
            raise TicketError("No changes supplied", 400)
        # The column names come only from the fixed tuple above.
        updates = ", ".join(f"{k} = :{k}" for k in changes)
        execute(f"UPDATE tickets SET {updates} WHERE ticket_id=:tid", tid=tid, **changes)
        for name, value in changes.items():
            history(tid, name, row[name], value)
        return saved(tid, "Ticket updated")

    @api.get("/admin/engineers")
    @roles_required("admin")
    def engineers():
        rows = execute("""
            SELECT user_id, full_name, department_id FROM users
            WHERE role='support_engineer' AND is_active=1 ORDER BY user_id
        """).mappings()
        return jsonify(success=True, engineers=[dict(r) for r in rows])

    @api.post("/tickets/<int:tid>/assign")
    @roles_required("admin")
    def assign_ticket(tid):
        uid = positive_id(payload("engineer_id").get("engineer_id"))
        row = ticket(tid, True)
        if row["status"] in ("resolved", "closed"):
            raise TicketError("Reopen the ticket before assigning it", 409)
        if row["assigned_to"] == uid:
            raise TicketError("Already assigned to that engineer", 409)
        engineer = execute("""
            SELECT department_id FROM users WHERE user_id=:uid
            AND role='support_engineer' AND is_active=1
        """ + lock(), uid=uid).mappings().first()
        if not engineer:
            raise TicketError("Select an active support engineer")
        department = engineer["department_id"]
        if row["department_id"] is not None and department != row["department_id"]:
            raise TicketError("Engineer must belong to the ticket department", 409)
        execute("UPDATE tickets SET assigned_to=:uid, department_id=:d WHERE ticket_id=:tid",
                uid=uid, d=department, tid=tid)
        history(tid, "assigned_to", row["assigned_to"], uid)
        if row["department_id"] != department:
            history(tid, "department_id", row["department_id"], department)
        if row["status"] != "assigned":
            transition(row, "assigned")
        return saved(tid, "Engineer assigned", status="assigned")

    @api.patch("/tickets/<int:tid>/status")
    @roles_required(*ALL)
    def update_status(tid):
        target = payload("status").get("status")
        row = ticket(tid, True)
        if target == "in_progress":
            staff_access(row)
            if row["assigned_to"] is None:
                raise TicketError("Assign an engineer first", 409)
        elif target in ("closed", "reopened"):
            owner_access(row, admin=True)
        else:
            raise TicketError("Use in_progress, closed or reopened. Assign and resolve separately.")
        transition(row, target)
        return saved(tid, "Status updated", status=target)

    @api.post("/tickets/<int:tid>/resolve")
    @roles_required(*STAFF)
    def resolve_ticket(tid):
        row = ticket(tid, True)
        staff_access(row)
        solution = string_field(payload("resolution_text"), "resolution_text", 10000)
        transition(row, "resolved")
        # Record elapsed minutes since the ticket was first opened.
        elapsed = ("TIMESTAMPDIFF(MINUTE, created_at, CURRENT_TIMESTAMP)" if mysql()
                   else "CAST((julianday('now') - julianday(created_at))*1440 AS INTEGER)")
        result = execute(f"""
            INSERT INTO resolutions
                (ticket_id, resolved_by, resolution_text, resolution_time_minutes)
            SELECT ticket_id, :uid, :solution, {elapsed}
            FROM tickets WHERE ticket_id=:tid
        """, uid=g.current_user["user_id"], solution=solution, tid=tid)
        history(tid, "resolution_id", new=result.lastrowid)
        return saved(tid, "Ticket resolved", resolution_id=result.lastrowid, status="resolved")

    @api.post("/tickets/<int:tid>/feedback")
    @roles_required(*ALL)
    def feedback(tid):
        row = ticket(tid, True)
        owner_access(row)
        if row["status"] not in ("resolved", "closed"):
            raise TicketError("Wait for a resolution before rating", 409)
        data = payload("rating", "comment")
        rating = data.get("rating")
        if type(rating) is not int or not 1 <= rating <= 5:
            raise TicketError("Rating must be an integer from 1 to 5")
        comment = data.get("comment", "")
        if not isinstance(comment, str) or len(comment) > 2000:
            raise TicketError("Comment must be text up to 2000 characters")
        rid = execute("""
            SELECT resolution_id FROM resolutions WHERE ticket_id=:tid
            ORDER BY resolution_id DESC LIMIT 1
        """ + lock(), tid=tid).scalar()
        if rid is None:
            raise TicketError("No resolution found", 409)
        result = execute("""
            UPDATE resolutions SET feedback_rating=:rating, feedback_comment=:comment
            WHERE resolution_id=:rid AND feedback_rating IS NULL
        """, rating=rating, comment=comment.strip() or None, rid=rid)
        if result.rowcount != 1:
            raise TicketError("This resolution already has feedback", 409)
        history(tid, "feedback_rating", new=rating)
        return saved(tid, "Feedback saved", resolution_id=rid)
