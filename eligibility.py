"""The single eligibility + matching engine.

Used by Module 8 (eligibility verification), Module 9 (matching) and
Module 11 (application submission) so every part of the platform applies
exactly the same rules.
"""
from datetime import date

# profile fields needed to evaluate scholarships: (label, section, key)
PROFILE_FIELDS = (
    ("date of birth", "personal", "dob"),
    ("gender", "personal", "gender"),
    ("category", "personal", "category"),
    ("state", "personal", "state"),
    ("family income", "personal", "family_income"),
    ("education level", "academic", "education_level"),
    ("academic percentage", "academic", "percentage"),
)


def csv_list(v):
    return [x.strip().lower() for x in v.split(",") if x.strip()] if v else []


def calc_age(dob, today=None):
    if not dob:
        return None
    try:
        b = date.fromisoformat(dob)
    except ValueError:
        return None
    t = today or date.today()
    return t.year - b.year - ((t.month, t.day) < (b.month, b.day))


def load_profile(db, uid):
    p = db.execute("SELECT * FROM personal_info WHERE user_id=?", (uid,)).fetchone()
    a = db.execute("SELECT * FROM academic_info WHERE user_id=?", (uid,)).fetchone()
    return (dict(p) if p else {}), (dict(a) if a else {})


def profile_missing(personal, academic):
    """Labels of profile fields that are still empty."""
    src = {"personal": personal or {}, "academic": academic or {}}
    return [label for label, sec, key in PROFILE_FIELDS if src[sec].get(key) in (None, "")]


def scholarship_open(s, today=None):
    """(is_open, reason) - a scholarship accepts applications only if active and not past deadline."""
    if not s["is_active"]:
        return False, "Scholarship is not currently active"
    if s["deadline"] and s["deadline"] < (today or date.today()).isoformat():
        return False, f"Deadline passed on {s['deadline']}"
    return True, None


def evaluate(personal, academic, criteria):
    """Check one student's profile against one criteria row.

    Returns a dict:
      eligible  - bool
      status    - 'eligible' | 'not_eligible' | 'incomplete_profile'
      reasons   - human readable explanation (passed rules if eligible, otherwise failures + missing info)
    A student is eligible only if every rule passes AND no needed profile data is missing.
    """
    if not criteria:
        return {"eligible": True, "status": "eligible",
                "reasons": ["No restrictions: open to all students"]}
    c = dict(criteria)
    personal, academic = personal or {}, academic or {}
    passed, failed, missing = [], [], []

    def need(label, value):
        if value in (None, ""):
            missing.append(f"Please provide {label} in your profile")
            return False
        return True

    if c.get("min_percentage") is not None and need("academic percentage", academic.get("percentage")):
        ok = academic["percentage"] >= c["min_percentage"]
        (passed if ok else failed).append(
            f"Percentage {academic['percentage']:g}% {'meets' if ok else 'is below'} minimum {c['min_percentage']:g}%")

    if c.get("max_family_income") is not None and need("family income", personal.get("family_income")):
        ok = personal["family_income"] <= c["max_family_income"]
        (passed if ok else failed).append(
            f"Family income {personal['family_income']:.0f} {'is within' if ok else 'exceeds'} limit {c['max_family_income']:.0f}")

    lo, hi = c.get("min_age"), c.get("max_age")
    if lo is not None or hi is not None:
        age = calc_age(personal.get("dob"))
        if need("a valid date of birth", age):
            ok = (lo is None or age >= lo) and (hi is None or age <= hi)
            (passed if ok else failed).append(
                f"Age {age} {'is within' if ok else 'is outside'} allowed range "
                f"{lo if lo is not None else '-'} to {hi if hi is not None else '-'}")

    for field, label, src in (("allowed_categories", "category", personal.get("category")),
                              ("allowed_genders", "gender", personal.get("gender")),
                              ("allowed_levels", "education level", academic.get("education_level")),
                              ("allowed_states", "state", personal.get("state"))):
        allowed = csv_list(c.get(field))
        if allowed and need(label, src):
            ok = src.strip().lower() in allowed
            (passed if ok else failed).append(
                f"{label.capitalize()} '{src}' {'is' if ok else 'is not'} in allowed list ({', '.join(allowed)})")

    if c.get("requires_disability"):
        ok = bool(personal.get("has_disability"))
        (passed if ok else failed).append(
            "Disability requirement met" if ok else "Scholarship is only for students with disability")

    if failed:
        return {"eligible": False, "status": "not_eligible", "reasons": failed + missing}
    if missing:
        return {"eligible": False, "status": "incomplete_profile", "reasons": missing}
    return {"eligible": True, "status": "eligible", "reasons": passed or ["All criteria met"]}


def match_score(personal, academic, criteria):
    """0-100 score used to rank eligible scholarships (higher = better fit).

      40 pts  academic margin over the minimum (capped at +30 points);
              if there is no minimum, percentage/100 * 40
      30 pts  income headroom below the ceiling (15 if there is no ceiling)
      30 pts  how targeted the scholarship is: share of the 5 targeted rules
              (category, gender, level, state, disability) the scholarship sets
    """
    c = dict(criteria) if criteria else {}
    pct = (academic or {}).get("percentage") or 0
    min_pct = c.get("min_percentage")
    if min_pct is not None:
        academic_pts = min(max(pct - min_pct, 0.0), 30.0) / 30.0 * 40
    else:
        academic_pts = max(0.0, min(pct, 100.0)) / 100.0 * 40

    ceiling = c.get("max_family_income")
    if ceiling:
        income = (personal or {}).get("family_income") or 0
        income_pts = max(0.0, 1 - income / ceiling) * 30
    else:
        income_pts = 15

    targeted = sum(1 for f in ("allowed_categories", "allowed_genders",
                               "allowed_levels", "allowed_states") if csv_list(c.get(f)))
    targeted += 1 if c.get("requires_disability") else 0
    return round(academic_pts + income_pts + 30 * targeted / 5, 1)


def check_scholarship(s, criteria, personal, academic):
    """Full verdict for one scholarship: rules + whether it is open for applications."""
    ev = evaluate(personal, academic, criteria)
    is_open, why = scholarship_open(s)
    ev["open"] = is_open
    ev["can_apply"] = ev["eligible"] and is_open
    if not is_open:
        ev["reasons"] = [why] + ev["reasons"]
    ev["score"] = match_score(personal, academic, criteria) if ev["eligible"] else 0
    return ev


def _criteria_map(db):
    return {r["scholarship_id"]: r for r in db.execute("SELECT * FROM eligibility_criteria")}


def _application_map(db, uid):
    return {r["scholarship_id"]: r for r in db.execute(
        "SELECT id, scholarship_id, status FROM applications WHERE user_id=?", (uid,))}


def match_all(db, uid):
    """Every currently open scholarship evaluated for this student.
    Eligible first, then by score (best first), then by nearest deadline."""
    personal, academic = load_profile(db, uid)
    criteria = _criteria_map(db)
    applied = _application_map(db, uid)
    today = date.today().isoformat()
    rows = db.execute(
        "SELECT * FROM scholarships WHERE is_active=1 AND (deadline IS NULL OR deadline>=?)",
        (today,)).fetchall()
    out = []
    for s in rows:
        ev = check_scholarship(s, criteria.get(s["id"]), personal, academic)
        app = applied.get(s["id"])
        out.append({
            "scholarship_id": s["id"], "name": s["name"], "provider": s["provider"],
            "amount": s["amount"], "deadline": s["deadline"],
            "eligible": ev["eligible"], "status": ev["status"],
            "score": ev["score"], "reasons": ev["reasons"],
            "application_id": app["id"] if app else None,
            "application_status": app["status"] if app else None,
        })
    out.sort(key=lambda r: (not r["eligible"], -r["score"], r["deadline"] or "9999-12-31"))
    return out


def recommend(db, uid):
    """Recommendations = eligible scholarships ranked by match score.
    Scholarships blocked only by missing profile data are listed separately so
    the student knows what to complete."""
    personal, academic = load_profile(db, uid)
    results = match_all(db, uid)
    missing = profile_missing(personal, academic)
    return {
        "profile_complete": not missing,
        "missing_profile_fields": missing,
        "recommendations": [r for r in results if r["eligible"]],
        "needs_profile_info": [r for r in results if r["status"] == "incomplete_profile"],
        "total_open_scholarships": len(results),
    }
