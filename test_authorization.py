"""Run with python -m unittest -v test_authorization in the project folder.
The temporary database is created in memory. No MySQL credentials are used.
"""
import secrets
import unittest

from flask import Flask
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import text

from authorization import register_authorization


class AccessTests(unittest.TestCase):
    def _close_test_database(self, app):
        with app.app_context():
            self.db.session.remove()
            self.db.engine.dispose()

    def setUp(self):
        app = Flask(__name__)
        app.config.update(TESTING=True, SECRET_KEY=secrets.token_hex(32),
                          SQLALCHEMY_DATABASE_URI="sqlite:///:memory:")
        self.db = SQLAlchemy(app)
        self.addCleanup(self._close_test_database, app)
        register_authorization(app, self.db)
        self.client = app.test_client()
        self.app = app
        with app.app_context():
            for sql in (
                "CREATE TABLE users(user_id INTEGER PRIMARY KEY, role TEXT, is_active INTEGER)",
                "CREATE TABLE tickets(ticket_id INTEGER PRIMARY KEY, title TEXT, priority TEXT, "
                "status TEXT, created_at TEXT, created_by INTEGER, assigned_to INTEGER)",
                "INSERT INTO users VALUES (1,'employee',1),(2,'support_engineer',1),"
                "(3,'admin',1),(4,'support_engineer',1),(5,'employee',0)",
                "INSERT INTO tickets(ticket_id,created_by,assigned_to) VALUES "
                "(10,1,2),(11,3,4),(12,1,NULL)"
            ):
                self.db.session.execute(text(sql))
            self.db.session.commit()

    def sign_in_as(self, user_id):
        # Simulate an authenticated session to isolate authorization from login.
        with self.client.session_transaction() as s:
            s["user_id"] = user_id

    def test_anonymous(self):
        for url in ("/tickets/mine", "/support/tickets", "/admin/summary"):
            self.assertEqual(self.client.get(url).status_code, 401)

    def test_employee(self):
        self.sign_in_as(1)
        data = self.client.get("/tickets/mine?user_id=3").get_json()
        self.assertEqual([t["ticket_id"] for t in data["tickets"]], [12, 10])
        self.assertEqual(self.client.get("/support/tickets").status_code, 403)
        self.assertEqual(self.client.get("/admin/summary?role=admin").status_code, 403)

    def test_engineer(self):
        self.sign_in_as(2)
        data = self.client.get("/support/tickets?assigned_to=4").get_json()
        self.assertEqual([t["ticket_id"] for t in data["tickets"]], [10])
        self.assertEqual(self.client.get("/admin/summary").status_code, 403)
        self.assertEqual(self.client.get("/tickets/mine").get_json()["count"], 0)

    def test_admin(self):
        self.sign_in_as(3)
        self.assertEqual(self.client.get("/tickets/mine").get_json()["count"], 1)
        self.assertEqual(self.client.get("/support/tickets").get_json()["count"], 3)
        counts = self.client.get("/admin/summary").get_json()["active_users_by_role"]
        self.assertEqual(counts, {"employee": 1, "support_engineer": 2, "admin": 1})

    def test_inactive_or_deleted(self):
        for uid in (5, 999):
            self.sign_in_as(uid)
            self.assertEqual(self.client.get("/tickets/mine").status_code, 401)
            with self.client.session_transaction() as s:
                self.assertNotIn("user_id", s)

    def test_role_change_applies_immediately(self):
        self.sign_in_as(3)
        self.assertEqual(self.client.get("/admin/summary").status_code, 200)
        with self.app.app_context():
            self.db.session.execute(text("UPDATE users SET role='employee' WHERE user_id=3"))
            self.db.session.commit()
        self.assertEqual(self.client.get("/admin/summary").status_code, 403)


if __name__ == "__main__":
    unittest.main()
