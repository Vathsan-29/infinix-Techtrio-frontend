"""Module 7: Eligibility Criteria Setup (admin defines rules per scholarship)"""
from flask import Blueprint, request, jsonify
from common.db import get_db
from common.auth_utils import admin_required
from common.constants import CATEGORIES, GENDERS, EDUCATION_LEVELS

bp = Blueprint("criteria", __name__, url_prefix="/api/admin/scholarships")
# list field -> allowed values (None = free text, e.g. states)
LIST_FIELDS = {
    "allowed_categories": CATEGORIES,
    "allowed_genders": GENDERS,
    "allowed_levels": EDUCATION_LEVELS,
    "allowed_states": None,
}
NUM_FIELDS = ("min_percentage", "max_family_income", "min_age", "max_age")


def _to_list(field, v):
    """Accept list or comma string; return (csv_or_None, error). Known values are
    case-normalised (obc -> OBC) and typos are rejected."""
    if v is None or v == "" or v == []:
        return None, None
    items = v if isinstance(v, list) else str(v).split(",")
    items = [str(x).strip() for x in items if str(x).strip()]
    valid = LIST_FIELDS[field]
    if valid:
        canon = {x.lower(): x for x in valid}
        fixed = []
        for it in items:
            if it.lower() not in canon:
                return None, f"{field}: '{it}' is not valid; choose from {list(valid)}"
            fixed.append(canon[it.lower()])
        items = fixed
    return (",".join(items) or None), None


@bp.get("/<int:sid>/criteria")
@admin_required
def get_criteria(sid):
    row = get_db().execute("SELECT * FROM eligibility_criteria WHERE scholarship_id=?",
                           (sid,)).fetchone()
    return jsonify(dict(row) if row else {})


@bp.put("/<int:sid>/criteria")
@admin_required
def set_criteria(sid):
    d = request.get_json(silent=True) or {}
    db = get_db()
    if not db.execute("SELECT 1 FROM scholarships WHERE id=?", (sid,)).fetchone():
        return jsonify(error="Scholarship not found"), 404
    nums = {}
    for f in NUM_FIELDS:
        v = d.get(f)
        if v in (None, ""):
            nums[f] = None
            continue
        try:
            nums[f] = float(v)
        except (TypeError, ValueError):
            return jsonify(error=f"{f} must be a number"), 400
        if nums[f] < 0:
            return jsonify(error=f"{f} cannot be negative"), 400
        if f in ("min_age", "max_age") and nums[f] != int(nums[f]):
            return jsonify(error=f"{f} must be a whole number"), 400
    if nums["min_percentage"] is not None and nums["min_percentage"] > 100:
        return jsonify(error="min_percentage cannot exceed 100"), 400
    if nums["min_age"] is not None and nums["max_age"] is not None and nums["min_age"] > nums["max_age"]:
        return jsonify(error="min_age cannot exceed max_age"), 400
    lists = {}
    for f in LIST_FIELDS:
        lists[f], err = _to_list(f, d.get(f))
        if err:
            return jsonify(error=err), 400
    db.execute("""INSERT INTO eligibility_criteria
        (scholarship_id,min_percentage,max_family_income,min_age,max_age,
         allowed_categories,allowed_genders,allowed_levels,allowed_states,requires_disability)
        VALUES (?,?,?,?,?,?,?,?,?,?)
        ON CONFLICT(scholarship_id) DO UPDATE SET
        min_percentage=excluded.min_percentage, max_family_income=excluded.max_family_income,
        min_age=excluded.min_age, max_age=excluded.max_age,
        allowed_categories=excluded.allowed_categories, allowed_genders=excluded.allowed_genders,
        allowed_levels=excluded.allowed_levels, allowed_states=excluded.allowed_states,
        requires_disability=excluded.requires_disability""",
        (sid, nums["min_percentage"], nums["max_family_income"],
         int(nums["min_age"]) if nums["min_age"] is not None else None,
         int(nums["max_age"]) if nums["max_age"] is not None else None,
         lists["allowed_categories"], lists["allowed_genders"],
         lists["allowed_levels"], lists["allowed_states"],
         1 if d.get("requires_disability") else 0))
    db.commit()
    return jsonify(message="Eligibility criteria saved")


@bp.delete("/<int:sid>/criteria")
@admin_required
def clear_criteria(sid):
    db = get_db()
    db.execute("DELETE FROM eligibility_criteria WHERE scholarship_id=?", (sid,))
    db.commit()
    return jsonify(message="Criteria cleared (scholarship open to all)")
