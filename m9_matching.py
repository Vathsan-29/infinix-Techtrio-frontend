"""Module 9: Scholarship Matching.
Ranks every open scholarship for the logged-in student (eligible first, best score first),
including WHY a scholarship is not a match. Uses the shared engine, so results always agree
with Module 8 and with the checks Module 11 makes at application time."""
from flask import Blueprint, jsonify
from common.db import get_db
from common.auth_utils import login_required, current_user_id
from common.eligibility import match_all, recommend, check_scholarship, load_profile

bp = Blueprint("matching", __name__, url_prefix="/api/matching")


@bp.get("/all")
@login_required
def all_matches():
    """Every open scholarship with eligible / not eligible, score and reasons."""
    return jsonify(match_all(get_db(), current_user_id()))


@bp.get("/recommendations")
@login_required
def top_matches():
    return jsonify(recommend(get_db(), current_user_id()))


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
    return jsonify(scholarship=s["name"], eligible=ev["eligible"], status=ev["status"],
                   score=ev["score"], reasons=ev["reasons"], can_apply=ev["can_apply"])
