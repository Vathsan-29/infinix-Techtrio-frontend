"""Module 12: Document Verification (admin)
Admin reviews uploaded documents: view the file, mark Verified or Rejected (with remarks).
An automatic pre-check flags corrupt / mismatched files. Also where admins configure which
document types each scholarship requires."""
import os
from flask import Blueprint, request, jsonify, send_file
from common.db import get_db
from common.auth_utils import admin_required, current_user_id
from common.constants import DOC_TYPES
from common.workflow import now_iso
from modules.m11_document_upload import FILE_TYPES, doc_path

bp = Blueprint("verify", __name__)


def auto_check(doc):
    """Problems found automatically (empty list = looks fine)."""
    path = doc_path(doc)
    if not os.path.exists(path):
        return ["File missing from storage"]
    problems = []
    if os.path.getsize(path) == 0:
        problems.append("File is empty")
    ext = doc["stored_name"].rsplit(".", 1)[-1].lower()
    with open(path, "rb") as fh:
        head = fh.read(16)
    if not any(head.startswith(sig) for sig in FILE_TYPES.get(ext, (None, ()))[1]):
        problems.append(f"Content does not look like a real .{ext} file")
    return problems


def serialize(d):
    return {"id": d["id"], "student_id": d["user_id"], "student": d["student_name"],
            "doc_type": d["doc_type"], "filename": d["original_name"], "status": d["status"],
            "remarks": d["remarks"] or "", "uploaded_at": d["uploaded_at"],
            "auto_check_problems": auto_check(d)}


_SELECT = "SELECT d.*, u.name AS student_name FROM documents d JOIN users u ON u.id=d.user_id"


@bp.get("/api/verification/pending")
@admin_required
def pending_documents():
    rows = get_db().execute(_SELECT + " WHERE d.status='Pending' ORDER BY d.uploaded_at").fetchall()
    return jsonify([serialize(r) for r in rows])


@bp.get("/api/verification/student/<int:student_id>")
@admin_required
def student_documents(student_id):
    rows = get_db().execute(_SELECT + " WHERE d.user_id=? ORDER BY d.doc_type", (student_id,)).fetchall()
    return jsonify([serialize(r) for r in rows])


@bp.get("/api/verification/<int:doc_id>/file")
@admin_required
def view_file(doc_id):
    row = get_db().execute("SELECT * FROM documents WHERE id=?", (doc_id,)).fetchone()
    if row is None or not os.path.exists(doc_path(row)):
        return jsonify(error="File missing"), 404
    return send_file(doc_path(row), mimetype=row["mime_type"], download_name=row["original_name"])


@bp.post("/api/verification/<int:doc_id>")
@admin_required
def decide(doc_id):
    """Body: {"action": "verify" | "reject", "remarks": "..."}  (remarks mandatory on reject)"""
    d = request.get_json(silent=True) or {}
    action = (d.get("action") or "").lower()
    remarks = (d.get("remarks") or "").strip()
    db = get_db()
    doc = db.execute(_SELECT + " WHERE d.id=?", (doc_id,)).fetchone()
    if doc is None:
        return jsonify(error="Document not found"), 404
    if action == "verify":
        problems = auto_check(doc)
        if problems:
            return jsonify(error="Cannot verify: " + "; ".join(problems)), 400
        status = "Verified"
    elif action == "reject":
        if not remarks:
            return jsonify(error="Remarks are required when rejecting"), 400
        status = "Rejected"
    else:
        return jsonify(error="action must be 'verify' or 'reject'"), 400
    db.execute("UPDATE documents SET status=?, remarks=?, reviewed_by=?, reviewed_at=? WHERE id=?",
               (status, remarks or None, current_user_id(), now_iso(), doc_id))
    db.commit()
    doc = db.execute(_SELECT + " WHERE d.id=?", (doc_id,)).fetchone()
    return jsonify(message=f"Document {status.lower()}", document=serialize(doc))


# ---- which documents each scholarship requires -------------------------------------------
@bp.get("/api/admin/scholarships/<int:sid>/required-documents")
@admin_required
def get_required(sid):
    rows = get_db().execute("SELECT doc_type FROM scholarship_documents WHERE scholarship_id=? "
                            "ORDER BY doc_type", (sid,)).fetchall()
    return jsonify([r["doc_type"] for r in rows])


@bp.put("/api/admin/scholarships/<int:sid>/required-documents")
@admin_required
def set_required(sid):
    """Body: {"doc_types": ["marksheet", "income_certificate"]} - replaces the whole list."""
    types = (request.get_json(silent=True) or {}).get("doc_types")
    if not isinstance(types, list):
        return jsonify(error="doc_types must be a list"), 400
    bad = [t for t in types if t not in DOC_TYPES]
    if bad:
        return jsonify(error=f"Unknown document types {bad}; choose from {sorted(DOC_TYPES)}"), 400
    db = get_db()
    if not db.execute("SELECT 1 FROM scholarships WHERE id=?", (sid,)).fetchone():
        return jsonify(error="Scholarship not found"), 404
    db.execute("DELETE FROM scholarship_documents WHERE scholarship_id=?", (sid,))
    db.executemany("INSERT INTO scholarship_documents(scholarship_id,doc_type) VALUES (?,?)",
                   [(sid, t) for t in sorted(set(types))])
    db.commit()
    return jsonify(message="Required documents saved", doc_types=sorted(set(types)))
