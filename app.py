import os
import click
from flask import Flask, jsonify
from werkzeug.exceptions import HTTPException
from werkzeug.security import generate_password_hash
from datetime import timedelta

import config
from common.db import close_db, init_db, get_db
from modules.m1_registration import bp as registration_bp
from modules.m2_login import bp as login_bp
from modules.m3_personal_info import bp as personal_bp
from modules.m4_academic_info import bp as academic_bp
from modules.m5_scholarship_listing import bp as listing_bp
from modules.m6_scholarship_admin import bp as sch_admin_bp
from modules.m7_eligibility_criteria import bp as criteria_bp
from modules.m8_eligibility_verification import bp as eligibility_bp
from modules.m9_matching import bp as matching_bp
from modules.m10_recommendation import bp as recommendation_bp
from modules.m11_document_upload import bp as upload_bp
from modules.m12_document_verification import bp as verify_bp
from modules.m13_application_submission import bp as submit_bp
from modules.m14_application_tracking import bp as track_bp
from modules.m15_application_approval import bp as approval_bp
from modules.m16_admin_dashboard import bp as dashboard_bp

BLUEPRINTS = (registration_bp, login_bp, personal_bp, academic_bp, listing_bp, sch_admin_bp,
              criteria_bp, eligibility_bp, matching_bp, recommendation_bp, upload_bp, verify_bp,
              submit_bp, track_bp, approval_bp, dashboard_bp)


def create_app(database=None, upload_folder=None, testing=False):
    app = Flask(__name__)
    app.config.update(
        SECRET_KEY=config.SECRET_KEY,
        DATABASE=database or config.DATABASE,
        UPLOAD_FOLDER=upload_folder or config.UPLOAD_FOLDER,
        MAX_CONTENT_LENGTH=config.MAX_CONTENT_LENGTH,
        MAX_DOCUMENT_BYTES=config.MAX_DOCUMENT_BYTES,
        SESSION_COOKIE_HTTPONLY=config.SESSION_COOKIE_HTTPONLY,
        SESSION_COOKIE_SAMESITE=config.SESSION_COOKIE_SAMESITE,
        PERMANENT_SESSION_LIFETIME=timedelta(hours=config.SESSION_LIFETIME_HOURS),
        TESTING=testing,
    )
    os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)
    app.teardown_appcontext(close_db)
    for bp in BLUEPRINTS:
        app.register_blueprint(bp)
    with app.app_context():
        init_db()

    @app.get("/")
    def index():
        return jsonify(service="Scholarship Platform API", status="ok")

    @app.errorhandler(HTTPException)
    def http_error(e):                      # always JSON, never an HTML error page
        return jsonify(error=e.description if e.code != 413 else "Request too large"), e.code

    @app.cli.command("create-admin")
    @click.option("--name", prompt=True)
    @click.option("--email", prompt=True)
    @click.option("--password", prompt=True, hide_input=True, confirmation_prompt=True)
    def create_admin(name, email, password):
        """Create an admin account (admins cannot self-register)."""
        if len(password) < 8:
            raise click.ClickException("Password must be at least 8 characters")
        db = get_db()
        db.execute("INSERT INTO users(name,email,password_hash,role) VALUES (?,?,?,'admin')",
                   (name.strip(), email.strip().lower(), generate_password_hash(password)))
        db.commit()
        click.echo(f"Admin {email} created")

    return app


if __name__ == "__main__":
    create_app().run(debug=os.environ.get("FLASK_DEBUG") == "1")
