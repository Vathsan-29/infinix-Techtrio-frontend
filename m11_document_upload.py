"""Module 11: Document Upload
Students upload supporting documents (marksheet, income certificate, ...). Validates type, size and
file signature, stores per student under a random name. Re-uploading the same document type replaces
the old copy and resets it to 'Pending' verification."""
import os
import uuid
from flask import Blueprint, request, jsonify, current_app, send_file
from werkzeug.utils import secure_filename
from common.db import get_db
from common.auth_utils import login_required, current_user, current_user_id
from common.constants import DOC_TYPES
from common.workflow import now_iso, document_checklist, ACTIVE_STATUSES

bp = Blueprint("upload", __name__, url_prefix="/api/documents")

# extension -> (mime, accepted file signatures)
FILE_TYPES = {
    "pdf": ("application/pdf", (b"%PDF",)),
    "png": ("image/png", (b"\x89PNG\r\n\x1a\n",)),
    "jpg": ("image/jpeg", (b"\xff\xd8\xff",)),
    "jpeg": ("image/jpeg", (b"\xff\xd8\xff",)),
}


def serialize_doc(d):
    return {"id": d["id"], "doc_type": d["doc_type"], "filename": d["original_name"],
            "status": d["status"], "remarks": d["remarks"] or "", "uploaded_at": d["uploaded_at"]}


def doc_path(row):
    return os.path.join(current_app.config["UPLOAD_FOLDER"], str(row["user_id"]), row["stored_name"])


def remove_file(row):
    try:
        os.remove(doc_path(row))
    except FileNotFoundError:
        pass


@bp.post("")
@login_required
def upload_document():
    """multipart/form-data: doc_type (text) + file."""
    uid = current_user_id()
    doc_type = (request.form.get("doc_type") or "").strip().lower().replace(" ", "_")
    f = request.files.get("file")
    if not doc_type:
        return jsonify(error="doc_type is required (e.g. marksheet)"), 400
    if doc_type not in DOC_TYPES:
        return jsonify(error=f"doc_type must be one of {sorted(DOC_TYPES)}"), 400
    if f is None or not f.filename:
        return jsonify(error="No file provided"), 400
    original = secure_filename(f.filename) or "document"
    ext = original.rsplit(".", 1)[-1].lower() if "." in original else ""
    if ext not in FILE_TYPES:
        return jsonify(error=f"Only {', '.join(sorted(FILE_TYPES))} files are allowed"), 400
    limit = current_app.config["MAX_DOCUMENT_BYTES"]
    data = f.read(limit + 1)
    if not data:
        return jsonify(error="File is empty"), 400
    if len(data) > limit:
        return jsonify(error=f"File exceeds the {limit // (1024 * 1024)} MB limit"), 400
    mime, sigs = FILE_TYPES[ext]
    if not any(data.startswith(s) for s in sigs):
        return jsonify(error=f"Content does not look like a real .{ext} file"), 400

    folder = os.path.join(current_app.config["UPLOAD_FOLDER"], str(uid))
    os.makedirs(folder, exist_ok=True)
    stored = f"{doc_type}_{uuid.uuid4().hex[:8]}.{ext}"
    full = os.path.join(folder, stored)
    with open(full, "wb") as fh:
        fh.write(data)

    db = get_db()
    old = db.execute("SELECT * FROM documents WHERE user_id=? AND doc_type=?", (uid, doc_type)).fetchone()
    try:
        now = now_iso()
        if old:
            db.execute("""UPDATE documents SET original_name=?, stored_name=?, mime_type=?, size_bytes=?,
                          status='Pending', remarks=NULL, uploaded_at=?, reviewed_by=NULL, reviewed_at=NULL
                          WHERE id=?""", (original, stored, mime, len(data), now, old["id"]))
            did = old["id"]
        else:
            did = db.execute("""INSERT INTO documents(user_id,doc_type,original_name,stored_name,mime_type,size_bytes,uploaded_at)
                                VALUES (?,?,?,?,?,?,?)""", (uid, doc_type, original, stored, mime, len(data), now)).lastrowid
        db.commit()
    except Exception:
        db.rollback()
        os.remove(full)
        raise
    if old:
        remove_file(old)         # only after the DB points at the new file
    row = db.execute("SELECT * FROM documents WHERE id=?", (did,)).fetchone()
    return jsonify(message="Uploaded - awaiting verification", document=serialize_doc(row)), 201


@bp.get("")
@login_required
def my_documents():
    rows = get_db().execute("SELECT * FROM documents WHERE user_id=? ORDER BY doc_type",
                            (current_user_id(),)).fetchall()
    return jsonify([serialize_doc(r) for r in rows])


@bp.get("/types")
@login_required
def doc_types():
    return jsonify(sorted(DOC_TYPES))


@bp.get("/checklist/<int:sid>")
@login_required
def checklist(sid):
    """Documents a scholarship needs and this student's status for each."""
    db = get_db()
    if not db.execute("SELECT 1 FROM scholarships WHERE id=? AND is_active=1", (sid,)).fetchone():
        return jsonify(error="Scholarship not found"), 404
    return jsonify(document_checklist(db, current_user_id(), sid))


@bp.get("/<int:did>/download")
@login_required
def download_own(did):
    row = get_db().execute("SELECT * FROM documents WHERE id=? AND user_id=?", (did, current_user_id())).fetchone()
    if row is None or not os.path.exists(doc_path(row)):
        return jsonify(error="Document not found"), 404
    return send_file(doc_path(row), mimetype=row["mime_type"], as_attachment=True,
                     download_name=row["original_name"])


@bp.delete("/<int:did>")
@login_required
def delete_document(did):
    uid = current_user_id()
    db = get_db()
    row = db.execute("SELECT * FROM documents WHERE id=? AND user_id=?", (did, uid)).fetchone()
    if row is None:
        return jsonify(error="Document not found"), 404
    if row["status"] == "Verified":
        return jsonify(error="Verified documents cannot be deleted; upload a replacement instead"), 400
    in_use = db.execute(
        """SELECT 1 FROM applications a JOIN scholarship_documents sd ON sd.scholarship_id=a.scholarship_id
           WHERE a.user_id=? AND sd.doc_type=? AND a.status IN (?,?) LIMIT 1""",
        (uid, row["doc_type"], *ACTIVE_STATUSES)).fetchone()
    if in_use:
        return jsonify(error="Document is part of an application under consideration; "
                             "upload a replacement instead of deleting it"), 409
    db.execute("DELETE FROM documents WHERE id=?", (did,))
    db.commit()
    remove_file(row)
    return jsonify(message="Deleted")
