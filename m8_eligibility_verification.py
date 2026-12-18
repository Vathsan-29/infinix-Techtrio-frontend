"""Module 8: Eligibility Verification (student-facing check + recommendations).
All logic lives in common/eligibility.py, shared with Modules 9 and 11."""
from flask import Blueprint, jsonify
from common.db import get_db
from common.auth_utils import login_required, current_user_id
from common.eligibility import check_scholarship, load_profile, recommend

bp = Blueprint("eligibility", __name__, url_prefix="/api/eligibility")


@bp.get("/check/<int:sid>")
@login_required
def check_one(sid):
    db = get_db()
    s = db.execute("SELECT * FROM scholarships WHERE id=? AND is_active=1", (sid,)).fetchone()
    if not s:
        return jsonify(error="Scholarship not found"), 404
    c = db.execute("SELECT * FROM eligibility_criteria WHERE scholarship_id=?", (sid,)).fetchone()
    p, a = load_profile(db, current_user_id())
    ev = check_scholarship(s, c, p, a)
    return jsonify(scholarship_id=sid, name=s["name"], eligible=ev["eligible"],
                   status=ev["status"], open=ev["open"], can_apply=ev["can_apply"],
                   score=ev["score"], reasons=ev["reasons"])


@bp.get("/recommendations")
@login_required
def recommendations():
    # plain ranked list (your original contract); the richer object is at /api/matching/recommendations
    return jsonify(recommend(get_db(), current_user_id())["recommendations"])
