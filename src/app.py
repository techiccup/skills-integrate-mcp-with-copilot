"""
High School Management System API

A super simple FastAPI application that allows students to view and sign up
for extracurricular activities at Mergington High School.
"""

from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.responses import RedirectResponse
from pydantic import BaseModel
import hashlib
import hmac
import os
import re
import secrets
import smtplib
import sqlite3
import ssl
import time
from dataclasses import dataclass
from email.message import EmailMessage
from pathlib import Path
from fastapi import Cookie, Depends, Request, Response

app = FastAPI(title="Mergington High School API",
              description="API for viewing and signing up for extracurricular activities")

# Mount the static files directory
current_dir = Path(__file__).parent
app.mount("/static", StaticFiles(directory=os.path.join(Path(__file__).parent,
          "static")), name="static")

SESSION_COOKIE = "activity_session"
SESSION_LIFETIME_SECONDS = 8 * 60 * 60
VERIFICATION_LIFETIME_SECONDS = 15 * 60
MAX_VERIFICATION_ATTEMPTS = 5
PASSWORD_HASH_ITERATIONS = 310_000
DATABASE_PATH = Path(os.getenv(
    "APP_DATABASE_PATH",
    str(Path(__file__).with_name("accounts.sqlite3"))
))


@dataclass
class SessionInfo:
    role: str
    expires_at: float
    name: str
    email: str
    student_id: int | None = None


sessions: dict[str, SessionInfo] = {}


class TeacherLogin(BaseModel):
    username: str
    password: str


class StudentRegistration(BaseModel):
    name: str
    email: str
    password: str


class StudentVerification(BaseModel):
    email: str
    code: str


class StudentEmail(BaseModel):
    email: str


class StudentLogin(BaseModel):
    email: str
    password: str


class StudentProfileUpdate(BaseModel):
    name: str
    email: str
    current_password: str


class StudentPasswordUpdate(BaseModel):
    current_password: str
    new_password: str


def account_connection() -> sqlite3.Connection:
    DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DATABASE_PATH)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.executescript(
        """
        CREATE TABLE IF NOT EXISTS students (
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE,
            password_salt TEXT NOT NULL,
            password_hash TEXT NOT NULL,
            verified INTEGER NOT NULL DEFAULT 0,
            created_at INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS verification_codes (
            student_id INTEGER PRIMARY KEY REFERENCES students(id) ON DELETE CASCADE,
            code_hash TEXT NOT NULL,
            expires_at INTEGER NOT NULL,
            attempts INTEGER NOT NULL DEFAULT 0
        );
        """
    )
    return connection


def hash_password(password: str, salt: bytes | None = None) -> tuple[str, str]:
    salt = salt or secrets.token_bytes(16)
    password_hash = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, PASSWORD_HASH_ITERATIONS
    )
    return salt.hex(), password_hash.hex()


def password_matches(password: str, salt: str, expected_hash: str) -> bool:
    if len(password) > 256:
        return False
    _, password_hash = hash_password(password, bytes.fromhex(salt))
    return hmac.compare_digest(password_hash, expected_hash)


def normalize_email(email: str) -> str:
    return email.strip().lower()


def validate_password(password: str):
    if len(password) < 12 or len(password) > 256:
        raise HTTPException(
            status_code=422,
            detail="Password must be between 12 and 256 characters"
        )


def validate_student_details(name: str, email: str, password: str | None = None):
    normalized_name = name.strip()
    normalized_email = normalize_email(email)
    if not normalized_name or len(normalized_name) > 100:
        raise HTTPException(status_code=422, detail="Enter a valid name")
    if (
        len(normalized_email) > 254
        or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", normalized_email)
        or not normalized_email.endswith("@mergington.edu")
    ):
        raise HTTPException(
            status_code=422,
            detail="Use a valid @mergington.edu school email address"
        )
    if password is not None:
        validate_password(password)
    return normalized_name, normalized_email


def send_verification_email(email: str, name: str, code: str):
    host = os.getenv("SMTP_HOST")
    sender = os.getenv("SMTP_FROM_EMAIL")
    if not host or not sender:
        raise HTTPException(
            status_code=503,
            detail="Email verification is not configured"
        )
    try:
        port = int(os.getenv("SMTP_PORT", "587"))
    except ValueError as error:
        raise HTTPException(
            status_code=503,
            detail="Email verification is not configured correctly"
        ) from error

    message = EmailMessage()
    message["Subject"] = "Verify your Mergington student account"
    message["From"] = sender
    message["To"] = email
    message.set_content(
        f"Hello {name},\n\nYour verification code is {code}. "
        "It expires in 15 minutes."
    )
    try:
        with smtplib.SMTP(host, port, timeout=10) as smtp:
            if os.getenv("SMTP_USE_TLS", "true").lower() == "true":
                smtp.starttls(context=ssl.create_default_context())
            username = os.getenv("SMTP_USERNAME")
            password = os.getenv("SMTP_PASSWORD")
            if username and password:
                smtp.login(username, password)
            smtp.send_message(message)
    except (OSError, smtplib.SMTPException) as error:
        raise HTTPException(
            status_code=503,
            detail="Could not send the verification email"
        ) from error


def send_new_verification_code(student_id: int, email: str, name: str):
    code = f"{secrets.randbelow(1_000_000):06d}"
    send_verification_email(email, name, code)
    connection = account_connection()
    try:
        connection.execute(
            """
            INSERT INTO verification_codes (student_id, code_hash, expires_at, attempts)
            VALUES (?, ?, ?, 0)
            ON CONFLICT(student_id) DO UPDATE SET
                code_hash = excluded.code_hash,
                expires_at = excluded.expires_at,
                attempts = 0
            """,
            (
                student_id,
                hashlib.sha256(code.encode("ascii")).hexdigest(),
                int(time.time()) + VERIFICATION_LIFETIME_SECONDS,
            ),
        )
        connection.commit()
    finally:
        connection.close()


def current_session(session: str | None) -> SessionInfo | None:
    if session is None:
        return None

    entry = sessions.get(session)
    if entry is None:
        return None
    if entry.expires_at <= time.time():
        sessions.pop(session, None)
        return None
    return entry


def create_session(
    request: Request,
    response: Response,
    role: str,
    name: str,
    email: str,
    student_id: int | None = None
):
    session = secrets.token_urlsafe(32)
    sessions[session] = SessionInfo(
        role=role,
        expires_at=time.time() + SESSION_LIFETIME_SECONDS,
        name=name,
        email=email,
        student_id=student_id,
    )
    response.set_cookie(
        key=SESSION_COOKIE,
        value=session,
        max_age=SESSION_LIFETIME_SECONDS,
        httponly=True,
        secure=request.url.scheme == "https",
        samesite="strict",
    )


def require_teacher(session: str | None = Cookie(default=None, alias=SESSION_COOKIE)):
    user = current_session(session)
    if user is None or user.role != "teacher":
        raise HTTPException(status_code=401, detail="Teacher login required")


@app.get("/auth/me")
def get_current_user(session: str | None = Cookie(default=None, alias=SESSION_COOKIE)):
    user = current_session(session)
    if user is None:
        return {"authenticated": False, "role": None}
    return {
        "authenticated": True,
        "role": user.role,
        "name": user.name,
        "email": user.email,
    }


@app.post("/auth/teacher/login")
def teacher_login(
    request: Request,
    response: Response,
    credentials: TeacherLogin
):
    configured_username = os.getenv("TEACHER_USERNAME")
    configured_password = os.getenv("TEACHER_PASSWORD")
    if not configured_username or not configured_password:
        raise HTTPException(
            status_code=503,
            detail="Teacher login is not configured"
        )
    if not (
        secrets.compare_digest(credentials.username, configured_username)
        and secrets.compare_digest(credentials.password, configured_password)
    ):
        raise HTTPException(status_code=401, detail="Invalid username or password")

    create_session(
        request, response, "teacher", "Teacher", configured_username
    )
    return {"message": "Logged in as teacher"}


@app.post("/auth/logout")
def logout(
    response: Response,
    session: str | None = Cookie(default=None, alias=SESSION_COOKIE)
):
    if session is not None:
        sessions.pop(session, None)
    response.delete_cookie(
        key=SESSION_COOKIE,
        httponly=True,
        samesite="strict",
    )
    return {"message": "Logged out"}


@app.post("/auth/student/register", status_code=202)
def register_student(registration: StudentRegistration):
    name, email = validate_student_details(
        registration.name, registration.email, registration.password
    )
    salt, password_hash = hash_password(registration.password)
    connection = account_connection()
    try:
        cursor = connection.execute(
            """
            INSERT INTO students (name, email, password_salt, password_hash, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (name, email, salt, password_hash, int(time.time())),
        )
        student_id = cursor.lastrowid
        if student_id is None:
            raise RuntimeError("Student account was created without an identifier")
        connection.commit()
    except sqlite3.IntegrityError as error:
        raise HTTPException(
            status_code=409,
            detail="An account already exists for this email"
        ) from error
    finally:
        connection.close()

    try:
        send_new_verification_code(student_id, email, name)
    except HTTPException:
        connection = account_connection()
        try:
            connection.execute("DELETE FROM students WHERE id = ?", (student_id,))
            connection.commit()
        finally:
            connection.close()
        raise
    return {
        "message": "Check your school email for a verification code",
        "email": email,
    }


@app.post("/auth/student/verify")
def verify_student_email(verification: StudentVerification):
    email = normalize_email(verification.email)
    if not re.fullmatch(r"\d{6}", verification.code):
        raise HTTPException(status_code=400, detail="Invalid or expired verification code")

    connection = account_connection()
    try:
        student = connection.execute(
            "SELECT id, verified FROM students WHERE email = ?", (email,)
        ).fetchone()
        if student is None or student["verified"]:
            raise HTTPException(
                status_code=400, detail="Invalid or expired verification code"
            )
        code = connection.execute(
            """
            SELECT code_hash, expires_at, attempts
            FROM verification_codes WHERE student_id = ?
            """,
            (student["id"],),
        ).fetchone()
        if code is None or code["expires_at"] <= int(time.time()):
            connection.execute(
                "DELETE FROM verification_codes WHERE student_id = ?",
                (student["id"],),
            )
            connection.commit()
            raise HTTPException(
                status_code=400, detail="Invalid or expired verification code"
            )
        submitted_hash = hashlib.sha256(verification.code.encode("ascii")).hexdigest()
        if not hmac.compare_digest(submitted_hash, code["code_hash"]):
            attempts = code["attempts"] + 1
            if attempts >= MAX_VERIFICATION_ATTEMPTS:
                connection.execute(
                    "DELETE FROM verification_codes WHERE student_id = ?",
                    (student["id"],),
                )
            else:
                connection.execute(
                    "UPDATE verification_codes SET attempts = ? WHERE student_id = ?",
                    (attempts, student["id"]),
                )
            connection.commit()
            raise HTTPException(
                status_code=400, detail="Invalid or expired verification code"
            )
        connection.execute(
            "UPDATE students SET verified = 1 WHERE id = ?", (student["id"],)
        )
        connection.execute(
            "DELETE FROM verification_codes WHERE student_id = ?", (student["id"],)
        )
        connection.commit()
    finally:
        connection.close()
    return {"message": "Email verified. You can now log in."}


@app.post("/auth/student/resend-verification", status_code=202)
def resend_student_verification(student_email: StudentEmail):
    email = normalize_email(student_email.email)
    connection = account_connection()
    try:
        student = connection.execute(
            "SELECT id, name, verified FROM students WHERE email = ?", (email,)
        ).fetchone()
    finally:
        connection.close()
    if student is None or student["verified"]:
        raise HTTPException(
            status_code=400, detail="Unable to send a verification code"
        )
    send_new_verification_code(student["id"], email, student["name"])
    return {"message": "A new verification code was sent"}


@app.post("/auth/student/login")
def student_login(
    request: Request,
    response: Response,
    credentials: StudentLogin
):
    email = normalize_email(credentials.email)
    connection = account_connection()
    try:
        student = connection.execute(
            """
            SELECT id, name, email, password_salt, password_hash, verified
            FROM students WHERE email = ?
            """,
            (email,),
        ).fetchone()
    finally:
        connection.close()
    if (
        student is None
        or not student["verified"]
        or not password_matches(
            credentials.password,
            student["password_salt"] if student else secrets.token_hex(16),
            student["password_hash"] if student else "0" * 64,
        )
    ):
        raise HTTPException(
            status_code=401, detail="Invalid credentials or email not verified"
        )
    create_session(
        request,
        response,
        "student",
        student["name"],
        student["email"],
        student["id"],
    )
    return {"message": "Logged in as student"}


def require_student(session: str | None = Cookie(default=None, alias=SESSION_COOKIE)):
    user = current_session(session)
    if user is None or user.role != "student":
        raise HTTPException(status_code=401, detail="Student login required")
    return user


@app.patch("/auth/student/profile")
def update_student_profile(
    profile: StudentProfileUpdate,
    user: SessionInfo = Depends(require_student)
):
    name, email = validate_student_details(profile.name, profile.email)
    connection = account_connection()
    try:
        student = connection.execute(
            """
            SELECT id, password_salt, password_hash FROM students WHERE id = ?
            """,
            (user.student_id,),
        ).fetchone()
        if student is None or not password_matches(
            profile.current_password,
            student["password_salt"] if student else secrets.token_hex(16),
            student["password_hash"] if student else "0" * 64,
        ):
            raise HTTPException(status_code=401, detail="Current password is incorrect")
        connection.execute(
            "UPDATE students SET name = ?, email = ? WHERE id = ?",
            (name, email, user.student_id),
        )
        connection.commit()
    except sqlite3.IntegrityError as error:
        raise HTTPException(
            status_code=409, detail="An account already exists for this email"
        ) from error
    finally:
        connection.close()

    user.name = name
    user.email = email
    return {"message": "Profile updated", "name": name, "email": email}


@app.post("/auth/student/password")
def update_student_password(
    password_update: StudentPasswordUpdate,
    user: SessionInfo = Depends(require_student)
):
    validate_password(password_update.new_password)
    connection = account_connection()
    try:
        student = connection.execute(
            """
            SELECT id, password_salt, password_hash FROM students WHERE id = ?
            """,
            (user.student_id,),
        ).fetchone()
        if student is None or not password_matches(
            password_update.current_password,
            student["password_salt"] if student else secrets.token_hex(16),
            student["password_hash"] if student else "0" * 64,
        ):
            raise HTTPException(status_code=401, detail="Current password is incorrect")
        salt, password_hash = hash_password(password_update.new_password)
        connection.execute(
            "UPDATE students SET password_salt = ?, password_hash = ? WHERE id = ?",
            (salt, password_hash, user.student_id),
        )
        connection.commit()
    finally:
        connection.close()
    return {"message": "Password updated"}


# In-memory activity database
activities = {
    "Chess Club": {
        "description": "Learn strategies and compete in chess tournaments",
        "category": "Games",
        "schedule": "Fridays, 3:30 PM - 5:00 PM",
        "max_participants": 12,
        "participants": ["michael@mergington.edu", "daniel@mergington.edu"]
    },
    "Programming Class": {
        "description": "Learn programming fundamentals and build software projects",
        "category": "Technology",
        "schedule": "Tuesdays and Thursdays, 3:30 PM - 4:30 PM",
        "max_participants": 20,
        "participants": ["emma@mergington.edu", "sophia@mergington.edu"]
    },
    "GitHub Skills": {
        "description": "Learn practical coding and collaboration skills using GitHub",
        "category": "Technology",
        "schedule": "Mondays and Wednesdays, 3:30 PM - 4:30 PM",
        "max_participants": 20,
        "participants": []
    },
    "Gym Class": {
        "description": "Physical education and sports activities",
        "category": "Sports",
        "schedule": "Mondays, Wednesdays, Fridays, 2:00 PM - 3:00 PM",
        "max_participants": 30,
        "participants": ["john@mergington.edu", "olivia@mergington.edu"]
    },
    "Soccer Team": {
        "description": "Join the school soccer team and compete in matches",
        "category": "Sports",
        "schedule": "Tuesdays and Thursdays, 4:00 PM - 5:30 PM",
        "max_participants": 22,
        "participants": ["liam@mergington.edu", "noah@mergington.edu"]
    },
    "Basketball Team": {
        "description": "Practice and play basketball with the school team",
        "category": "Sports",
        "schedule": "Wednesdays and Fridays, 3:30 PM - 5:00 PM",
        "max_participants": 15,
        "participants": ["ava@mergington.edu", "mia@mergington.edu"]
    },
    "Art Club": {
        "description": "Explore your creativity through painting and drawing",
        "category": "Arts",
        "schedule": "Thursdays, 3:30 PM - 5:00 PM",
        "max_participants": 15,
        "participants": ["amelia@mergington.edu", "harper@mergington.edu"]
    },
    "Drama Club": {
        "description": "Act, direct, and produce plays and performances",
        "category": "Arts",
        "schedule": "Mondays and Wednesdays, 4:00 PM - 5:30 PM",
        "max_participants": 20,
        "participants": ["ella@mergington.edu", "scarlett@mergington.edu"]
    },
    "Math Club": {
        "description": "Solve challenging problems and participate in math competitions",
        "category": "Academics",
        "schedule": "Tuesdays, 3:30 PM - 4:30 PM",
        "max_participants": 10,
        "participants": ["james@mergington.edu", "benjamin@mergington.edu"]
    },
    "Debate Team": {
        "description": "Develop public speaking and argumentation skills",
        "category": "Academics",
        "schedule": "Fridays, 4:00 PM - 5:30 PM",
        "max_participants": 12,
        "participants": ["charlotte@mergington.edu", "henry@mergington.edu"]
    }
}


@app.get("/")
def root():
    return RedirectResponse(url="/static/index.html")


@app.get("/activities")
def get_activities():
    return activities


@app.post("/activities/{activity_name}/signup")
def signup_for_activity(
    activity_name: str,
    email: str,
    _teacher: None = Depends(require_teacher)
):
    """Sign up a student for an activity"""
    # Validate activity exists
    if activity_name not in activities:
        raise HTTPException(status_code=404, detail="Activity not found")

    # Get the specific activity
    activity = activities[activity_name]

    # Validate student is not already signed up
    if email in activity["participants"]:
        raise HTTPException(
            status_code=400,
            detail="Student is already signed up"
        )

    # Add student
    activity["participants"].append(email)
    return {"message": f"Signed up {email} for {activity_name}"}


@app.delete("/activities/{activity_name}/unregister")
def unregister_from_activity(
    activity_name: str,
    email: str,
    _teacher: None = Depends(require_teacher)
):
    """Unregister a student from an activity"""
    # Validate activity exists
    if activity_name not in activities:
        raise HTTPException(status_code=404, detail="Activity not found")

    # Get the specific activity
    activity = activities[activity_name]

    # Validate student is signed up
    if email not in activity["participants"]:
        raise HTTPException(
            status_code=400,
            detail="Student is not signed up for this activity"
        )

    # Remove student
    activity["participants"].remove(email)
    return {"message": f"Unregistered {email} from {activity_name}"}
