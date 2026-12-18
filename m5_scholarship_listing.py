"""Module 5: Scholarship Listing (browse / search for students)"""
from datetime import date
from flask import Blueprint, request, jsonify
from common.db import get_db
from common.auth_utils import login_required

bp = Blueprint("listing", __name__, url_prefix="/api/scholarships")


@bp.get("")
@login_required
def list_scholarships():
    q = (request.args.get("q") or "").strip()
    sql = "SELECT * FROM scholarships WHERE is_active=1 AND (deadline IS NULL OR deadline>=?)"
    params = [date.today().isoformat()]
    if q:
        sql += " AND (name LIKE ? OR provider LIKE ? OR description LIKE ?)"
        params += [f"%{q}%"] * 3
    sql += " ORDER BY deadline IS NULL, deadline"
    rows = get_db().execute(sql, params).fetchall()
    return jsonify([dict(r) for r in rows])


@bp.get("/<int:sid>")
@login_required
def scholarship_detail(sid):
    db = get_db()
    s = db.execute("SELECT * FROM scholarships WHERE id=? AND is_active=1", (sid,)).fetchone()
    if not s:
        return jsonify(error="Scholarship not found"), 404
    c = db.execute("SELECT * FROM eligibility_criteria WHERE scholarship_id=?", (sid,)).fetchone()
    docs = [r["doc_type"] for r in db.execute(
        "SELECT doc_type FROM scholarship_documents WHERE scholarship_id=? ORDER BY doc_type", (sid,))]
    return jsonify(scholarship=dict(s), criteria=dict(c) if c else None, required_documents=docs)
