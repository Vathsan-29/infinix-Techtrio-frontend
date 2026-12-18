# Scholarship Eligibility & Recommendation Platform (Backend)

Flask + SQLite REST API. Each of the 16 modules is a Flask Blueprint in `modules/`.
Shared code (one database layer, one auth layer, one eligibility engine, one status workflow) is in `common/`.

| # | Module | File | Key endpoints |
|---|--------|------|---------------|
| 1 | Student Registration | `m1_registration.py` | `POST /api/register` |
| 2 | Login | `m2_login.py` | `POST /api/login`, `/api/logout`, `GET /api/me` |
| 3 | Personal Information | `m3_personal_info.py` | `GET/PUT /api/profile/personal` |
| 4 | Academic Information | `m4_academic_info.py` | `GET/PUT /api/profile/academic` |
| 5 | Scholarship Listing | `m5_scholarship_listing.py` | `GET /api/scholarships?q=`, `/api/scholarships/<id>` |
| 6 | Scholarship Administration | `m6_scholarship_admin.py` | `GET/POST /api/admin/scholarships`, `PUT/DELETE .../<id>` |
| 7 | Eligibility Criteria Setup | `m7_eligibility_criteria.py` | `GET/PUT/DELETE /api/admin/scholarships/<id>/criteria` |
| 8 | Eligibility Verification | `m8_eligibility_verification.py` | `GET /api/eligibility/check/<id>`, `/api/eligibility/recommendations` (list) |
| 9 | Scholarship Matching | `m9_matching.py` | `GET /api/matching/all`, `/recommendations` (with profile gaps), `/check/<id>` |
| 10 | Recommendation Display | `m10_recommendation.py` | `GET /api/recommendations`, page `GET /recommendations` |
| 11 | Document Upload | `m11_document_upload.py` | `POST/GET /api/documents`, `DELETE /api/documents/<id>`, `GET /api/documents/checklist/<sid>` |
| 12 | Document Verification | `m12_document_verification.py` | `GET /api/verification/pending`, `/student/<id>`, `/<id>/file`, `POST /api/verification/<id>`; `GET/PUT /api/admin/scholarships/<id>/required-documents` |
| 13 | Application Submission | `m13_application_submission.py` | `POST /api/applications/<scholarship_id>/submit`, `GET .../<scholarship_id>/readiness` |
| 14 | Application Tracking | `m14_application_tracking.py` | `GET /api/applications`, `/api/applications/<application_id>`, `/summary`, `POST .../<application_id>/withdraw` |
| 15 | Application Approval | `m15_application_approval.py` | `GET /api/approval/queue`, `/api/approval/<id>`, `POST .../review`, `.../decide` |
| 16 | Admin Dashboard | `m16_admin_dashboard.py` | `GET /api/admin/dashboard`, page `GET /admin/dashboard` |

Note the two id types under `/api/applications`: `<scholarship_id>/submit` and `/readiness` take a **scholarship** id;
`/<application_id>` and `/withdraw` take an **application** id.

## Run
```
pip install -r requirements.txt
python seed.py                           # admin@example.com / Admin@12345 + sample scholarships
python app.py                            # http://127.0.0.1:5000
python test_flow.py                      # quick smoke test
python -m unittest discover -s tests -v  # 28 end-to-end integration tests
flask --app app create-admin             # create another admin
```
Auth uses Flask session cookies; the role is read from the database on every request. Set `SECRET_KEY` in production.
Delete any old `scholarship.db` from earlier versions before first run.

## Application life-cycle
`Submitted -> Under Review -> Approved | Rejected`; `Withdrawn` by the student until a decision. Every change is stored in `status_history`.

## Business rules
* Eligible = every criterion passes **and** no needed profile field is missing (missing data is reported, never treated as a pass).
* Applying needs: active scholarship, before deadline, eligible, every required document uploaded and not rejected, no duplicate.
* Approval needs every required document **Verified**; rejection needs a reason; Approved/Rejected/Withdrawn are final.
* Re-uploading a document replaces the file and resets it to Pending. Verified documents can't be deleted; documents used by an application under consideration can't be deleted.
* Uploads: PDF/PNG/JPG, 2 MB max, file signature checked, stored under a random name in `uploads/<user_id>/`.
* Document types: marksheet, income_certificate, caste_certificate, id_proof, bonafide_certificate, disability_certificate, photo, other.
* Scholarships that have applications can't be deleted (set `is_active` to false).
