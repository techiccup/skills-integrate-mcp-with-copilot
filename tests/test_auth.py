import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import HTTPException
from fastapi.testclient import TestClient

from src import app as app_module


class AuthenticationTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.original_database_path = app_module.DATABASE_PATH
        app_module.DATABASE_PATH = Path(self.temp_dir.name) / "accounts.sqlite3"
        app_module.sessions.clear()
        self.client = TestClient(app_module.app)
        self.registration = {
            "name": "Student One",
            "email": "student@mergington.edu",
            "password": "long-enough-password",
        }
        self.sent_codes = []

    def tearDown(self):
        self.client.close()
        app_module.DATABASE_PATH = self.original_database_path
        app_module.sessions.clear()
        self.temp_dir.cleanup()

    def send_code(self, email, name, code):
        self.sent_codes.append((email, name, code))

    def register_and_verify(self):
        with patch.object(app_module, "send_verification_email", self.send_code):
            response = self.client.post(
                "/auth/student/register", json=self.registration
            )
        self.assertEqual(response.status_code, 202, response.text)
        code = self.sent_codes[-1][2]
        verification = self.client.post(
            "/auth/student/verify",
            json={"email": self.registration["email"], "code": code},
        )
        self.assertEqual(verification.status_code, 200, verification.text)
        return code

    def login_student(self):
        return self.client.post(
            "/auth/student/login",
            json={
                "email": self.registration["email"],
                "password": self.registration["password"],
            },
        )

    def test_registration_requires_verification_and_code_is_single_use(self):
        with patch.object(app_module, "send_verification_email", self.send_code):
            response = self.client.post(
                "/auth/student/register", json=self.registration
            )
        self.assertEqual(response.status_code, 202, response.text)
        self.assertEqual(self.login_student().status_code, 401)

        invalid = self.client.post(
            "/auth/student/verify",
            json={"email": self.registration["email"], "code": "000000"},
        )
        self.assertEqual(invalid.status_code, 400)

        code = self.sent_codes[-1][2]
        verified = self.client.post(
            "/auth/student/verify",
            json={"email": self.registration["email"], "code": code},
        )
        self.assertEqual(verified.status_code, 200, verified.text)
        self.assertEqual(self.login_student().status_code, 200)
        self.assertEqual(
            self.client.get("/auth/me").json()["role"],
            "student",
        )
        reused = self.client.post(
            "/auth/student/verify",
            json={"email": self.registration["email"], "code": code},
        )
        self.assertEqual(reused.status_code, 400)

    def test_codes_expire_and_failed_attempts_invalidate_them(self):
        with patch.object(app_module, "send_verification_email", self.send_code):
            response = self.client.post(
                "/auth/student/register", json=self.registration
            )
        self.assertEqual(response.status_code, 202, response.text)

        connection = app_module.account_connection()
        connection.execute(
            "UPDATE verification_codes SET expires_at = ?",
            (int(time.time()) - 1,),
        )
        connection.commit()
        connection.close()
        expired = self.client.post(
            "/auth/student/verify",
            json={
                "email": self.registration["email"],
                "code": self.sent_codes[-1][2],
            },
        )
        self.assertEqual(expired.status_code, 400)

        with patch.object(app_module, "send_verification_email", self.send_code):
            resent = self.client.post(
                "/auth/student/resend-verification",
                json={"email": self.registration["email"]},
            )
        self.assertEqual(resent.status_code, 202, resent.text)
        for _ in range(app_module.MAX_VERIFICATION_ATTEMPTS):
            invalid = self.client.post(
                "/auth/student/verify",
                json={"email": self.registration["email"], "code": "000000"},
            )
            self.assertEqual(invalid.status_code, 400)
        locked_out = self.client.post(
            "/auth/student/verify",
            json={
                "email": self.registration["email"],
                "code": self.sent_codes[-1][2],
            },
        )
        self.assertEqual(locked_out.status_code, 400)

    def test_profile_and_password_changes_require_current_password(self):
        self.register_and_verify()
        self.assertEqual(self.login_student().status_code, 200)

        bad_profile = self.client.patch(
            "/auth/student/profile",
            json={
                "name": "Student Two",
                "email": "student2@mergington.edu",
                "current_password": "wrong-password",
            },
        )
        self.assertEqual(bad_profile.status_code, 401)
        updated = self.client.patch(
            "/auth/student/profile",
            json={
                "name": "Student Two",
                "email": "student2@mergington.edu",
                "current_password": self.registration["password"],
            },
        )
        self.assertEqual(updated.status_code, 200, updated.text)
        self.assertEqual(self.client.get("/auth/me").json()["email"], "student2@mergington.edu")

        password_change = self.client.post(
            "/auth/student/password",
            json={
                "current_password": self.registration["password"],
                "new_password": "another-long-password",
            },
        )
        self.assertEqual(password_change.status_code, 200, password_change.text)
        self.assertEqual(
            self.client.post(
                "/auth/student/login",
                json={
                    "email": "student2@mergington.edu",
                    "password": self.registration["password"],
                },
            ).status_code,
            401,
        )
        self.assertEqual(
            self.client.post(
                "/auth/student/login",
                json={
                    "email": "student2@mergington.edu",
                    "password": "another-long-password",
                },
            ).status_code,
            200,
        )

    def test_email_failure_does_not_leave_an_unverified_account(self):
        with patch.object(
            app_module,
            "send_verification_email",
            side_effect=HTTPException(status_code=503, detail="Email unavailable"),
        ):
            failed = self.client.post(
                "/auth/student/register", json=self.registration
            )
        self.assertEqual(failed.status_code, 503)

        with patch.object(app_module, "send_verification_email", self.send_code):
            retry = self.client.post(
                "/auth/student/register", json=self.registration
            )
        self.assertEqual(retry.status_code, 202, retry.text)

    def test_registration_requires_school_email_and_password_length(self):
        invalid_email = {**self.registration, "email": "student@example.com"}
        response = self.client.post(
            "/auth/student/register", json=invalid_email
        )
        self.assertEqual(response.status_code, 422)

        invalid_password = {**self.registration, "password": "short"}
        response = self.client.post(
            "/auth/student/register", json=invalid_password
        )
        self.assertEqual(response.status_code, 422)

    def test_students_cannot_manage_activity_signups(self):
        activities = self.client.get("/activities").json()
        self.assertIn("GitHub Skills", activities)
        categories = {activity["category"] for activity in activities.values()}
        self.assertEqual(
            categories,
            {"Academics", "Arts", "Games", "Sports", "Technology"},
        )
        self.register_and_verify()
        self.assertEqual(self.login_student().status_code, 200)
        response = self.client.post(
            "/activities/Chess Club/signup",
            params={"email": "another@mergington.edu"},
        )
        self.assertEqual(response.status_code, 401)

        self.client.post("/auth/logout")
        denied = self.client.post(
            "/activities/Chess Club/signup",
            params={"email": "another@mergington.edu"},
        )
        self.assertEqual(denied.status_code, 401)

        with patch.dict(
            "os.environ",
            {"TEACHER_USERNAME": "teacher", "TEACHER_PASSWORD": "secure-test-password"},
        ):
            logged_in = self.client.post(
                "/auth/teacher/login",
                json={"username": "teacher", "password": "secure-test-password"},
            )
        self.assertEqual(logged_in.status_code, 200, logged_in.text)
        allowed = self.client.post(
            "/activities/Chess Club/signup",
            params={"email": "another@mergington.edu"},
        )
        self.assertEqual(allowed.status_code, 200, allowed.text)


if __name__ == "__main__":
    unittest.main()
