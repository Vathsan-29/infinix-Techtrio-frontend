"""Module 16: Admin Dashboard
Totals, applications by status, per-scholarship demand, work waiting for the admin, money approved,
deadlines closing soon. JSON API plus a simple HTML page."""
from datetime import date, timedelta
from flask import Blueprint, jsonify, render_template_string
from common.db import get_db
from common.auth_utils import admin_required

bp = Blueprint("dashboard", __name__)
STATUSES = ["Submitted", "Under Review", "Approved", "Rejected", "Withdrawn"]


def collect_stats():
    db = get_db()
    counts = {r["status"]: r["n"] for r in db.execute(
        "SELECT status, COUNT(*) n FROM applications GROUP BY status")}
    by_status = {s: counts.get(s, 0) for s in STATUSES}
    per_scholarship = db.execute(
        """SELECT s.name, COUNT(a.id) AS n FROM scholarships s
           LEFT JOIN applications a ON a.scholarship_id=s.id GROUP BY s.id ORDER BY n DESC, s.name""").fetchall()
    approved_total = db.execute(
        """SELECT COALESCE(SUM(s.amount),0) FROM applications a JOIN scholarships s ON s.id=a.scholarship_id
           WHERE a.status='Approved'""").fetchone()[0]
    decided = by_status["Approved"] + by_status["Rejected"]
    today = date.today()
    closing = db.execute(
        "SELECT name, deadline FROM scholarships WHERE is_active=1 AND deadline>=? AND deadline<=? ORDER BY deadline",
        (today.isoformat(), (today + timedelta(days=14)).isoformat())).fetchall()
    one = lambda q: db.execute(q).fetchone()[0]
    return {
        "totals": {
            "students": one("SELECT COUNT(*) FROM users WHERE role='student'"),
            "active_scholarships": one("SELECT COUNT(*) FROM scholarships WHERE is_active=1"),
            "applications": sum(by_status.values()),
            "amount_approved": approved_total,
        },
        "applications_by_status": by_status,
        "approval_rate_percent": round(by_status["Approved"] / decided * 100, 1) if decided else None,
        "applications_per_scholarship": [{"scholarship": r["name"], "applications": r["n"]} for r in per_scholarship],
        "pending_work": {
            "documents_to_verify": one("SELECT COUNT(*) FROM documents WHERE status='Pending'"),
            "applications_to_review": by_status["Submitted"],
            "applications_awaiting_decision": by_status["Under Review"],
        },
        "closing_soon": [{"scholarship": r["name"], "deadline": r["deadline"]} for r in closing],
    }


@bp.get("/api/admin/dashboard")
@admin_required
def dashboard_json():
    return jsonify(collect_stats())


PAGE = """
<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Admin Dashboard</title>
<style>
 body{font-family:system-ui,sans-serif;max-width:900px;margin:24px auto;padding:0 16px;color:#222}
 .grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px}
 .tile{border:1px solid #ddd;border-radius:10px;padding:12px 14px}
 .tile b{display:block;font-size:26px}
 table{border-collapse:collapse;width:100%;margin:8px 0 20px}
 td,th{border-bottom:1px solid #eee;text-align:left;padding:6px 8px}
 h3{margin-top:24px}
</style></head><body>
<h2>Admin Dashboard</h2>
<div class="grid">
 <div class="tile"><b>{{ d.totals.students }}</b>Students</div>
 <div class="tile"><b>{{ d.totals.active_scholarships }}</b>Active scholarships</div>
 <div class="tile"><b>{{ d.totals.applications }}</b>Applications</div>
 <div class="tile"><b>&#8377;{{ "{:,.0f}".format(d.totals.amount_approved) }}</b>Amount approved</div>
 <div class="tile"><b>{{ d.pending_work.documents_to_verify }}</b>Documents to verify</div>
 <div class="tile"><b>{{ d.approval_rate_percent if d.approval_rate_percent is not none else "-" }}{% if d.approval_rate_percent is not none %}%{% endif %}</b>Approval rate</div>
</div>
<h3>Applications by status</h3>
<table>{% for k, v in d.applications_by_status.items() %}<tr><td>{{ k }}</td><td>{{ v }}</td></tr>{% endfor %}</table>
<h3>Applications per scholarship</h3>
<table>{% for r in d.applications_per_scholarship %}<tr><td>{{ r.scholarship }}</td><td>{{ r.applications }}</td></tr>{% endfor %}</table>
<h3>Closing within 14 days</h3>
<table>{% for r in d.closing_soon %}<tr><td>{{ r.scholarship }}</td><td>{{ r.deadline }}</td></tr>
{% else %}<tr><td>None</td></tr>{% endfor %}</table>
</body></html>
"""


@bp.get("/admin/dashboard")
@admin_required
def dashboard_page():
    return render_template_string(PAGE, d=collect_stats())
