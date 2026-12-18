"""Module 3: Personal Information"""
from datetime import date
from flask import Blueprint, request, jsonify
from common.db import get_db
from common.auth_utils import login_required, current_user_id
from common.constants import CATEGORIES, GENDERS

bp = Blueprint("personal", __name__, url_prefix="/api/profile/personal")


def validate(d):
    """Return (error, cleaned_income)."""
    if d.get("dob"):
        try:
            if date.fromisoformat(d["dob"]) > date.today():
                return "dob cannot be in the future", None
        except (ValueError, TypeError):
            return "dob must be YYYY-MM-DD", None
    if d.get("gender") and d["gender"] not in GENDERS:
        return f"gender must be one of {sorted(GENDERS)}", None
    if d.get("category") and d["category"] not in CATEGORIES:
        return f"category must be one of {sorted(CATEGORIES)}", None
    income = None
    if d.get("family_income") not in (None, ""):
        try:
            income = float(d["family_income"])
        except (TypeError, ValueError):
            return "family_income must be a number", None
        if income < 0:
            return "family_income cannot be negative", None
    return None, income


@bp.get("")
@login_required
def get_personal():
    row = get_db().execute("SELECT * FROM personal_info WHERE user_id=?",
                           (current_user_id(),)).fetchone()
    return jsonify(dict(row) if row else {})


@bp.put("")
@login_required
def save_personal():
    d = request.get_json(silent=True) or {}
    err, income = validate(d)
    if err:
        return jsonify(error=err), 400
    db = get_db()
    db.execute("""INSERT INTO personal_info
        (user_id,full_name,dob,gender,category,phone,address,state,family_income,has_disability)
        VALUES (?,?,?,?,?,?,?,?,?,?)
        ON CONFLICT(user_id) DO UPDATE SET
        full_name=excluded.full_name, dob=excluded.dob, gender=excluded.gender,
        category=excluded.category, phone=excluded.phone, address=excluded.address,
        state=excluded.state, family_income=excluded.family_income,
        has_disability=excluded.has_disability""",
        (current_user_id(), d.get("full_name"), d.get("dob") or None, d.get("gender") or None,
         d.get("category") or None, d.get("phone"), d.get("address"),
         (d.get("state") or "").strip() or None, income, 1 if d.get("has_disability") else 0))
    db.commit()
    return jsonify(message="Personal information saved")
