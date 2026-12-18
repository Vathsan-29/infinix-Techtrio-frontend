"""End-to-end smoke test:  python test_flow.py"""
import os, tempfile
from werkzeug.security import generate_password_hash
from app import create_app
from common.db import get_db

path = os.path.join(tempfile.mkdtemp(), "t.db")
app = create_app(path)
with app.app_context():
    get_db().execute("INSERT INTO users(name,email,password_hash,role) VALUES ('A','a@x.com',?, 'admin')",
                     (generate_password_hash("adminpass1"),))
    get_db().commit()

admin, stu = app.test_client(), app.test_client()
assert admin.post("/api/login", json={"email": "a@x.com", "password": "adminpass1"}).status_code == 200
sid = admin.post("/api/admin/scholarships", json={"name": "Test Grant", "amount": 1000, "deadline": "2099-01-01"}).json["id"]
assert admin.put(f"/api/admin/scholarships/{sid}/criteria",
                 json={"min_percentage": 70, "max_family_income": 300000, "allowed_categories": ["OBC", "SC"]}).status_code == 200

assert stu.post("/api/register", json={"name": "S", "email": "s@x.com", "password": "password1"}).status_code == 201
assert stu.post("/api/register", json={"name": "S", "email": "s@x.com", "password": "password1"}).status_code == 409
assert stu.post("/api/login", json={"email": "s@x.com", "password": "wrong"}).status_code == 401
assert stu.post("/api/login", json={"email": "s@x.com", "password": "password1"}).status_code == 200
assert stu.post("/api/admin/scholarships", json={"name": "x"}).status_code == 403

r = stu.get(f"/api/eligibility/check/{sid}").json
assert not r["eligible"], r  # profile incomplete
stu.put("/api/profile/personal", json={"full_name": "S", "dob": "2003-05-01", "gender": "Female",
                                       "category": "OBC", "state": "Tamil Nadu", "family_income": 200000})
stu.put("/api/profile/academic", json={"education_level": "Undergraduate", "institution": "X", "percentage": 82})
r = stu.get(f"/api/eligibility/check/{sid}").json
assert r["eligible"], r
assert len(stu.get("/api/eligibility/recommendations").json) == 1
stu.put("/api/profile/personal", json={"dob": "2003-05-01", "category": "OBC", "family_income": 900000})
assert not stu.get(f"/api/eligibility/check/{sid}").json["eligible"]
assert len(stu.get("/api/scholarships").json) == 1
print("All tests passed")
