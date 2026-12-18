"""Module 10: Recommendation Display
Ranked list of scholarships the student qualifies for (JSON API and a simple HTML page).
Hides scholarships already applied for; flags closing-soon."""
from datetime import date
from flask import Blueprint, jsonify, render_template_string
from common.db import get_db
from common.auth_utils import login_required, current_user, current_user_id
from common.eligibility import match_all

bp = Blueprint("recommend", __name__)
CLOSING_SOON_DAYS = 14


def build_recommendations(db, uid, limit=None):
    docs = {}
    for r in db.execute("SELECT scholarship_id, doc_type FROM scholarship_documents ORDER BY doc_type"):
        docs.setdefault(r["scholarship_id"], []).append(r["doc_type"])
    out = []
    for r in match_all(db, uid):
        if not r["eligible"] or r["application_id"] is not None:   # eligible only, not yet applied
            continue
        days_left = (date.fromisoformat(r["deadline"]) - date.today()).days if r["deadline"] else None
        out.append({
            "scholarship_id": r["scholarship_id"], "name": r["name"], "provider": r["provider"],
            "amount": r["amount"], "deadline": r["deadline"], "days_left": days_left,
            "closing_soon": days_left is not None and days_left <= CLOSING_SOON_DAYS,
            "match_score": r["score"], "required_docs": docs.get(r["scholarship_id"], []),
        })
    return out[:limit] if limit else out


@bp.get("/api/recommendations")
@login_required
def recommendations_json():
    return jsonify(build_recommendations(get_db(), current_user_id()))


PAGE = """
<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Recommended Scholarships</title>
<style>
 body{font-family:system-ui,sans-serif;max-width:760px;margin:24px auto;padding:0 16px;color:#222}
 .card{border:1px solid #ddd;border-radius:10px;padding:14px 16px;margin:12px 0}
 .top{display:flex;justify-content:space-between;align-items:center;gap:8px}
 .score{background:#e8f5e9;color:#1b5e20;border-radius:20px;padding:2px 10px;font-weight:600;font-size:14px}
 .soon{background:#fff3e0;color:#e65100;border-radius:20px;padding:2px 10px;font-size:12px}
 .muted{color:#666;font-size:14px}
</style></head><body>
<h2>Scholarships recommended for {{ name }}</h2>
{% if items %}
  {% for s in items %}
  <div class="card">
    <div class="top"><strong>{{ s.name }}</strong><span class="score">{{ s.match_score }}% match</span></div>
    <div class="muted">{{ s.provider or "" }} &middot; &#8377;{{ "{:,.0f}".format(s.amount or 0) }}</div>
    <div class="muted">Deadline: {{ s.deadline or "none" }}{% if s.days_left is not none %} ({{ s.days_left }} days left){% endif %}
      {% if s.closing_soon %}<span class="soon">Closing soon</span>{% endif %}</div>
    <div class="muted">Documents needed: {{ s.required_docs | join(", ") or "none" }}</div>
    <div class="muted">Apply: POST /api/applications/{{ s.scholarship_id }}/submit</div>
  </div>
  {% endfor %}
{% else %}
  <p>No matching scholarships right now. Update your profile (marks, income, category) and check again.</p>
{% endif %}
</body></html>
"""


@bp.get("/recommendations")
@login_required
def recommendations_page():
    return render_template_string(PAGE, name=current_user()["name"],
                                  items=build_recommendations(get_db(), current_user_id()))
