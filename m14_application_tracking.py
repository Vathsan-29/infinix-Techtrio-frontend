"""Module 14: Application Tracking
Students see all their applications and a status timeline for each one (admins can open any)."""
from flask import Blueprint, request, jsonify
from common.db import get_db
from common.auth_utils import login_required, current_user, current_user_id
from common.workflow import change_status, TransitionError

bp = Blueprint("track", __name__, url_prefix="/api/applications")

_SELECT = ("SELECT a.*, s.name AS scholarship, s.amount FROM applications a "
           "JOIN scholarships s ON s.id=a.scholarship_id")


def summary(a):
    return {"application_id": a["id"], "scholarship": a["scholarship"], "amount": a["amount"],
            "status": a["status"], "remarks": a["remarks"] or "", "match_score": a["match_score"],
            "submitted_at": a["submitted_at"], "last_updated": a["updated_at"]}


@bp.get("")
@login_required
def my_applications():
    rows = get_db().execute(_SELECT + " WHERE a.user_id=? ORDER BY a.updated_at DESC, a.id DESC",
                            (current_user_id(),)).fetchall()
    return jsonify([summary(a) for a in rows])


@bp.get("/summary")
@login_required
def counts():
    rows = get_db().execute("SELECT status, COUNT(*) n FROM applications WHERE user_id=? GROUP BY status",
                            (current_user_id(),)).fetchall()
    by = {r["status"]: r["n"] for r in rows}
    return jsonify(total=sum(by.values()), by_status=by)


@bp.get("/<int:app_id>")
@login_required
def application_detail(app_id):
    user = current_user()
    db = get_db()
    a = db.execute(_SELECT + " WHERE a.id=?", (app_id,)).fetchone()
    if a is None or (a["user_id"] != user["id"] and user["role"] != "admin"):
        return jsonify(error="Application not found"), 404
    history = db.execute("SELECT status, note, changed_at FROM status_history "
                         "WHERE application_id=? ORDER BY id", (app_id,)).fetchall()
    reached = {h["status"] for h in history}
    decided = a["status"] in ("Approved", "Rejected")
    progress = [
        {"stage": "Submitted", "done": "Submitted" in reached},
        {"stage": "Under Review", "done": "Under Review" in reached or decided},
        {"stage": "Decision", "done": decided, "outcome": a["status"] if decided else None},
    ]
    return jsonify(**summary(a), progress=progress,
                   timeline=[{"status": h["status"], "note": h["note"], "at": h["changed_at"]} for h in history])


@bp.post("/<int:app_id>/withdraw")
@login_required
def withdraw(app_id):
    uid = current_user_id()
    db = get_db()
    if not db.execute("SELECT 1 FROM applications WHERE id=? AND user_id=?", (app_id, uid)).fetchone():
        return jsonify(error="Application not found"), 404
    reason = ((request.get_json(silent=True) or {}).get("reason") or "").strip()
    try:
        change_status(db, app_id, "Withdrawn", note=reason or "Withdrawn by student", by=uid)
    except TransitionError as e:
        db.rollback()
        return jsonify(error=str(e)), 409
    db.commit()
    return jsonify(message="Application withdrawn", status="Withdrawn")
