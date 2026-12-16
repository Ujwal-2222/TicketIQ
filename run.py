from flask import Flask, jsonify
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import text
from config import Config

app = Flask(__name__)
app.config.from_object(Config)

db = SQLAlchemy(app)


@app.get("/")
def home():
    return jsonify({
        "application": "TicketIQ",
        "message": "Welcome to TicketIQ",
        "version": "1.0.0"
    })


@app.get("/health")
def health():
    return jsonify({
        "status": "healthy"
    }), 200


@app.get("/departments")
def get_departments():
    query = text("""
        SELECT department_id, department_name, description
        FROM departments
        ORDER BY department_id
    """)

    result = db.session.execute(query)

    departments = [
        dict(row) for row in result.mappings()
    ]

    return jsonify({
        "success": True,
        "count": len(departments),
        "departments": departments
    }), 200


if __name__ == "__main__":
    app.run(debug=True)