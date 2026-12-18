"""Module 4: Academic Information"""
from flask import Blueprint, request, jsonify
from common.db import get_db
from common.auth_utils import login_required, current_user_id
from common.constants import EDUCATION_LEVELS

bp = Blueprint("academic", __name__, url_prefix="/api/profile/academic")


@bp.get("")
@login_required
def get_academic():
    row = get_db().execute("SELECT * FROM academic_info WHERE user_id=?",
                           (current_user_id(),)).fetchone()
    return jsonify(dict(row) if row else {})


@bp.put("")
@login_required
def save_academic():
    d = request.get_json(silent=True) or {}
    if d.get("education_level") not in EDUCATION_LEVELS:
        return jsonify(error=f"education_level must be one of {sorted(EDUCATION_LEVELS)}"), 400
    try:
        pct = float(d.get("percentage"))
    except (TypeError, ValueError):
        return jsonify(error="percentage must be a number"), 400
    if not 0 <= pct <= 100:
        return jsonify(error="percentage must be between 0 and 100"), 400
    year = d.get("current_year")
    if year not in (None, ""):
        try:
            year = int(year)
        except (TypeError, ValueError):
            return jsonify(error="current_year must be a whole number"), 400
        if year < 1:
            return jsonify(error="current_year must be 1 or more"), 400
    else:
        year = None
    db = get_db()
    db.execute("""INSERT INTO academic_info
        (user_id,education_level,institution,course,current_year,percentage)
        VALUES (?,?,?,?,?,?)
        ON CONFLICT(user_id) DO UPDATE SET
        education_level=excluded.education_level, institution=excluded.institution,
        course=excluded.course, current_year=excluded.current_year,
        percentage=excluded.percentage""",
        (current_user_id(), d["education_level"], d.get("institution"),
         d.get("course"), year, pct))
    db.commit()
    return jsonify(message="Academic information saved")
