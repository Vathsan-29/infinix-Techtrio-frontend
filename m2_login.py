"""Module 2: Login / logout (students and admins share one login)"""
from flask import Blueprint, request, jsonify, session
from werkzeug.security import check_password_hash
from common.db import get_db
from common.auth_utils import login_required, current_user

bp = Blueprint("login", __name__, url_prefix="/api")


@bp.post("/login")
def login():
    d = request.get_json(silent=True) or {}
    email = (d.get("email") or "").strip().lower()
    password = d.get("password") or ""
    user = get_db().execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
    if not user or not check_password_hash(user["password_hash"], str(password)):
        return jsonify(error="Invalid email or password"), 401
    session.clear()
    session["user_id"] = user["id"]      # role is NOT cached; it is read from the DB per request
    session.permanent = True
    return jsonify(message="Login successful", name=user["name"], role=user["role"])


@bp.post("/logout")
def logout():
    session.clear()
    return jsonify(message="Logged out")


@bp.get("/me")
@login_required
def me():
    return jsonify(dict(current_user()))
