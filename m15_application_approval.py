"""Module 15: Application Approval (admin)
Admin works through submitted applications: start review, then approve or reject.
Rules: approval needs every required document Verified; rejection needs a reason;
a decided application cannot be changed."""
from flask import Blueprint, request, jsonify
from common.db import get_db
from common.auth_utils import admin_required, current_user_id
from common.constants import APPLICATION_STATUSES
from common.eligibility import check_scholarship, load_profile
from common.workflow import change_status, TransitionError, document_checklist, approval_blockers

bp = Blueprint("approval", __name__, url_prefix="/api/approval")

_SELECT = ("SELECT a.*, s.name AS scholarship, s.amount, u.name AS student_name, u.email AS student_email "
           "FROM applications a JOIN scholarships s ON s.id=a.scholarship_id JOIN users u ON u.id=a.user_id")


def doc_status_for(db, a):
    """{doc_type: status or 'Missing'} for the scholarship's required documents."""
    return {i["doc_type"]: i["status"] or "Missing" for i in document_checklist(db, a["user_id"], a["scholarship_id"])}


def serialize(db, a):
    docs = doc_status_for(db, a)
    p, ac = load_profile(db, a["user_id"])
    return {"application_id": a["id"], "status": a["status"], "match_score": a["match_score"],
            "scholarship": a["scholarship"], "amount": a["amount"], "remarks": a["remarks"] or "",
            "student": {"id": a["user_id"], "name": a["student_name"], "email": a["student_email"],
                        "percentage": ac.get("percentage"), "family_income": p.get("family_income"),
                        "category": p.get("category")},
            "documents": docs,
            "all_documents_verified": all(v == "Verified" for v in docs.values()),
            "submitted_at": a["submitted_at"]}


@bp.get("/queue")
@admin_required
def queue():
    """?status=Submitted (default) | Under Review | Approved | Rejected | Withdrawn"""
    status = request.args.get("status", "Submitted")
    if status not in APPLICATION_STATUSES:
        return jsonify(error=f"status must be one of {list(APPLICATION_STATUSES)}"), 400
    db = get_db()
    rows = db.execute(_SELECT + " WHERE a.status=? ORDER BY a.match_score DESC, a.submitted_at", (status,)).fetchall()
    return jsonify([serialize(db, a) for a in rows])


@bp.get("/<int:app_id>")
@admin_required
def detail(app_id):
    """Full review sheet: profile, live eligibility re-check, documents, history."""
    db = get_db()
    a = db.execute(_SELECT + " WHERE a.id=?", (app_id,)).fetchone()
    if a is None:
        return jsonify(error="Application not found"), 404
    p, ac = load_profile(db, a["user_id"])
    s = db.execute("SELECT * FROM scholarships WHERE id=?", (a["scholarship_id"],)).fetchone()
    c = db.execute("SELECT * FROM eligibility_criteria WHERE scholarship_id=?", (s["id"],)).fetchone()
    ev = check_scholarship(s, c, p, ac)
    hist = db.execute("SELECT status, note, changed_by, changed_at FROM status_history "
                      "WHERE application_id=? ORDER BY id", (app_id,)).fetchall()
    blockers = approval_blockers(document_checklist(db, a["user_id"], a["scholarship_id"]))
    return jsonify(**serialize(db, a), personal_info=p, academic_info=ac,
                   eligibility={"eligible": ev["eligible"], "reasons": ev["reasons"]},
                   approval_blockers=blockers, history=[dict(h) for h in hist])


@bp.post("/<int:app_id>/review")
@admin_required
def start_review(app_id):
    db = get_db()
    a = db.execute("SELECT status FROM applications WHERE id=?", (app_id,)).fetchone()
    if a is None:
        return jsonify(error="Application not found"), 404
    if a["status"] != "Submitted":
        return jsonify(error=f"Only 'Submitted' applications can move to review (now '{a['status']}')"), 400
    try:
        change_status(db, app_id, "Under Review", note="Admin started review", by=current_user_id())
    except TransitionError as e:
        db.rollback()
        return jsonify(error=str(e)), 400
    db.commit()
    return jsonify(message="Application is now under review", status="Under Review")


@bp.post("/<int:app_id>/decide")
@admin_required
def decide(app_id):
    """Body: {"decision": "approve" | "reject", "remarks": "..."}"""
    d = request.get_json(silent=True) or {}
    decision = (d.get("decision") or "").lower()
    remarks = (d.get("remarks") or "").strip()
    db = get_db()
    a = db.execute(_SELECT + " WHERE a.id=?", (app_id,)).fetchone()
    if a is None:
        return jsonify(error="Application not found"), 404
    if a["status"] in ("Approved", "Rejected"):
        return jsonify(error=f"Already {a['status'].lower()}; decision is final"), 400
    if a["status"] not in ("Submitted", "Under Review"):
        return jsonify(error=f"Cannot decide an application in status '{a['status']}'"), 400

    if decision == "approve":
        docs = doc_status_for(db, a)
        not_ok = {k: v for k, v in docs.items() if v != "Verified"}
        if not_ok:
            return jsonify(error="All required documents must be verified first",
                           documents_pending=not_ok,
                           blockers=approval_blockers(document_checklist(db, a["user_id"], a["scholarship_id"]))), 400
        new, note = "Approved", remarks or "Approved by admin"
    elif decision == "reject":
        if not remarks:
            return jsonify(error="A reason is required to reject an application"), 400
        new, note = "Rejected", remarks
    else:
        return jsonify(error="decision must be 'approve' or 'reject'"), 400
    try:
        change_status(db, app_id, new, note=note, by=current_user_id(), remarks=remarks)
    except TransitionError as e:
        db.rollback()
        return jsonify(error=str(e)), 409
    db.commit()
    a = db.execute(_SELECT + " WHERE a.id=?", (app_id,)).fetchone()
    return jsonify(message=f"Application {new.lower()}", application=serialize(db, a))
