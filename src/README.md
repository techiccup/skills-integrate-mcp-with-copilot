# Mergington High School Activities API

A super simple FastAPI application that allows students to view and sign up for extracurricular activities.

## Features

- View all available extracurricular activities
- Search activities by name, description, schedule, or category
- Filter activities by category and sort by name or start time
- Sign up for activities as an authenticated teacher
- View participants without logging in
- Teacher login and logout
- Student registration with email verification, login, and profile management

## Getting Started

1. Install the dependencies:

   ```
   pip install fastapi uvicorn
   ```

2. Configure teacher credentials without putting them in source control, then run the application:

   ```
   export TEACHER_USERNAME=teacher
   export TEACHER_PASSWORD='use-a-unique-secret'
   export SMTP_HOST=smtp.example.edu
   export SMTP_FROM_EMAIL=activities@mergington.edu
   # Configure SMTP_PORT, SMTP_USERNAME, SMTP_PASSWORD, and SMTP_USE_TLS as needed.
   uvicorn app:app --app-dir src --reload
   ```

3. Open your browser and go to:
   - API documentation: http://localhost:8000/docs
   - Alternative documentation: http://localhost:8000/redoc

## API Endpoints

| Method | Endpoint                                                          | Description                                                         |
| ------ | ----------------------------------------------------------------- | ------------------------------------------------------------------- |
| GET    | `/activities`                                                     | Get all activities with their details and current participant count |
| GET    | `/auth/me`                                                        | Check the current login state                                       |
| POST   | `/auth/teacher/login`                                              | Log in with configured teacher credentials                         |
| POST   | `/auth/student/register`                                           | Create an unverified student account                                |
| POST   | `/auth/student/verify`                                             | Verify a student email with its single-use code                     |
| POST   | `/auth/student/resend-verification`                                | Send a new verification code                                        |
| POST   | `/auth/student/login`                                              | Log in to a verified student account                                |
| PATCH  | `/auth/student/profile`                                            | Update student name or school email after password confirmation     |
| POST   | `/auth/student/password`                                           | Change a student password after confirming the current password    |
| POST   | `/auth/logout`                                                     | Log out                                                             |
| POST   | `/activities/{activity_name}/signup?email=student@mergington.edu` | Sign up a student (teacher login required)                          |
| DELETE | `/activities/{activity_name}/unregister?email=student@mergington.edu` | Unregister a student (teacher login required)                    |

The login is held in an HTTP-only, same-site session cookie. Configure
`TEACHER_USERNAME` and `TEACHER_PASSWORD` through your deployment's secret
manager; the application does not provide default credentials. Student
verification requires a working SMTP server configured with `SMTP_HOST` and
`SMTP_FROM_EMAIL`. SMTP authentication uses `SMTP_USERNAME` and
`SMTP_PASSWORD` when supplied, and TLS is enabled by default (`SMTP_USE_TLS`).
Student accounts are limited to `@mergington.edu` addresses and stored in the
SQLite database at `src/accounts.sqlite3` by default. Set `APP_DATABASE_PATH`
to choose a different database location.

## Tests

From the repository root, install the test client dependency and run the suites:

```
pip install -r requirements-test.txt
python -m unittest discover -s tests
node --test tests/test_frontend.js
```

## Data Model

The application uses a simple data model with meaningful identifiers:

1. **Activities** - Uses activity name as identifier:

   - Description
   - Category
   - Schedule
   - Maximum number of participants allowed
   - List of student emails who are signed up

2. **Student accounts** - Stored in SQLite and identified by school email:
   - Name
   - Salted password hash
   - Email verification status

Activity and signup data remains in memory and resets when the server restarts.
Student accounts persist in the configured SQLite database.
