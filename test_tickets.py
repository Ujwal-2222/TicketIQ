"""TicketIQ tests with isolated fixtures. Run python -m unittest -v test_tickets."""
import secrets
import unittest

from flask import Flask
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import text

from authorization import register_authorization


class TicketTests(unittest.TestCase):
    def _close_test_database(self, app):
        with app.app_context():
            self.db.session.remove()
            self.db.engine.dispose()

    def setUp(self):
        app = Flask(__name__)
        app.config.update(TESTING=True, SECRET_KEY=secrets.token_hex(32),
                          SQLALCHEMY_DATABASE_URI="sqlite:///:memory:")
        self.app = app
        self.db = SQLAlchemy(app)
        self.addCleanup(self._close_test_database, app)
        register_authorization(app, self.db)
        self.client = app.test_client()
        with app.app_context():
            statements = [
                "CREATE TABLE departments(department_id INTEGER PRIMARY KEY)",
                """CREATE TABLE users(user_id INTEGER PRIMARY KEY, full_name TEXT, role TEXT,
                   department_id INTEGER, is_active INTEGER)""",
                """CREATE TABLE tickets(ticket_id INTEGER PRIMARY KEY, title TEXT, description TEXT,
                   created_by INTEGER, assigned_to INTEGER, department_id INTEGER,
                   priority TEXT, status TEXT, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                   resolved_at TIMESTAMP)""",
                """CREATE TABLE ticket_history(history_id INTEGER PRIMARY KEY, ticket_id INTEGER,
                   changed_by INTEGER, action TEXT, old_value TEXT, new_value TEXT,
                   changed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""",
                """CREATE TABLE resolutions(resolution_id INTEGER PRIMARY KEY, ticket_id INTEGER,
                   resolved_by INTEGER, resolution_text TEXT, resolution_time_minutes INTEGER,
                   feedback_rating INTEGER, feedback_comment TEXT,
                   resolved_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""",
                "INSERT INTO departments VALUES (1),(2)",
                """INSERT INTO users VALUES
                   (1,'A','employee',NULL,1),(2,'B','employee',NULL,1),
                   (3,'C','admin',NULL,1),(4,'D','support_engineer',1,1),
                   (5,'E','support_engineer',2,1),(6,'F','support_engineer',1,0),
                   (7,'G','support_engineer',1,1)"""
            ]
            for sql in statements:
                self.db.session.execute(text(sql))
            self.db.session.commit()
        self.sample = dict(title="VPN disconnects", description="Drops every 5 minutes",
                           department_id=1)

    def call(self, uid, verb, path, expected, data=None):
        with self.client.session_transaction() as s:
            s.clear()
            if uid:
                s["user_id"] = uid
        response = self.client.open(path, method=verb, json=data)
        self.assertEqual(response.status_code, expected, (verb, path, response.data))
        return response.get_json()

    def create(self):
        result = self.call(1, "POST", "/tickets", 201, self.sample)
        self.assertEqual(result["ticket_id"], 1)

    def assign(self):
        self.create()
        row = self.call(1, "GET", "/tickets/1", 200)["ticket"]
        self.assertEqual((row["status"], row["assigned_to"]), ("assigned", 4))

    def test_balances_work_and_records_history(self):
        self.assign()
        for expected in (7, 4):
            result = self.call(1, "POST", "/tickets", 201, self.sample)
            self.assertEqual(result["assigned_to"], expected)
        events = self.call(1, "GET", "/tickets/1/history", 200)["history"]
        self.assertEqual([e["action"] for e in events], ["created", "assigned_to", "status"])

    def test_completed_work_does_not_count(self):
        self.assign()
        self.resolve()
        self.assertEqual(self.call(1, "POST", "/tickets", 201, self.sample)["assigned_to"], 4)

    def test_reopened_counts(self):
        self.assign()
        self.resolve()
        self.call(1, "PATCH", "/tickets/1/status", 200, {"status": "reopened"})
        self.assertEqual(self.call(1, "POST", "/tickets", 201, self.sample)["assigned_to"], 7)

    def test_no_matching_engineer(self):
        with self.app.app_context():
            self.db.session.execute(text("UPDATE users SET is_active=0 WHERE user_id IN (4,7)"))
            self.db.session.commit()
        self.create()
        row = self.call(1, "GET", "/tickets/1", 200)["ticket"]
        self.assertEqual((row["status"], row["assigned_to"]), ("open", None))

    def test_manual_assignment_without_department(self):
        result = self.call(1, "POST", "/tickets", 201, dict(title="Help", description="Cannot work"))
        self.assertEqual(result["status"], "open")
        self.call(3, "POST", "/tickets/1/assign", 200, {"engineer_id": 4})

    def resolve(self):
        self.call(4, "PATCH", "/tickets/1/status", 200, {"status": "in_progress"})
        return self.call(4, "POST", "/tickets/1/resolve", 200,
                         {"resolution_text": "Updated client and verified connection."})

    def test_similar_private_read_only(self):
        self.create()
        for uid in (None, 6):
            self.call(uid, "POST", "/tickets/similar", 401, self.sample)
        self.assertEqual(self.call(2, "POST", "/tickets/similar", 200, self.sample)["matches"], [])
        hits = self.call(1, "POST", "/tickets/similar", 200, self.sample)["matches"]
        self.assertTrue(hits[0]["possible_duplicate"])
        self.assertEqual(self.call(1, "GET", "/tickets/mine", 200)["count"], 1)

    def test_similar_resolved(self):
        self.assign()
        self.resolve()
        hits = self.call(1, "POST", "/tickets/similar", 200, self.sample)["matches"]
        self.assertFalse(hits[0]["possible_duplicate"])

    def test_similar_input(self):
        self.create()
        self.call(1, "POST", "/tickets/similar", 400, {"title": " "})
        other = {"title":"Printer jam in finance"}
        self.assertEqual(self.call(1, "POST", "/tickets/similar", 200, other)["matches"], [])

    def test_metrics_access(self):
        for uid, code in [(None,401),(1,403),(4,403),(6,401)]:
            self.call(uid, "GET", "/admin/analytics", code)
        self.assertEqual(self.call(3, "GET", "/admin/analytics", 200)["records"], [])

    def test_metrics_latest_resolution(self):
        self.assign()
        self.resolve()
        self.call(1, "POST", "/tickets/1/feedback", 200, {"rating": 2})
        def report():
            rows = self.call(3, "GET", "/admin/analytics", 200)["records"]
            self.assertEqual(len(rows), 1)
            return rows[0]
        self.assertEqual(report()["rating"], 2)
        self.call(1, "PATCH", "/tickets/1/status", 200, {"status":"reopened"})
        self.assertIsNone(report()["minutes"])
        self.assertIsNone(report()["rating"])
        self.resolve()
        self.call(1, "POST", "/tickets/1/feedback", 200, {"rating": 5})
        self.call(1, "PATCH", "/tickets/1/status", 200, {"status":"closed"})
        self.assertEqual(report()["rating"], 5)

    def test_full_lifecycle(self):
        self.assign()
        self.assertEqual(self.call(4, "GET", "/support/tickets", 200)["count"], 1)
        self.resolve()
        self.call(1, "POST", "/tickets/1/feedback", 200, {"rating": 4, "comment": "Thanks"})
        self.call(1, "PATCH", "/tickets/1/status", 200, {"status": "closed"})
        view = self.call(1, "GET", "/tickets/1", 200)
        self.assertEqual(view["ticket"]["status"], "closed")
        self.assertEqual(view["resolutions"][0]["feedback_rating"], 4)
        events = self.call(1, "GET", "/tickets/1/history", 200)["history"]
        self.assertEqual([e["new_value"] for e in events if e["action"] == "status"],
                         ["assigned", "in_progress", "resolved", "closed"])

    def test_reopen_preserves_resolutions(self):
        self.assign()
        self.resolve()
        self.call(1, "POST", "/tickets/1/feedback", 200, {"rating": 2})
        self.call(1, "PATCH", "/tickets/1/status", 200, {"status": "reopened"})
        self.assertIsNone(self.call(1, "GET", "/tickets/1", 200)["ticket"]["resolved_at"])
        self.resolve()
        self.call(1, "POST", "/tickets/1/feedback", 200, {"rating": 5})
        items = self.call(1, "GET", "/tickets/1", 200)["resolutions"]
        self.assertEqual([i["feedback_rating"] for i in items], [2, 5])

    def test_anonymous_and_inactive(self):
        for uid in (None, 6):
            self.call(uid, "POST", "/tickets", 401, self.sample)

    def test_invalid_requests(self):
        for bad in ({"title": " "}, {"description": 0}, {"priority": "urgent"},
                    {"department_id": True}, {"department_id": 99}, {"created_by": 3},
                    {"status": "closed"}, {"assigned_to": 4}):
            self.call(1, "POST", "/tickets", 400, {**self.sample, **bad})
        self.assertEqual(self.call(1, "GET", "/tickets/mine", 200)["count"], 0)

    def test_private_ticket(self):
        self.assign()
        for uid in (2, 5, 7):
            self.call(uid, "GET", "/tickets/1", 404)
            self.call(uid, "GET", "/tickets/1/history", 404)
            self.call(uid, "PATCH", "/tickets/1", 404, {"title": "Other title"})
        self.call(2, "GET", "/tickets/500", 404)

    def test_assignment_permissions(self):
        self.create()
        self.call(1, "POST", "/tickets/1/assign", 403, {"engineer_id": 4})
        self.call(4, "GET", "/admin/engineers", 403)
        rows = self.call(3, "GET", "/admin/engineers", 200)["engineers"]
        self.assertEqual([r["user_id"] for r in rows], [4, 5, 7])
        for uid, status in ((2, 400), (5, 409), (6, 400), (999, 400)):
            self.call(3, "POST", "/tickets/1/assign", status, {"engineer_id": uid})

    def test_reassignment(self):
        self.assign()
        self.call(3, "POST", "/tickets/1/assign", 200, {"engineer_id": 7})
        self.call(4, "GET", "/tickets/1", 404)
        self.call(7, "GET", "/tickets/1", 200)

    def test_edits(self):
        self.assign()
        self.call(1, "PATCH", "/tickets/1", 200, {"title": "VPN offline"})
        self.call(1, "PATCH", "/tickets/1", 403, {"priority": "high"})
        self.call(4, "PATCH", "/tickets/1", 200, {"priority": "high"})
        self.call(4, "PATCH", "/tickets/1", 403, {"description": "overwrite"})
        self.assertEqual(self.call(3, "GET", "/tickets/1", 200)["ticket"]["priority"], "high")

    def test_invalid_transitions(self):
        self.assign()
        self.call(1, "PATCH", "/tickets/1/status", 409, {"status": "closed"})
        self.call(1, "PATCH", "/tickets/1/status", 403, {"status": "in_progress"})
        self.call(4, "POST", "/tickets/1/resolve", 409, {"resolution_text": "Too soon"})
        self.call(1, "POST", "/tickets/1/feedback", 409, {"rating": 5})
        self.call(1, "POST", "/tickets/1/resolve", 403, {"resolution_text": "No"})
        self.assertEqual(self.call(1, "GET", "/tickets/1", 200)["ticket"]["status"], "assigned")

    def test_feedback_rules(self):
        self.assign()
        self.resolve()
        for rating in (0, 6, True, 1.5, "4"):
            self.call(1, "POST", "/tickets/1/feedback", 400, {"rating": rating})
        self.call(3, "POST", "/tickets/1/feedback", 403, {"rating": 4})
        self.call(1, "POST", "/tickets/1/feedback", 200, {"rating": 4})
        self.call(1, "POST", "/tickets/1/feedback", 409, {"rating": 5})

    def test_failed_history_write_rolls_back_ticket(self):
        with self.app.app_context():
            self.db.session.execute(text("DROP TABLE ticket_history"))
            self.db.session.commit()
        self.call(1, "POST", "/tickets", 500, self.sample)
        self.assertEqual(self.call(1, "GET", "/tickets/mine", 200)["count"], 0)


if __name__ == "__main__":
    unittest.main()
