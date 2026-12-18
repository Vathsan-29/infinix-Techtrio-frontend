"""End-to-end integration tests for the whole platform.
Run:  python -m unittest discover -s tests -v
"""
import io
import os
import shutil
import sqlite3
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from werkzeug.security import generate_password_hash  # noqa: E402
from app import create_app  # noqa: E402

PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
FUTURE, PAST = "2099-12-31", "2000-01-01"


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.dbpath = os.path.join(self.tmp, "t.db")
        self.up = os.path.join(self.tmp, "uploads")
        self.app = create_app(database=self.dbpath, upload_folder=self.up, testing=True)
        self.admin = self.app.test_client()
        self.stu = self.app.test_client()
        self._add_user("Admin", "admin@x.com", "adminpass1", "admin")
        self.assertEqual(self.login(self.admin, "admin@x.com", "adminpass1").status_code, 200)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    # ---- helpers
    def _add_user(self, name, email, pw, role):
        con = sqlite3.connect(self.dbpath)
        con.execute("INSERT INTO users(name,email,password_hash,role) VALUES (?,?,?,?)",
                    (name, email, generate_password_hash(pw), role))
        con.commit()
        con.close()

    def sql(self, q, args=()):
        con = sqlite3.connect(self.dbpath)
        con.execute(q, args)
        con.commit()
        con.close()

    def login(self, c, email, pw):
        return c.post("/api/login", json={"email": email, "password": pw})

    def register_login(self, c, email="stu@x.com", pw="studentpass1", name="Stu"):
        r = c.post("/api/register", json={"name": name, "email": email, "password": pw})
        self.assertEqual(r.status_code, 201, r.get_json())
        self.assertEqual(self.login(c, email, pw).status_code, 200)

    def fill_profile(self, c, income=200000, pct=85, category="OBC", state="Tamil Nadu",
                     dob="2004-05-10", gender="Female", level="Undergraduate", disability=False):
        r = c.put("/api/profile/personal", json={
            "full_name": "Stu", "dob": dob, "gender": gender, "category": category,
            "state": state, "family_income": income, "has_disability": disability})
        self.assertEqual(r.status_code, 200, r.get_json())
        r = c.put("/api/profile/academic", json={
            "education_level": level, "institution": "MIT", "course": "IT",
            "current_year": 2, "percentage": pct})
        self.assertEqual(r.status_code, 200, r.get_json())

    def make_scholarship(self, name="Merit", amount=50000, deadline=FUTURE, criteria=None, docs=None):
        r = self.admin.post("/api/admin/scholarships",
                            json={"name": name, "provider": "Govt", "amount": amount, "deadline": deadline})
        self.assertEqual(r.status_code, 201, r.get_json())
        sid = r.get_json()["id"]
        if criteria is not None:
            r = self.admin.put(f"/api/admin/scholarships/{sid}/criteria", json=criteria)
            self.assertEqual(r.status_code, 200, r.get_json())
        if docs is not None:
            r = self.admin.put(f"/api/admin/scholarships/{sid}/required-documents", json={"doc_types": docs})
            self.assertEqual(r.status_code, 200, r.get_json())
        return sid

    def upload(self, c, doc_type, data=PDF, name="file.pdf"):
        return c.post("/api/documents", data={"doc_type": doc_type, "file": (io.BytesIO(data), name)},
                      content_type="multipart/form-data")


class AuthTests(Base):
    def test_health_and_json_errors(self):
        self.assertEqual(self.stu.get("/").get_json()["status"], "ok")
        r = self.stu.get("/api/nope")
        self.assertEqual(r.status_code, 404)
        self.assertIn("error", r.get_json())

    def test_registration_validation(self):
        c = self.stu
        self.assertEqual(c.post("/api/register", json={"name": "", "email": "a@b.com", "password": "12345678"}).status_code, 400)
        self.assertEqual(c.post("/api/register", json={"name": "A", "email": "bad", "password": "12345678"}).status_code, 400)
        self.assertEqual(c.post("/api/register", json={"name": "A", "email": "a@b.com", "password": "short"}).status_code, 400)
        self.assertEqual(c.post("/api/register", json={"name": "A", "email": "a@b.com", "password": "12345678"}).status_code, 201)
        self.assertEqual(c.post("/api/register", json={"name": "A", "email": "A@B.com", "password": "12345678"}).status_code, 409)

    def test_login_and_access_control(self):
        self.register_login(self.stu)
        self.assertEqual(self.stu.get("/api/me").get_json()["role"], "student")
        self.assertEqual(self.login(self.app.test_client(), "stu@x.com", "wrong").status_code, 401)
        anon = self.app.test_client()
        for url in ("/api/me", "/api/scholarships", "/api/applications", "/api/documents",
                    "/api/matching/all", "/api/eligibility/recommendations", "/api/recommendations"):
            self.assertEqual(anon.get(url).status_code, 401, url)
        for url in ("/api/admin/scholarships", "/api/approval/queue", "/api/verification/pending", "/api/admin/dashboard"):
            self.assertEqual(anon.get(url).status_code, 401, url)
            self.assertEqual(self.stu.get(url).status_code, 403, url)
        self.stu.post("/api/logout")
        self.assertEqual(self.stu.get("/api/me").status_code, 401)

    def test_role_change_and_deleted_user_take_effect_immediately(self):
        self.assertEqual(self.admin.get("/api/admin/scholarships").status_code, 200)
        self.sql("UPDATE users SET role='student' WHERE email='admin@x.com'")
        self.assertEqual(self.admin.get("/api/admin/scholarships").status_code, 403)
        self.register_login(self.stu)
        self.sql("PRAGMA foreign_keys=ON")
        self.sql("DELETE FROM users WHERE email='stu@x.com'")
        self.assertEqual(self.stu.get("/api/me").status_code, 401)


class ProfileAndScholarshipTests(Base):
    def test_profile_validation(self):
        self.register_login(self.stu)
        p = "/api/profile/personal"
        self.assertEqual(self.stu.put(p, json={"dob": "10-05-2004"}).status_code, 400)
        self.assertEqual(self.stu.put(p, json={"dob": "2999-01-01"}).status_code, 400)
        self.assertEqual(self.stu.put(p, json={"gender": "x"}).status_code, 400)
        self.assertEqual(self.stu.put(p, json={"category": "Royal"}).status_code, 400)
        self.assertEqual(self.stu.put(p, json={"family_income": -1}).status_code, 400)
        self.assertEqual(self.stu.put(p, json={"family_income": "abc"}).status_code, 400)
        a = "/api/profile/academic"
        self.assertEqual(self.stu.put(a, json={"education_level": "Kindergarten", "percentage": 50}).status_code, 400)
        self.assertEqual(self.stu.put(a, json={"education_level": "PhD", "percentage": 101}).status_code, 400)
        self.assertEqual(self.stu.put(a, json={"education_level": "PhD", "percentage": 50, "current_year": 0}).status_code, 400)
        self.fill_profile(self.stu)
        self.assertEqual(self.stu.get(p).get_json()["family_income"], 200000.0)

    def test_scholarship_crud_and_listing(self):
        self.register_login(self.stu)
        a = self.admin
        self.assertEqual(a.post("/api/admin/scholarships", json={"name": " "}).status_code, 400)
        self.assertEqual(a.post("/api/admin/scholarships", json={"name": "X", "deadline": "31/12/2099"}).status_code, 400)
        self.assertEqual(a.post("/api/admin/scholarships", json={"name": "X", "amount": -5}).status_code, 400)
        sid = self.make_scholarship("Open one")
        old = self.make_scholarship("Expired", deadline=PAST)
        hidden = self.make_scholarship("Hidden")
        a.put(f"/api/admin/scholarships/{hidden}", json={"is_active": False})
        names = [s["name"] for s in self.stu.get("/api/scholarships").get_json()]
        self.assertEqual(names, ["Open one"])
        self.assertEqual(self.stu.get(f"/api/scholarships/{hidden}").status_code, 404)
        self.assertEqual(self.stu.get("/api/scholarships?q=open").get_json()[0]["id"], sid)
        self.assertEqual(a.put(f"/api/admin/scholarships/{sid}", json={"name": ""}).status_code, 400)
        self.assertEqual(a.put(f"/api/admin/scholarships/{sid}", json={}).status_code, 400)
        self.assertEqual(a.put("/api/admin/scholarships/9999", json={"name": "Z"}).status_code, 404)
        self.assertEqual(a.delete(f"/api/admin/scholarships/{old}").status_code, 200)
        self.assertEqual(a.delete(f"/api/admin/scholarships/{old}").status_code, 404)

    def test_criteria_validation_and_normalisation(self):
        sid = self.make_scholarship()
        url = f"/api/admin/scholarships/{sid}/criteria"
        a = self.admin
        self.assertEqual(a.put(url, json={"min_percentage": 150}).status_code, 400)
        self.assertEqual(a.put(url, json={"min_age": 30, "max_age": 20}).status_code, 400)
        self.assertEqual(a.put(url, json={"min_age": 18.5}).status_code, 400)
        self.assertEqual(a.put(url, json={"allowed_categories": ["Royal"]}).status_code, 400)
        self.assertEqual(a.put("/api/admin/scholarships/999/criteria", json={}).status_code, 404)
        self.assertEqual(a.put(url, json={"allowed_categories": "obc, sc", "allowed_states": ["Tamil Nadu"]}).status_code, 200)
        c = a.get(url).get_json()
        self.assertEqual(c["allowed_categories"], "OBC,SC")
        self.assertEqual(a.delete(url).status_code, 200)
        self.assertEqual(a.get(url).get_json(), {})


class EligibilityTests(Base):
    def setUp(self):
        super().setUp()
        self.register_login(self.stu)

    def check(self, sid):
        return self.stu.get(f"/api/eligibility/check/{sid}").get_json()

    def test_eligible_not_eligible_and_incomplete(self):
        sid = self.make_scholarship(criteria={
            "min_percentage": 75, "max_family_income": 300000, "allowed_categories": ["OBC", "SC"],
            "min_age": 17, "max_age": 25, "allowed_states": ["Tamil Nadu"]})
        # empty profile -> incomplete, not silently "eligible"
        r = self.check(sid)
        self.assertFalse(r["eligible"])
        self.assertEqual(r["status"], "incomplete_profile")
        self.assertTrue(any("Please provide" in x for x in r["reasons"]))
        # good profile -> eligible
        self.fill_profile(self.stu)
        r = self.check(sid)
        self.assertTrue(r["eligible"], r)
        self.assertTrue(r["can_apply"])
        self.assertGreater(r["score"], 0)
        # low percentage + high income -> every failure listed
        self.fill_profile(self.stu, pct=60, income=900000, category="General")
        r = self.check(sid)
        self.assertEqual(r["status"], "not_eligible")
        self.assertGreaterEqual(len(r["reasons"]), 3)

    def test_boundaries_and_no_criteria(self):
        open_sid = self.make_scholarship("Open")
        edge = self.make_scholarship("Edge", criteria={"min_percentage": 85, "max_family_income": 200000})
        self.fill_profile(self.stu, pct=85, income=200000)
        self.assertTrue(self.check(open_sid)["eligible"])
        self.assertTrue(self.check(edge)["eligible"])         # equal to the limits is eligible
        self.fill_profile(self.stu, pct=84.9, income=200000.5)
        self.assertFalse(self.check(edge)["eligible"])

    def test_zero_income_is_valid_data(self):
        sid = self.make_scholarship(criteria={"max_family_income": 100000})
        self.fill_profile(self.stu, income=0)
        self.assertTrue(self.check(sid)["eligible"])

    def test_disability_and_gender_level_rules(self):
        sid = self.make_scholarship(criteria={"requires_disability": True, "allowed_genders": ["female"],
                                              "allowed_levels": ["Undergraduate"]})
        self.fill_profile(self.stu)
        self.assertFalse(self.check(sid)["eligible"])
        self.fill_profile(self.stu, disability=True)
        self.assertTrue(self.check(sid)["eligible"])
        self.fill_profile(self.stu, disability=True, level="PhD")
        self.assertFalse(self.check(sid)["eligible"])

    def test_closed_scholarship_not_applicable(self):
        sid = self.make_scholarship()
        self.fill_profile(self.stu)
        self.admin.put(f"/api/admin/scholarships/{sid}", json={"deadline": PAST})
        r = self.check(sid)
        self.assertTrue(r["eligible"])
        self.assertFalse(r["open"])
        self.assertFalse(r["can_apply"])

    def test_recommendations_ranked_and_consistent_with_matching(self):
        self.fill_profile(self.stu, pct=90, income=100000)
        broad = self.make_scholarship("Broad", amount=10000)
        targeted = self.make_scholarship("Targeted", amount=5000, criteria={
            "min_percentage": 80, "max_family_income": 500000, "allowed_categories": ["OBC"],
            "allowed_states": ["Tamil Nadu"], "allowed_levels": ["Undergraduate"]})
        blocked = self.make_scholarship("Blocked", criteria={"min_percentage": 99})
        plain = self.stu.get("/api/eligibility/recommendations").get_json()
        self.assertIsInstance(plain, list)
        rec = self.stu.get("/api/matching/recommendations").get_json()
        self.assertTrue(rec["profile_complete"])
        self.assertEqual(plain, rec["recommendations"])
        ids = [r["scholarship_id"] for r in rec["recommendations"]]
        self.assertEqual(set(ids), {broad, targeted})
        scores = [r["score"] for r in rec["recommendations"]]
        self.assertEqual(scores, sorted(scores, reverse=True))
        self.assertEqual(ids[0], targeted)                    # targeted + more headroom wins
        # Module 9 agrees with Module 8
        alls = self.stu.get("/api/matching/all").get_json()
        self.assertEqual([r["scholarship_id"] for r in alls if r["eligible"]], ids)
        self.assertFalse(next(r for r in alls if r["scholarship_id"] == blocked)["eligible"])
        m9 = self.stu.get(f"/api/matching/check/{targeted}").get_json()
        m8 = self.check(targeted)
        self.assertEqual((m9["eligible"], m9["score"]), (m8["eligible"], m8["score"]))

    def test_recommendations_report_incomplete_profile(self):
        self.make_scholarship("Needs income", criteria={"max_family_income": 100000})
        rec = self.stu.get("/api/matching/recommendations").get_json()
        self.assertFalse(rec["profile_complete"])
        self.assertIn("family income", rec["missing_profile_fields"])
        self.assertEqual(rec["recommendations"], [])
        self.assertEqual(len(rec["needs_profile_info"]), 1)


class DocumentTests(Base):
    def setUp(self):
        super().setUp()
        self.register_login(self.stu)

    def test_upload_validation(self):
        self.assertEqual(self.upload(self.stu, "selfie").status_code, 400)
        self.assertEqual(self.upload(self.stu, "marksheet", b"x", "a.exe").status_code, 400)
        self.assertEqual(self.upload(self.stu, "marksheet", b"not a pdf", "a.pdf").status_code, 400)
        self.assertEqual(self.upload(self.stu, "marksheet", b"", "a.pdf").status_code, 400)
        big = b"%PDF" + b"0" * (2 * 1024 * 1024)
        self.assertEqual(self.upload(self.stu, "marksheet", big, "big.pdf").status_code, 400)
        self.assertEqual(self.stu.post("/api/documents", data={"doc_type": "marksheet"},
                                       content_type="multipart/form-data").status_code, 400)
        self.assertEqual(self.upload(self.stu, "Income Certificate", PDF, "../../evil.pdf").status_code, 201)
        doc = self.stu.get("/api/documents").get_json()[0]
        self.assertEqual((doc["filename"], doc["doc_type"]), ("evil.pdf", "income_certificate"))

    def test_replace_resets_to_pending_download_delete_isolation(self):
        did = self.upload(self.stu, "marksheet").get_json()["document"]["id"]
        user_dir = os.path.join(self.up, "2")
        r2 = self.upload(self.stu, "marksheet", PNG, "m.png")
        self.assertEqual(r2.get_json()["document"]["id"], did)
        self.assertEqual(len(os.listdir(user_dir)), 1)                 # old file removed
        dl = self.stu.get(f"/api/documents/{did}/download")
        self.assertEqual((dl.status_code, dl.data), (200, PNG))
        dl.close()
        other = self.app.test_client()
        self.register_login(other, "o@x.com", "otherpass12", "Other")
        self.assertEqual(other.get(f"/api/documents/{did}/download").status_code, 404)
        self.assertEqual(other.delete(f"/api/documents/{did}").status_code, 404)
        self.assertEqual(other.get("/api/documents").get_json(), [])
        # verify -> cannot delete; re-upload is allowed and resets to Pending
        self.assertEqual(self.admin.post(f"/api/verification/{did}", json={"action": "verify"}).status_code, 200)
        self.assertEqual(self.stu.delete(f"/api/documents/{did}").status_code, 400)
        self.assertEqual(self.upload(self.stu, "marksheet").status_code, 201)
        self.assertEqual(self.stu.get("/api/documents").get_json()[0]["status"], "Pending")
        self.assertEqual(self.stu.delete(f"/api/documents/{did}").status_code, 200)
        self.assertEqual(os.listdir(user_dir), [])

    def test_verification_rules(self):
        did = self.upload(self.stu, "id_proof").get_json()["document"]["id"]
        v = f"/api/verification/{did}"
        self.assertEqual(self.admin.post(v, json={"action": "reject"}).status_code, 400)
        self.assertEqual(self.admin.post(v, json={"action": "maybe"}).status_code, 400)
        self.assertEqual(self.admin.post("/api/verification/999", json={"action": "verify"}).status_code, 404)
        pend = self.admin.get("/api/verification/pending").get_json()
        self.assertEqual((len(pend), pend[0]["auto_check_problems"]), (1, []))
        # file corrupted on disk -> auto-check blocks verification
        folder = os.path.join(self.up, "2")
        path = os.path.join(folder, os.listdir(folder)[0])
        with open(path, "wb") as f:
            f.write(b"garbage")
        self.assertTrue(self.admin.get("/api/verification/pending").get_json()[0]["auto_check_problems"])
        self.assertEqual(self.admin.post(v, json={"action": "verify"}).status_code, 400)
        os.remove(path)
        self.assertIn("missing", self.admin.post(v, json={"action": "verify"}).get_json()["error"].lower())
        self.assertEqual(self.admin.post(v, json={"action": "reject", "remarks": "blurry"}).status_code, 200)
        self.assertEqual(self.stu.get("/api/documents").get_json()[0]["remarks"], "blurry")
        self.assertEqual(len(self.admin.get(f"/api/verification/student/2").get_json()), 1)

    def test_admin_file_view_and_required_documents_config(self):
        did = self.upload(self.stu, "marksheet").get_json()["document"]["id"]
        f = self.admin.get(f"/api/verification/{did}/file")
        self.assertEqual((f.status_code, f.data), (200, PDF))
        f.close()
        self.assertEqual(self.stu.get(f"/api/verification/{did}/file").status_code, 403)
        sid = self.make_scholarship()
        url = f"/api/admin/scholarships/{sid}/required-documents"
        self.assertEqual(self.admin.put(url, json={"doc_types": ["selfie"]}).status_code, 400)
        self.assertEqual(self.admin.put(url, json={"doc_types": "marksheet"}).status_code, 400)
        self.assertEqual(self.admin.put("/api/admin/scholarships/999/required-documents", json={"doc_types": []}).status_code, 404)
        self.admin.put(url, json={"doc_types": ["marksheet", "id_proof", "marksheet"]})
        self.assertEqual(self.admin.get(url).get_json(), ["id_proof", "marksheet"])
        self.assertEqual(self.stu.get(f"/api/scholarships/{sid}").get_json()["required_documents"], ["id_proof", "marksheet"])
        cl = self.stu.get(f"/api/documents/checklist/{sid}").get_json()
        self.assertEqual({c["doc_type"]: c["status"] for c in cl}, {"id_proof": None, "marksheet": "Pending"})


class ApplicationFlowTests(Base):
    def setUp(self):
        super().setUp()
        self.register_login(self.stu)
        self.fill_profile(self.stu)
        self.sid = self.make_scholarship(
            criteria={"min_percentage": 75, "max_family_income": 300000, "allowed_categories": ["OBC"]},
            docs=["marksheet", "income_certificate"])

    def apply(self, sid=None, c=None):
        return (c or self.stu).post(f"/api/applications/{sid or self.sid}/submit")

    def upload_both(self):
        for t in ("marksheet", "income_certificate"):
            self.assertEqual(self.upload(self.stu, t).status_code, 201)

    def verify_all(self):
        for d in self.admin.get("/api/verification/pending").get_json():
            self.assertEqual(self.admin.post(f"/api/verification/{d['id']}", json={"action": "verify"}).status_code, 200)

    def decide(self, aid, decision, remarks=""):
        return self.admin.post(f"/api/approval/{aid}/decide", json={"decision": decision, "remarks": remarks})

    def submitted(self):
        self.upload_both()
        r = self.apply()
        self.assertEqual(r.status_code, 201, r.get_json())
        return r.get_json()["application_id"]

    def test_full_happy_path(self):
        # readiness before anything
        rd = self.stu.get(f"/api/applications/{self.sid}/readiness").get_json()
        self.assertFalse(rd["can_submit"])
        self.assertEqual(rd["missing_documents"], ["income_certificate", "marksheet"])
        self.assertTrue(rd["eligible"])
        r = self.apply()
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json()["missing_documents"], ["income_certificate", "marksheet"])
        # recommendation lists it, with documents
        rec = self.stu.get("/api/recommendations").get_json()
        self.assertEqual([x["scholarship_id"] for x in rec], [self.sid])
        self.assertEqual(rec[0]["required_docs"], ["income_certificate", "marksheet"])
        self.assertFalse(rec[0]["closing_soon"])
        self.assertIn("Merit", self.stu.get("/recommendations").get_data(as_text=True))
        self.upload_both()
        self.assertTrue(self.stu.get(f"/api/applications/{self.sid}/readiness").get_json()["can_submit"])
        r = self.apply()
        self.assertEqual(r.status_code, 201, r.get_json())
        aid = r.get_json()["application_id"]
        self.assertEqual(self.apply().status_code, 409)                      # no duplicates
        self.assertEqual(self.stu.get("/api/recommendations").get_json(), [])  # hidden once applied
        self.assertTrue(self.stu.get(f"/api/applications/{self.sid}/readiness").get_json()["already_applied"])
        # a document used by the application cannot be deleted
        doc = self.stu.get("/api/documents").get_json()[0]
        self.assertEqual(self.stu.delete(f"/api/documents/{doc['id']}").status_code, 409)
        # admin queue
        q = self.admin.get("/api/approval/queue").get_json()
        self.assertEqual([x["application_id"] for x in q], [aid])
        self.assertEqual(q[0]["student"]["category"], "OBC")
        self.assertFalse(q[0]["all_documents_verified"])
        det = self.admin.get(f"/api/approval/{aid}").get_json()
        self.assertTrue(det["eligibility"]["eligible"])
        self.assertEqual(len(det["approval_blockers"]), 2)
        # approval blocked until documents verified
        r = self.decide(aid, "approve")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(set(r.get_json()["documents_pending"]), {"marksheet", "income_certificate"})
        self.assertEqual(self.admin.post(f"/api/approval/{aid}/review").status_code, 200)
        self.assertEqual(self.admin.post(f"/api/approval/{aid}/review").status_code, 400)
        self.assertEqual(self.admin.get("/api/approval/queue?status=Under Review").get_json()[0]["application_id"], aid)
        self.verify_all()
        self.assertEqual(self.decide(aid, "approve", "Well done").status_code, 200)
        # student tracking
        d = self.stu.get(f"/api/applications/{aid}").get_json()
        self.assertEqual((d["status"], d["remarks"]), ("Approved", "Well done"))
        self.assertEqual([t["status"] for t in d["timeline"]], ["Submitted", "Under Review", "Approved"])
        self.assertEqual([p["done"] for p in d["progress"]], [True, True, True])
        self.assertEqual(d["progress"][2]["outcome"], "Approved")
        self.assertEqual(self.stu.get("/api/applications").get_json()[0]["status"], "Approved")
        self.assertEqual(self.stu.get("/api/applications/summary").get_json()["by_status"], {"Approved": 1})
        # final is final
        self.assertEqual(self.decide(aid, "reject", "x").status_code, 400)
        self.assertEqual(self.stu.post(f"/api/applications/{aid}/withdraw").status_code, 409)
        # dashboard
        dash = self.admin.get("/api/admin/dashboard").get_json()
        self.assertEqual(dash["totals"]["applications"], 1)
        self.assertEqual(dash["totals"]["amount_approved"], 50000)
        self.assertEqual(dash["applications_by_status"]["Approved"], 1)
        self.assertEqual(dash["approval_rate_percent"], 100.0)
        self.assertEqual(dash["pending_work"]["documents_to_verify"], 0)
        page = self.admin.get("/admin/dashboard")
        self.assertIn("Admin Dashboard", page.get_data(as_text=True))
        self.assertEqual(self.stu.get("/admin/dashboard").status_code, 403)
        # a scholarship with applications cannot be deleted
        self.assertEqual(self.admin.delete(f"/api/admin/scholarships/{self.sid}").status_code, 409)

    def test_reject_needs_reason_and_is_visible(self):
        aid = self.submitted()
        self.assertEqual(self.decide(aid, "reject").status_code, 400)
        self.assertEqual(self.decide(aid, "maybe").status_code, 400)
        self.assertEqual(self.decide(aid, "reject", "Incomplete").status_code, 200)       # allowed straight from Submitted
        d = self.stu.get(f"/api/applications/{aid}").get_json()
        self.assertEqual((d["status"], d["remarks"]), ("Rejected", "Incomplete"))
        self.assertEqual(self.apply().status_code, 409)                                   # cannot re-apply
        self.assertEqual(self.admin.get("/api/admin/dashboard").get_json()["approval_rate_percent"], 0.0)

    def test_rejected_document_blocks_apply_until_reuploaded(self):
        self.upload_both()
        did = self.stu.get("/api/documents").get_json()[0]["id"]
        dtype = self.stu.get("/api/documents").get_json()[0]["doc_type"]
        self.admin.post(f"/api/verification/{did}", json={"action": "reject", "remarks": "unreadable"})
        r = self.apply()
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json()["missing_documents"], [dtype])
        self.assertIn("unreadable", " ".join(r.get_json()["blockers"]))
        self.assertEqual(self.upload(self.stu, dtype).status_code, 201)
        self.assertEqual(self.apply().status_code, 201)

    def test_replacing_verified_doc_during_review_blocks_approval_until_reverified(self):
        aid = self.submitted()
        self.verify_all()
        self.assertEqual(self.upload(self.stu, "marksheet").status_code, 201)             # replacement -> Pending again
        r = self.decide(aid, "approve")
        self.assertEqual((r.status_code, r.get_json()["documents_pending"]), (400, {"marksheet": "Pending"}))
        self.verify_all()
        self.assertEqual(self.decide(aid, "approve").status_code, 200)

    def test_ineligible_closed_and_bad_requests(self):
        self.fill_profile(self.stu, pct=50)
        r = self.apply()
        self.assertEqual((r.status_code, r.get_json()["error"]), (400, "Not eligible"))
        self.assertTrue(r.get_json()["reasons"])
        self.fill_profile(self.stu)
        old = self.make_scholarship("Old", deadline=PAST)
        self.assertEqual(self.apply(old).status_code, 400)
        self.assertEqual(self.apply(9999).status_code, 404)
        self.assertEqual(self.stu.get("/api/applications/9999/readiness").status_code, 404)
        self.assertEqual(self.apply(c=self.admin).status_code, 403)                       # admins cannot apply

    def test_rules_apply_at_submit_time(self):
        self.upload_both()
        self.fill_profile(self.stu, pct=40)
        self.assertEqual(self.apply().status_code, 400)
        self.fill_profile(self.stu)
        self.assertEqual(self.apply().status_code, 201)

    def test_withdraw(self):
        aid = self.submitted()
        r = self.stu.post(f"/api/applications/{aid}/withdraw", json={"reason": "changed mind"})
        self.assertEqual(r.status_code, 200)
        t = self.stu.get(f"/api/applications/{aid}").get_json()["timeline"]
        self.assertEqual((t[-1]["status"], t[-1]["note"]), ("Withdrawn", "changed mind"))
        self.assertEqual(self.decide(aid, "approve").status_code, 400)
        self.assertEqual(self.stu.post(f"/api/applications/{aid}/withdraw").status_code, 409)
        self.assertEqual(self.admin.get("/api/approval/queue?status=Withdrawn").get_json()[0]["application_id"], aid)
        self.assertEqual(self.admin.get("/api/approval/queue?status=Draft").status_code, 400)

    def test_students_cannot_touch_each_others_applications(self):
        aid = self.submitted()
        other = self.app.test_client()
        self.register_login(other, "o@x.com", "otherpass12", "Other")
        self.assertEqual(other.get(f"/api/applications/{aid}").status_code, 404)
        self.assertEqual(other.post(f"/api/applications/{aid}/withdraw").status_code, 404)
        self.assertEqual(other.get("/api/applications").get_json(), [])
        self.assertEqual(self.admin.get(f"/api/applications/{aid}").status_code, 200)    # admin may view
        for url in (f"/api/approval/{aid}/decide", f"/api/approval/{aid}/review"):
            self.assertEqual(other.post(url, json={"decision": "approve"}).status_code, 403)

    def test_scholarship_without_criteria_or_documents(self):
        sid = self.make_scholarship("Easy")
        r = self.apply(sid)
        self.assertEqual(r.status_code, 201)
        self.assertEqual(self.decide(r.get_json()["application_id"], "approve").status_code, 200)

    def test_closing_soon_flag(self):
        from datetime import date, timedelta
        soon = self.make_scholarship("Soon", deadline=(date.today() + timedelta(days=5)).isoformat())
        rec = {r["scholarship_id"]: r for r in self.stu.get("/api/recommendations").get_json()}
        self.assertTrue(rec[soon]["closing_soon"])
        self.assertEqual(rec[soon]["days_left"], 5)
        dash = self.admin.get("/api/admin/dashboard").get_json()
        self.assertEqual([c["scholarship"] for c in dash["closing_soon"]], ["Soon"])


if __name__ == "__main__":
    unittest.main()
