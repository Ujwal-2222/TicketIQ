from flask import Flask, jsonify, request, session
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from werkzeug.security import generate_password_hash, check_password_hash
from authorization import register_authorization
from config import Config
import re

app = Flask(__name__)
app.config.from_object(Config)

db = SQLAlchemy(app)

register_authorization(app, db)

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

@app.post("/register")
def register():
    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify({
            "success": False,
            "message": "Invalid JSON data"
        }), 400

    full_name = data.get("full_name")
    email = data.get("email")
    password = data.get("password")

    # Validate input types
    if not all(isinstance(value, str) for value in
               (full_name, email, password)):
        return jsonify({
            "success": False,
            "message": "All fields are required"
        }), 400

    full_name = full_name.strip()
    email = email.strip().lower()

    # Validate required fields
    if not full_name or not email or not password.strip():
        return jsonify({
            "success": False,
            "message": "All fields are required"
        }), 400

    if len(full_name) > 100 or len(email) > 255:
        return jsonify({
            "success": False,
            "message": "Name or email is too long"
        }), 400

    # Validate email format
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        return jsonify({
            "success": False,
            "message": "Invalid email address"
        }), 400

    # Validate password length
    if not 15 <= len(password) <= 128:
        return jsonify({
            "success": False,
            "message": "Password must contain 15 to 128 characters"
        }), 400

    try:
        # Check for duplicate email
        query = text("""
            SELECT user_id
            FROM users
            WHERE email = :email
        """)

        existing_user = db.session.execute(
            query, {"email": email}
        ).first()

        if existing_user:
            return jsonify({
                "success": False,
                "message": "Email already registered"
            }), 409

        # Hash the password
        hashed_password = generate_password_hash(password)

        # Insert user into MySQL
        insert_query = text("""
            INSERT INTO users
            (full_name, email, password_hash, role)
            VALUES
            (:full_name, :email, :password_hash, 'employee')
        """)

        db.session.execute(insert_query, {
            "full_name": full_name,
            "email": email,
            "password_hash": hashed_password
        })

        db.session.commit()

        return jsonify({
            "success": True,
            "message": "User registered successfully"
        }), 201

    except IntegrityError:
        db.session.rollback()

        return jsonify({
            "success": False,
            "message": "Registration conflicts with existing data"
        }), 409

    except SQLAlchemyError:
        db.session.rollback()

        return jsonify({
            "success": False,
            "message": "Database operation failed"
        }), 500

    
@app.post("/login")
def login():
    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify({
            "success": False,
            "message": "Invalid JSON data"
        }), 400

    email = data.get("email")
    password = data.get("password")

    if not isinstance(email, str) or not isinstance(password, str):
        return jsonify({
            "success": False,
            "message": "Email and password are required"
        }), 400

    email = email.strip().lower()

    if not email or not password:
        return jsonify({
            "success": False,
            "message": "Email and password are required"
        }), 400

    try:
        query = text("""
            SELECT user_id, full_name, email,
                   password_hash, role, is_active
            FROM users
            WHERE email = :email
        """)

        user = db.session.execute(
            query, {"email": email}
        ).mappings().first()

        if (
            not user
            or not check_password_hash(
                user["password_hash"], password
            )
            or not user["is_active"]
        ):
            return jsonify({
                "success": False,
                "message": "Invalid email or password"
            }), 401

        session.clear()
        session.permanent = True
        session["user_id"] = user["user_id"]

        return jsonify({
            "success": True,
            "message": "Login successful",
            "user": {
                "user_id": user["user_id"],
                "full_name": user["full_name"],
                "email": user["email"],
                "role": user["role"]
            }
        }), 200

    except SQLAlchemyError:
        db.session.rollback()

        return jsonify({
            "success": False,
            "message": "Database operation failed"
        }), 500


@app.get("/profile")
def profile():
    user_id = session.get("user_id")

    if user_id is None:
        return jsonify({
            "success": False,
            "message": "Please login first"
        }), 401

    try:
        query = text("""
            SELECT user_id, full_name, email,
                   role, department_id, created_at
            FROM users
            WHERE user_id = :user_id
            AND is_active = 1
        """)

        user = db.session.execute(
            query, {"user_id": user_id}
        ).mappings().first()

        if user is None:
            session.clear()

            return jsonify({
                "success": False,
                "message": "Session invalid"
            }), 401

        return jsonify({
            "success": True,
            "message": "Profile retrieved successfully",
            "user": dict(user)
        }), 200

    except SQLAlchemyError:
        db.session.rollback()

        return jsonify({
            "success": False,
            "message": "Database operation failed"
        }), 500


@app.post("/logout")
def logout():
    if "user_id" not in session:
        return jsonify({
            "success": False,
            "message": "No active session"
        }), 401

    session.clear()

    return jsonify({
        "success": True,
        "message": "Logged out successfully"
    }), 200


if __name__ == "__main__":
    app.run(port=5001, debug=False)