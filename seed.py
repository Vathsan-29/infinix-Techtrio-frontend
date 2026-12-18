"""Create an admin user and sample scholarships:  python seed.py"""
from werkzeug.security import generate_password_hash
from app import create_app
from common.db import get_db

app = create_app()
with app.app_context():
    db = get_db()
    db.execute("INSERT OR IGNORE INTO users(name,email,password_hash,role) VALUES (?,?,?,'admin')",
               ("Admin", "admin@example.com", generate_password_hash("Admin@12345")))
    if not db.execute("SELECT 1 FROM scholarships").fetchone():
        samples = [
            ("Merit Excellence Scholarship", "State Govt", "For high scorers", 50000, "2027-12-31",
             (75, None, None, None, None, None, "Undergraduate,Postgraduate", None, 0)),
            ("Low Income Support Grant", "Foundation", "For low-income families", 30000, "2027-10-31",
             (50, 250000, None, None, None, None, None, None, 0)),
            ("SC/ST Higher Education Award", "Central Govt", "Category-based", 75000, "2027-11-30",
             (60, 800000, None, None, "SC,ST", None, None, None, 0)),
        ]
        for name, prov, desc, amt, dl, c in samples:
            cur = db.execute("INSERT INTO scholarships(name,provider,description,amount,deadline) VALUES (?,?,?,?,?)",
                             (name, prov, desc, amt, dl))
            db.execute("""INSERT INTO eligibility_criteria(scholarship_id,min_percentage,max_family_income,
                min_age,max_age,allowed_categories,allowed_genders,allowed_levels,allowed_states,requires_disability)
                VALUES (?,?,?,?,?,?,?,?,?,?)""", (cur.lastrowid, *c))
            db.executemany("INSERT INTO scholarship_documents(scholarship_id,doc_type) VALUES (?,?)",
                           [(cur.lastrowid, t) for t in ("marksheet", "income_certificate")])
    db.commit()
print("Seeded. Admin login: admin@example.com / Admin@12345 (change it!)")
