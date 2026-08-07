# PROJECT_KNOWLEDGE.md
### College Management System (College ERP) — Complete Engineering Knowledge Base

> This document is written so that an engineer who has **never seen this codebase** can understand it end-to-end: what it does, how it's built, how every module works, and why it was built this way. It doubles as an interview-prep companion.

---

## Table of Contents

1. [Executive Summary](#1-executive-summary)
2. [Technology Stack](#2-technology-stack)
3. [Project Architecture](#3-project-architecture)
4. [Folder Structure](#4-folder-structure)
5. [Frontend Analysis](#5-frontend-analysis)
6. [Backend Analysis](#6-backend-analysis)
7. [Database Documentation](#7-database-documentation)
8. [API / Endpoint Documentation](#8-api--endpoint-documentation)
9. [Authentication & Security](#9-authentication--security)
10. [Important Algorithms & Logic](#10-important-algorithms--logic)
11. [Complete User Journey](#11-complete-user-journey)
12. [Interview Preparation Notes](#12-interview-preparation-notes)
13. [Common Bugs & Debugging Guide](#13-common-bugs--debugging-guide)
14. [Future Improvements](#14-future-improvements)
15. [Project Explanation Scripts](#15-project-explanation-scripts)

---

## 1. Executive Summary

**Project name:** College Management System (College ERP) — "Minor Project"

**Purpose:** A single Django web application that digitizes the day-to-day academic administration of a college: student/staff onboarding, timetable creation, attendance, results, leave, feedback, notifications, MCQ testing, library issuance, fee tracking, and proctor (mentor) assignment.

**Problem being solved:** Colleges historically run these processes on paper or in scattered spreadsheets — attendance registers, handwritten leave slips, manually built timetables, marks recorded in notebooks. This creates data-integrity risk, duplicated effort, and no single source of truth. The system centralizes all of this behind one login-gated web app with role-specific views, and automates the hardest manual task (building a conflict-free weekly timetable) with a scheduling algorithm.

**Target users** (three roles, one `CustomUser` table, distinguished by `user_type`):
- **HOD / Admin (`user_type=1`)** — the principal/administrator. Owns staff/student/course/subject/session management, timetable, approvals, and analytics.
- **Staff / Teacher (`user_type=2`)** — takes attendance, enters results, uploads notes, creates MCQ tests, requests/schedules extra classes, applies for leave, and (if assigned) acts as a proctor for a group of students.
- **Student (`user_type=3`)** — views their own attendance, results, timetable, notes, takes tests, applies for leave, pays fees, and browses the library catalog.

**Key features:**
- Role-based dashboards (Admin / Staff / Student) with chart-driven analytics (attendance trends, feedback trends, leave composition, notification trends)
- Automated timetable generation via a **greedy randomized heuristic** with hard-constraint enforcement (no staff/room/section double-booking)
- Attendance capture and reporting (per subject/section/date)
- Results entry with a 5-component breakdown: Test 1, Test 2, Quiz, Experiential Learning, SEE (Semester End Exam)
- Leave request workflow (student & staff) with optional file attachments and HOD approval
- Feedback channel between staff/students and HOD with reply capability
- Push-style in-app notifications (with Firebase Cloud Messaging scaffolding)
- "Extra class" workflow: staff mark themselves unavailable → system frees that slot → other staff can claim it, or staff can request/HOD can directly schedule ad-hoc extra classes
- MCQ test authoring and auto-graded student submissions
- Library book catalog + issue/return tracking
- Fee payment submission (with receipt upload) and staff review workflow
- Proctor (mentor) assignment linking one staff member to a capped number of students

---

## 2. Technology Stack

### Backend
- **Python 3.10+** (project also carries a legacy `env310`/`.venv310` and a `distutils` shim package for Python-version compatibility, since `distutils` was removed from the stdlib in newer Python versions and Django 3.1 still imports it)
- **Django 3.1.1** — the entire application follows Django's MVT (Model-View-Template) pattern, no DRF/REST layer
- **Gunicorn 20.0.4** — production WSGI server (see `Procfile`)
- **WhiteNoise 5.2.0** — serves compressed static assets directly from Django/Gunicorn without a separate Nginx/CDN layer
- **dj-database-url 0.5.0** — parses a `DATABASE_URL` env var for production DB config (currently only wired in when MongoDB isn't selected)
- **Pillow** — image handling for profile pictures / uploaded files
- **requests** — general-purpose HTTP client (available for outbound calls, e.g. notification integrations)

### Frontend
- Server-rendered **Django templates** (no SPA framework — no React/Vue/Angular)
- **AdminLTE** (Bootstrap 4–based admin dashboard template) for all authenticated UI — `main_app/static/dist/css/adminlte.min.css`, `dist/js/adminlte.min.js`
- Bootstrap 4, jQuery, Chart.js (dashboard graphs), DataTables, Select2, Font Awesome — bundled as part of AdminLTE's asset set
- Custom login page assets: `dist/js/login-modern.js`, `dist/css/login-modern.css`
- `firebase-messaging-sw.js` served dynamically by Django (`views.showFirebaseJS`) to support Firebase Cloud Messaging (FCM) push notifications in-browser

### Database
- **SQLite** (`db.sqlite3`) — default for local development, zero-config
- **MongoDB (optional, via Djongo)** — if the `MONGODB_URI` environment variable is set, `settings.py` swaps the Django DB engine to `'djongo'` and points it at the given Mongo connection string. **Note:** `djongo` is not actually listed in `requirements.txt`, so this path is currently non-functional until that dependency is added — see [Section 13](#13-common-bugs--debugging-guide).
- **MySQL (optional)** — `mysql-connector==2.2.9` is present in requirements as an alternative production RDBMS, but nothing in `settings.py` wires it in by default; a developer would need to edit `DATABASES` manually.

### APIs
- No external third-party REST APIs are called by the core business logic.
- **Firebase Cloud Messaging** is scaffolded (client registers an `fcm_token` against `CustomUser`, and a service-worker JS file is served) for push notifications, but the actual FCM send integration is not implemented in view code beyond token storage.
- The application itself only exposes internal AJAX endpoints (JSON) consumed by its own templates — it is not a public/consumable API.

### Libraries and frameworks (Python side, from `requirements.txt`)
```
Django==3.1.1
mysql-connector==2.2.9
virtualenv==20.0.31
dj-database-url==0.5.0
gunicorn==20.0.4
whitenoise==5.2.0
Pillow
requests
```

### Development tools
- **Git** for version control
- **Conda** environment file `college-erp.yml` (Python 3.7 + core deps) — an older/alternate environment spec than the `.venv310` used more recently
- **Docker**: a `Dockerfile` exists for containerized deployment
- Deployment target: **Heroku-style** (`Procfile` present, `ALLOWED_HOSTS` comment references a `herokuapp.com` domain)
- `.github/` directory exists but is **empty** — no CI/CD workflows are configured
- Utility scripts under `scripts/` for admin provisioning and data resets (see [Section 4](#4-folder-structure))

---

## 3. Project Architecture

### High-level architecture

This is a **monolithic server-rendered Django application** — a single deployable unit, no microservices, no separate frontend build. All business logic, templating, and static asset serving happen inside one Django process (fronted by Gunicorn + WhiteNoise in production).

```
                         ┌─────────────────────────────┐
                         │        Browser (client)     │
                         │  HTML + jQuery + Chart.js    │
                         └──────────────┬───────────────┘
                                        │ HTTP(S)
                                        ▼
                         ┌─────────────────────────────┐
                         │   Gunicorn (WSGI server)     │
                         │  + WhiteNoise (static files) │
                         └──────────────┬───────────────┘
                                        │
                                        ▼
                         ┌─────────────────────────────┐
                         │        Django Project        │
                         │ college_management_system/   │
                         │   settings.py / urls.py /wsgi│
                         └──────────────┬───────────────┘
                                        │
                    ┌───────────────────┼────────────────────┐
                    ▼                   ▼                    ▼
        ┌───────────────────┐ ┌─────────────────┐  ┌──────────────────┐
        │ LoginCheckMiddleWare│ │  main_app.urls  │  │ django.contrib.* │
        │ (RBAC gate, custom)│ │ (routing table) │  │ (admin, auth,    │
        └───────────┬────────┘ └────────┬─────────┘  │  sessions, etc.)│
                    │                   │             └──────────────────┘
                    ▼                   ▼
        ┌─────────────────────────────────────────────┐
        │                main_app                       │
        │  views.py / hod_views.py / staff_views.py /    │
        │  student_views.py / EditResultView.py          │
        │  forms.py / models.py / scheduling.py /         │
        │  EmailBackend.py / middleware.py                │
        └───────────────────┬───────────────────────────┘
                            ▼
              ┌───────────────────────────┐
              │   Database (SQLite / Mongo │
              │   via Djongo / MySQL)      │
              └───────────────────────────┘
```

**Why a monolith, and why server-rendered templates?** This is a Django-idiomatic student/academic project: a single app (`main_app`) contains all models/views, and Django's template engine renders HTML directly rather than shipping a JSON API to a separate SPA. This keeps the architecture simple to reason about and deploy (one process, one repo, no CORS/auth-token complexity) — appropriate for the project's scope (a college's internal tool, not a public multi-client product).

### Data flow

1. Browser submits an HTTP request (GET for pages, POST for forms/AJAX).
2. Django's middleware chain runs (see [Section 6](#6-backend-analysis) for the exact order), including the **custom `LoginCheckMiddleWare`**, which is the architectural backbone of the app's access control.
3. `main_app/urls.py` resolves the path to a view function (or the `EditResultView` class-based view).
4. The view:
   - Reads/writes via Django ORM against `main_app/models.py`
   - Validates input using a `ModelForm`/`Form` from `forms.py` where applicable
   - For timetable creation, may call into `scheduling.py`'s heuristic engine
5. The view renders a template from `main_app/templates/{hod_template,staff_template,student_template}/` (or returns `JsonResponse` for AJAX endpoints like `get_sections`, `get_students`, `check_email_availability`).
6. The response (HTML or JSON) returns to the browser; AJAX-heavy pages (attendance taking, dependent dropdowns) update the DOM via jQuery without a full page reload.

### Request-response flow (concrete example: taking attendance)

```
Teacher clicks "Take Attendance"
        │
        ▼
GET /staff/attendance/take/  → staff_views.staff_take_attendance
        │  (renders subject/section picker)
        ▼
AJAX POST /staff/get_sections/ → staff_views.get_sections   (JSON: sections for chosen course)
        │
        ▼
AJAX POST /staff/get_students/ → staff_views.get_students   (JSON: students for chosen section)
        │
        ▼
Teacher marks present/absent, clicks Save
        │
        ▼
POST /staff/attendance/save/ → staff_views.save_attendance
        │  1. creates one Attendance row (session, subject, date)
        │  2. creates one AttendanceReport row PER student (status: present/absent)
        ▼
Response → success message → teacher redirected/confirmed
```

This "one event row + many per-student report rows" pattern (`Attendance` → `AttendanceReport`) repeats conceptually for notifications, results, and MCQ submissions, and is a deliberate normalization choice — see [Section 10](#10-important-algorithms--logic).

### Component interactions

- **Models** (`models.py`) are the single source of truth for schema; every view imports from here.
- **Signals** (`post_save` on `CustomUser`) auto-create the matching `Admin`/`Staff`/`Student` profile row the moment a user account is created — views never manually create profile rows.
- **Forms** (`forms.py`) are the validation boundary between raw POST data and models; almost every "add/edit" view pairs with exactly one `ModelForm`.
- **Middleware** (`middleware.py`) is the single choke point for authorization — individual views do **not** re-check role permissions themselves; they trust the middleware already filtered out cross-role access based on which `*_views` module the view function lives in.
- **Scheduling engine** (`scheduling.py`) is called only from `hod_views.manage_timetable` (the "Auto-Generate" action) and writes directly to `TimetableEntry` via the model's own `full_clean()`/`clean()` validation, so the constraint logic lives once, in the model, and is reused by both manual entry and auto-generation.

---

## 4. Folder Structure

```
Minorproj/
├── PROJECT_DOCUMENTATION.md      # Beginner-oriented guide, already written (see below)
├── RESUME_ENTRY.md               # Resume/portfolio bullet points
├── DOCUMENTATION.html / .jpeg    # Exported/rendered copies of docs
├── Project_Documentation.pdf
└── minor_project/                # <-- THE ACTUAL DJANGO PROJECT ROOT
    ├── manage.py                     # Django CLI entrypoint (runserver, migrate, etc.)
    ├── requirements.txt              # Python dependencies (pinned)
    ├── Dockerfile                    # Container build definition
    ├── Procfile                      # Heroku-style process definition (gunicorn)
    ├── college-erp.yml               # Conda environment spec (legacy/alt)
    ├── db.sqlite3                    # Default local dev database file
    ├── README.md                     # Setup/quick-start guide, demo accounts, feature list
    ├── LICENSE
    ├── .gitignore
    ├── .github/                      # CI config directory — currently EMPTY (no workflows)
    │
    ├── college_management_system/    # Django "project" package (global config)
    │   ├── __init__.py
    │   ├── settings.py                # All Django settings — DB, auth backend, middleware,
    │   │                               #   email, static/media, security. See Section 6/9.
    │   ├── urls.py                    # Root URL conf — includes main_app.urls, admin, auth,
    │   │                               #   serves static/media in dev
    │   ├── wsgi.py                    # WSGI entrypoint (used by gunicorn in prod)
    │   └── asgi.py                    # ASGI entrypoint (present but unused — sync-only app)
    │
    ├── main_app/                     # THE Django "app" — 100% of business logic lives here
    │   ├── __init__.py
    │   ├── apps.py                    # MainAppConfig — app registration
    │   ├── admin.py                   # Django admin site registrations (see Section 6)
    │   ├── models.py                  # ALL data models (see Section 7) — the schema source of truth
    │   ├── forms.py                   # ModelForms/Forms — the validation layer, one per major model
    │   ├── views.py                   # Auth + shared utility views (login, logout, FCM SW)
    │   ├── hod_views.py                # Admin/HOD-only views — depends on models.py, forms.py
    │   ├── staff_views.py              # Staff-only views — attendance, results, notes, tests, library
    │   ├── student_views.py            # Student-only views — read/consume-oriented views
    │   ├── EditResultView.py           # One class-based view (CBV) for editing student results
    │   ├── middleware.py               # LoginCheckMiddleWare — the RBAC gate for every request
    │   ├── EmailBackend.py             # Custom Django auth backend — login by email, not username
    │   ├── scheduling.py               # Greedy heuristic timetable auto-generation algorithm
    │   ├── tests.py                    # Placeholder test file (minimal/no real coverage)
    │   ├── urls.py                     # App-level URL patterns — maps paths to the *_views modules
    │   ├── migrations/                 # 15 migration files — full schema evolution history
    │   ├── static/                     # AdminLTE framework + custom CSS/JS (see Section 5)
    │   ├── templates/                  # All HTML templates, split by role (see Section 5)
    │   └── tests/                      # (directory placeholder alongside tests.py)
    │
    ├── media/                        # User-uploaded files at runtime (profile pics, notes,
    │                                   #   leave attachments, fee receipts) — served via MEDIA_URL
    │
    ├── scripts/                      # One-off/admin utility scripts, run manually via `python scripts/x.py`
    │   ├── create_admin.py            # Provisions/repairs a superuser HOD account
    │   ├── reset_staff_student.py     # Wipes all staff/student data (keeps admin) — dev/demo reset tool
    │   └── test_distutils_import.py   # Verifies distutils.version.LooseVersion import works (Py3.10+ check)
    │
    ├── distutils/                    # Local shim package providing `distutils.version.LooseVersion`
    │                                   #   (works around distutils removal from newer Python stdlibs,
    │                                   #    since Django 3.1 still imports it internally)
    │
    ├── docs/
    │   └── unavailability_extra_classes.md   # Developer changelog for the unavailability/extra-class
    │                                           #   feature — documents a real bug fix + reasoning
    │
    ├── .venv/ , .venv310/ , env310/  # Local virtual environments (not meant to be committed/shared)
    └── __pycache__/                  # Compiled bytecode cache
```

**How the pieces depend on each other (import graph, simplified):**

```
urls.py ──> {views, hod_views, staff_views, student_views, EditResultView}
              │
              ├──> forms.py ──> models.py
              ├──> models.py (direct ORM queries)
              └──> scheduling.py ──> models.py (hod_views.manage_timetable only)

middleware.py ──> inspects view_func.__module__ to decide access (no direct import of views)
EmailBackend.py ──> models.py (CustomUser) — wired in via settings.AUTHENTICATION_BACKENDS
admin.py ──> models.py — registers models with Django's built-in admin site
```

---

## 5. Frontend Analysis

There is no separate frontend build system — the "frontend" is a set of Django templates rendered server-side, styled with the AdminLTE Bootstrap 4 theme, and enhanced with jQuery-driven AJAX for dynamic bits.

### Pages (grouped by role, under `main_app/templates/`)

**Shared**
- `main_app/login.html` — email/password login form (the only unauthenticated page besides Django's built-in password-reset flow under `registration/`)
- `main_app/base.html` — the master layout (AdminLTE shell: sidebar, topbar, notification bell) that every role template `{% extends %}`

**`hod_template/` (Admin)**
- `home_content.html` — main dashboard with charts/totals
- `add_staff_template.html`, `add_student_template.html`, `add_course_template.html`, `add_subject_template.html`, `add_session_template.html`
- `edit_staff_template.html`, `edit_student_template.html`, `edit_course_template.html`, `edit_subject_template.html`, `edit_session_template.html`
- `manage_staff.html`, `manage_student.html`, `manage_course.html`, `manage_subject.html`, `manage_session.html` — DataTables-style list views
- `admin_view_attendance.html`, `admin_view_profile.html`
- `staff_feedback.html`, `student_feedback.html` — feedback inbox + reply form
- `view_staff_leave.html`, `view_student_leave.html` — leave approval queues
- `manage_timetable.html` — the most complex admin page: room form + entry form + audit/coverage table + "Auto-Generate" trigger
- `manage_extra_requests.html`, `extra_classes_dashboard.html`, `extra_class_schedule_admin.html`, `view_staff_unavailability.html`
- `manage_proctors.html`
- `admin_notify_staff.html`, `admin_notify_student.html`

**`staff_template/` (Staff)**
- `home_content.html`, `staff_view_profile.html`
- `staff_take_attendance.html`, `staff_update_attendance.html`
- `staff_add_result.html`, `edit_student_result.html`
- `timetable.html`, `unavailability.html`, `extra_class_schedule.html`, `extra_class_request.html`, `extra_slots.html`, `extra_classes_course.html`
- `staff_manage_notes.html`, `staff_manage_tests.html`, `staff_add_question.html`
- `proctor_dashboard.html`
- `staff_apply_leave.html`, `staff_feedback.html`, `staff_view_notification.html`
- `add_book.html` (+ issue/view-issued-book templates)

**`student_template/` (Student)**
- `home_content.html`, `student_view_profile.html`
- `student_view_attendance.html`, `student_apply_leave.html`, `student_feedback.html`
- `student_view_result.html`, `student_view_notes.html`
- `student_available_tests.html`, `student_take_test.html`
- `timetable.html`, `extra_classes.html`, `fees.html`
- `student_view_notification.html`, `view_books.html`

### Components
There is no componentized JS framework; "components" are Django template partials/includes plus reusable AdminLTE widgets (info-boxes, small-boxes, cards, DataTables) repeated across pages. The sidebar/topbar nav in `base.html` is conditionally rendered based on the logged-in user's `user_type`.

### Routing
All routing is server-side via `main_app/urls.py` (Django's URL dispatcher) — there is no client-side router. Every navigation is a full page load except for the AJAX calls listed in [Section 8](#8-api--endpoint-documentation).

### State management
There is no client-side state store (no Redux/Vuex/Context). State lives in:
- The Django **session** (server-side, cookie-referenced) for "who is logged in"
- The **database** for all durable application state
- Transient in-page JS state (jQuery variables) only for things like the currently selected course in a dependent-dropdown chain (course → section → students)

### User flow (typical staff attendance session)
1. Login → redirected to `staff_home` (role-based redirect from `doLogin`)
2. Navigate to "Take Attendance" → `staff_take_attendance` renders subject/section pickers
3. Selecting a course fires AJAX to `get_sections`; selecting a section fires AJAX to `get_students` — both populate the next `<select>`/table without reloading the page
4. Submitting the form POSTs to `save_attendance`, which bulk-creates one `Attendance` + N `AttendanceReport` rows

### Important UI logic
- **Cascading dropdowns**: Course → Section → Students (staff attendance), and Staff → Course → Subject (Admin's `AdminExtraClassScheduleForm`) are implemented via AJAX endpoints returning JSON, consumed by jQuery `.change()` handlers.
- **Inline error rendering**: per the developer's own fix documented in `docs/unavailability_extra_classes.md`, unavailability and extra-class-scheduling forms render `{{ form.non_field_errors }}` directly in the template instead of redirecting away on failure, so users don't lose their input on a validation error.
- **Dashboard charts**: `hod_views.admin_home` computes ~20 context variables (7-day notification trend, 14-day attendance trend, 14-day feedback trend, 30-day leave composition, per-subject/per-course counts) which the template feeds into Chart.js.

---

## 6. Backend Analysis

### Server setup
- **Django project**: `college_management_system` (settings/urls/wsgi/asgi)
- **App**: `main_app` (`MainAppConfig` in `apps.py`)
- **Entry points**: `manage.py` for local dev (`runserver`), `wsgi.py` for Gunicorn in production
- **Static files**: served via `whitenoise.middleware.WhiteNoiseMiddleware` using `STATICFILES_STORAGE = 'whitenoise.storage.CompressedManifestStaticFilesStorage'`, `STATIC_ROOT = BASE_DIR/static`, `STATIC_URL = '/static/'`
- **Media files**: `MEDIA_ROOT = BASE_DIR/media`, `MEDIA_URL = '/media/'` — served by Django directly in dev via the `static()` helper in `urls.py`; in production this would typically need a real file host (not currently configured — WhiteNoise only serves *static*, not user-uploaded *media*)
- **Templates**: `DIRS: ['main_app/templates']`, `APP_DIRS: True`, standard context processors (debug, request, auth, messages)
- **Timezone**: `Asia/Kolkata`, `USE_TZ = True`

### Database config (verbatim behavior)
```python
# Default: SQLite
DATABASES = {'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': BASE_DIR/'db.sqlite3'}}

# If MONGODB_URI env var is set, override to Djongo/MongoDB:
MONGODB_URI = os.environ.get('MONGODB_URI')
MONGODB_DB_NAME = os.environ.get('MONGODB_DB_NAME', 'cms')
if MONGODB_URI:
    DATABASES['default'] = {
        'ENGINE': 'djongo',
        'NAME': MONGODB_DB_NAME,
        'ENFORCE_SCHEMA': False,
        'CLIENT': {'host': MONGODB_URI},
    }

# If MONGODB_URI is NOT set, dj_database_url is applied instead (production RDBMS URL support)
```

### Middleware stack (exact order — order matters in Django)
1. `django.middleware.security.SecurityMiddleware`
2. `django.contrib.sessions.middleware.SessionMiddleware`
3. `django.middleware.common.CommonMiddleware`
4. `django.middleware.csrf.CsrfViewMiddleware`
5. `django.contrib.auth.middleware.AuthenticationMiddleware`
6. `django.contrib.messages.middleware.MessageMiddleware`
7. `django.middleware.clickjacking.XFrameOptionsMiddleware`
8. `whitenoise.middleware.WhiteNoiseMiddleware`
9. **`main_app.middleware.LoginCheckMiddleWare`** ← custom, runs last, enforces RBAC

### `LoginCheckMiddleWare` — the authorization gate
```python
class LoginCheckMiddleWare(MiddlewareMixin):
    def process_view(self, request, view_func, view_args, view_kwargs):
        modulename = view_func.__module__
        if request.user.is_authenticated:
            if request.user.user_type == '1':      # HOD
                if modulename == 'main_app.student_views':
                    return redirect('admin_home')
            elif request.user.user_type == '2':     # Staff
                if modulename in ('main_app.student_views', 'main_app.hod_views'):
                    return redirect('staff_home')
            elif request.user.user_type == '3':     # Student
                if modulename in ('main_app.hod_views', 'main_app.staff_views'):
                    return redirect('student_home')
            else:
                return redirect('login_page')
        else:
            if modulename in ('main_app.views',) or 'django.contrib.auth.views' in modulename:
                pass  # allow login page, password reset, etc.
            else:
                return redirect('login_page')
```
This is the **single architectural decision that makes RBAC work without decorating every view**: authorization is decided purely by *which Python module the target view function lives in*, not by per-view decorators. That's why views are physically separated into `hod_views.py` / `staff_views.py` / `student_views.py` — the file a view lives in **is** its permission boundary.

### API endpoints
See full table in [Section 8](#8-api--endpoint-documentation).

### Authentication
See [Section 9](#9-authentication--security).

### Business logic
Covered in detail per view group below.

#### `views.py` — shared/auth
- `login_page` — renders login form; if already authenticated, redirects by role
- `doLogin` — authenticates via `EmailBackend`, calls `login()`, redirects by `user_type` (1→`admin_home`, 2→`staff_home`, 3→`student_home`)
- `logout_user` — calls `logout()`, redirects to `/`
- `get_attendance` — CSRF-exempt POST; returns JSON attendance records for a subject+session
- `showFirebaseJS` — serves the FCM service worker script with (hardcoded) Firebase project config

#### `hod_views.py` — Admin/HOD (dashboards, CRUD, approvals)
- `admin_home` — builds the analytics dashboard: totals (staff/students/courses/subjects/attendance), per-subject attendance chart, per-course/subject student counts, staff feedback chart, leave trend, 7-day notification trend, recent notifications, 14-day attendance/feedback trends, 30-day leave composition
- `add_staff` / `add_student` / `add_course` / `add_subject` / `add_session` — standard create flows: build `CustomUser` (for staff/student) with correct `user_type`, save uploaded profile picture via `FileSystemStorage`, then populate the linked `Staff`/`Student` profile fields (course, section, session, semester, sections/semesters M2M for staff)
- `manage_staff/student/course/subject/session` — list views; `edit_*` — update views; `delete_*` — delete views
- `check_email_availability` — CSRF-exempt AJAX; returns JSON boolean for live email-uniqueness validation on the add-staff/add-student forms
- `manage_timetable` — the most complex view: branches on POST payload to (a) create a `Room`, (b) create a `TimetableEntry` manually, (c) erase all entries for a session, or (d) call `scheduling.generate_for_session()` to auto-generate; also computes and displays a coverage/conflict audit
- `manage_extra_requests` / `update_extra_request_status` — approve/reject/cancel staff extra-class requests; notifies the requesting staff member and logs to `TimetableAuditLog`
- `extra_classes_dashboard` / `update_extra_class_status` — HOD oversight of scheduled extra classes
- `admin_schedule_extra_class` — HOD can directly create an `ExtraClassSchedule`, choosing the staff member themselves (unlike the staff-side version where staff is implicit)
- `view_staff_unavailability` — read-only list of `StaffUnavailability`
- `manage_proctors` — assign a `Staff` as `ProctorAssignment.proctor` for a `Student`; calls the model's own `clean()` to enforce same-course + 25-student load cap
- `admin_view_attendance` / `get_admin_attendance` — filtered attendance viewing
- `staff_feedback_message` / `student_feedback_message` — feedback inbox + reply
- `view_staff_leave` / `view_student_leave` — leave approval queues
- `admin_notify_staff` / `admin_notify_student` / `send_staff_notification` / `send_student_notification` — broadcast notification creation (fan-out: one `NotificationStaff`/`NotificationStudent` row per recipient)
- `admin_reset_maintenance` — maintenance-mode/reset entry point (admin-triggered housekeeping)

#### `staff_views.py` — Staff (attendance, results, scheduling, library, notes, tests)
- `staff_home`, `staff_timetable`, `staff_view_profile` — dashboard/profile
- `staff_take_attendance`, `get_sections`, `get_students`, `save_attendance`, `staff_update_attendance`, `get_student_attendance`, `update_attendance` — attendance capture and correction, with AJAX-driven cascading dropdowns
- `staff_add_result`, `fetch_student_result` — enter the 5-component result per student/subject
- `staff_mark_unavailability` — creates `StaffUnavailability` (supports one-off, recurring-weekly with an end date, and one-time exceptions to a recurring pattern); logs to `TimetableAuditLog`; notifies affected students/staff; **wrapped in try/except with `logger.exception()`** so a downstream failure (e.g. notification send) doesn't roll back the saved unavailability record, and the user sees a generic error instead of a raw traceback
- `staff_schedule_extra_class` — creates `ExtraClassSchedule` with a specific `start_datetime`; relies on the model's `clean()` for conflict detection; **on validation failure, re-renders the same page with inline errors instead of redirecting**, preserving the user's input (a specific UX fix documented in `docs/unavailability_extra_classes.md`)
- `staff_extra_class_request` — creates `ExtraClassRequest` (a *request* for HOD approval, distinct from directly scheduling)
- `staff_available_extra_slots`, `staff_claim_extra_slot` — lists unclaimed `ExtraClassAvailability` slots for the staff's course; claiming is wrapped in `@transaction.atomic` and validates the subject is taught by the claiming staff and offered in that course before creating a `TimetableEntry` from the slot
- `staff_course_extra_classes` — view extra classes scheduled within the staff's course
- `staff_manage_notes` — upload/list `Note` files per subject
- `staff_manage_tests`, `staff_toggle_test_active`, `staff_add_question` — MCQ test authoring, one question (with 4 options + correct-answer flag) at a time
- `staff_apply_leave`, `staff_feedback` — self-service forms
- `proctor_dashboard` — lists assigned students (via `ProctorAssignment`) and surfaces pending fee reviews
- `staff_review_fee` — approve/reject a `FeePayment`, recording `reviewed_by`/`reviewed_at`
- `add_book`, `issue_book`, `view_issued_book` — library management
- `staff_fcmtoken`, `staff_view_notification` — push-token registration and notification inbox

#### `student_views.py` — Student (mostly read + self-service submission)
- `student_home`, `student_view_profile`, `student_timetable`
- `student_view_attendance` — present/absent/leave summary by subject
- `student_apply_leave` — leave request with optional attachment upload to `leave_attachments/`
- `student_view_result` — component breakdown (test1/test2/quiz/experiential/see) + frontend-computed total
- `student_view_notes` — browse/download notes for their subjects
- `student_available_tests`, `student_take_test` — lists active tests (respecting `scheduled_at`), grades on submission by comparing selected `MCQOption.is_correct`, enforces one submission per student per test via a DB unique constraint
- `student_extra_classes` — view extra classes scheduled in their course
- `student_fees` — view fee history and submit a new `FeePayment` (receipt upload, status starts `"pending"`)
- `student_feedback`, `student_fcmtoken`, `student_view_notification`
- `view_books` — library catalog browsing

#### `EditResultView.py` — class-based view
`EditResultView(View)`:
- `get()` — renders `EditResultForm` filtered to the logged-in staff's subjects
- `post()` — looks up the existing `StudentResult` for the chosen student+subject, updates the 5 components, saves; catches `StudentResult.DoesNotExist` and generic exceptions gracefully

### Middleware (recap)
Already detailed above — `LoginCheckMiddleWare` is the sole custom middleware and the crux of the app's security model.

### Authentication
Covered fully in [Section 9](#9-authentication--security).

---

## 7. Database Documentation

The schema lives entirely in `main_app/models.py`, evolved across **15 migrations** (Nov 6 → Nov 26, based on migration filenames — reflecting rapid, iterative feature growth: initial schema → timetable → subject credits → sections/semesters → fee-submission changes → MCQ scheduling → leave attachments → result component restructuring).

### Tables (models) grouped by domain

**Identity & Roles**
| Model | Key fields | Notes |
|---|---|---|
| `CustomUser` | `email` (unique, is login ID), `user_type` (1/2/3), `gender`, `profile_pic`, `address`, `fcm_token`, `created_at`, `updated_at` | Extends `AbstractUser`; `USERNAME_FIELD = 'email'`; custom manager `CustomUserManager` |
| `Admin` | `admin` → OneToOne `CustomUser` | HOD profile |
| `Staff` | `admin` → OneToOne `CustomUser`; `course` → FK `Course`; `sections` → M2M `Section`; `semesters` → M2M `Semester` | |
| `Student` | `admin` → OneToOne `CustomUser`; `course` → FK; `session` → FK; `section` → FK (nullable); `semester` → FK (nullable) | |

**Academic Structure**
| Model | Key fields | Notes |
|---|---|---|
| `Course` | `name` | e.g. "Computer Science" |
| `Semester` | `number`, `label` | e.g. 1, "Fall 2024" |
| `Section` | `name`, `course` FK | `UniqueConstraint(course, name)` — e.g. only one "A" per course |
| `Subject` | `name`, `staff` FK (primary teacher), `courses` M2M, `sections` M2M, `semester` FK, `credits` (weekly class cap) | |
| `Session` | `start_year`, `end_year` (DateFields) | e.g. academic year "2023-2024" |

**Attendance & Leave**
| Model | Key fields | Notes |
|---|---|---|
| `Attendance` | `session` FK, `subject` FK, `date` | one row per class event |
| `AttendanceReport` | `student` FK, `attendance` FK, `status` (bool) | one row per student per event — the normalized "detail" table |
| `LeaveReportStudent` | `student` FK, `date`, `message`, `status` (0/1/2), `attachment` (optional file) | |
| `LeaveReportStaff` | `staff` FK, `date`, `message`, `status` | |

**Feedback & Notifications**
| Model | Key fields |
|---|---|
| `FeedbackStudent` / `FeedbackStaff` | actor FK, `feedback`, `reply` |
| `NotificationStudent` / `NotificationStaff` | actor FK, `message` |

**Results**
| Model | Key fields |
|---|---|
| `StudentResult` | `student` FK, `subject` FK, `test1`, `test2`, `quiz`, `experiential`, `see` (all Float) — total computed client-side/template-side, not stored |

**Timetable & Scheduling** (the most constraint-heavy part of the schema)
| Model | Key fields | Constraints |
|---|---|---|
| `Room` | `name` (unique), `capacity` | |
| `TimetableEntry` | `session`, `course`, `section` (nullable), `subject`, `staff`, `room` (PROTECT), `day`, `period_number` (1-6), `is_lab`, `duration_periods` | `UniqueConstraint(session, day, period_number, staff)`, `...room)`, `...section)` — DB-level double-booking prevention; extensive `clean()` (see [Section 10](#10-important-algorithms--logic)) |
| `StaffUnavailability` | `staff`, `session`, `day`, `period_number`, `duration_periods`, `reason`, `reason_code`, `recurring_weekly`, `repeat_until`, `exception_date` | |
| `ExtraClassAvailability` | `session`, `course`, `day`, `period_number`, `duration_periods`, `room`, `created_from` FK→`TimetableEntry` (nullable), `claimed_by` FK→`Staff` (nullable), `subject` (nullable) | `UniqueConstraint(session, day, period_number, room)`, `...course)` |
| `ExtraClassRequest` | `staff`, `subject`, `session`, `course`, `preferred_day`, `preferred_period`, `duration_periods`, `is_lab`, `reason`, `status` (requested/approved/scheduled/rejected/cancelled) | |
| `ExtraClassSchedule` | `staff`, `session`, `course`, `subject`, `room` (nullable), `start_datetime`, `duration_minutes`, `notes`, `status`, `requires_hod_approval` | |
| `TimetableAuditLog` | `actor` FK→`CustomUser` (nullable), `action` (create/update/delete/unavailable/extra_request/schedule_extra), `entry` FK→`TimetableEntry` (nullable), `details`, `created_at` | append-only audit trail |

**Proctor & Fees**
| Model | Key fields | Constraints |
|---|---|---|
| `ProctorAssignment` | `proctor` FK→`Staff`, `student` OneToOne, `active` | `UniqueConstraint(student)` — one proctor per student; `clean()` enforces same course + max 25 students/proctor |
| `FeePayment` | `student`, `session`, `amount` (Decimal), `receipt` (file), `status` (pending/approved/rejected), `notes`, `reviewed_by` FK→`Staff` (nullable), `reviewed_at` | multiple submissions per student/session allowed (per migration `0012_allow_multiple_fee_submissions`) |

**MCQ Testing**
| Model | Key fields | Constraints |
|---|---|---|
| `MCQTest` | `title`, `subject`, `staff`, `is_active`, `scheduled_at` (nullable) | |
| `MCQQuestion` | `test` FK, `text` | |
| `MCQOption` | `question` FK, `text`, `is_correct` | |
| `MCQSubmission` | `test`, `student`, `score`, `submitted_at` | `UniqueConstraint(test, student)` — one submission per student per test |
| `MCQAnswer` | `submission` FK, `question` FK, `selected_option` FK | `UniqueConstraint(submission, question)` |

**Library**
| Model | Key fields |
|---|---|
| `Book` | `name`, `author`, `isbn`, `category` |
| `Library` | `student` FK, `book` FK — membership/catalog-access join table |
| `IssuedBook` | `student_id`, `isbn`, `issued_date` (auto), `expiry_date` (defaults to issue+14 days) |

### Relationships (ER-style summary)

```
CustomUser 1───1 Admin
CustomUser 1───1 Staff ──M2M── Section
                    │  ──M2M── Semester
                    │  ──FK──> Course
CustomUser 1───1 Student ──FK──> Course
                        ──FK──> Session
                        ──FK──> Section (nullable)
                        ──FK──> Semester (nullable)

Course 1───M Section
Course M───M Subject (via `courses`)
Section M───M Subject (via `sections`)
Subject M───1 Staff (primary teacher, FK)
Subject 1───M StudentResult
Subject 1───M Note

Session 1───M TimetableEntry
Course/Section/Subject/Staff/Room ──> each FK'd from TimetableEntry
  (composite uniqueness on session+day+period per staff / per room / per section)

Attendance 1───M AttendanceReport M───1 Student

Staff 1───1 ProctorAssignment ──1 Student   (capped at 25 students per proctor)

MCQTest 1───M MCQQuestion 1───M MCQOption
MCQTest 1───M MCQSubmission (student, unique per test) 1───M MCQAnswer ──> MCQOption
```

### Mermaid ER diagram

```mermaid
erDiagram
    CustomUser ||--|| Admin : "has profile"
    CustomUser ||--|| Staff : "has profile"
    CustomUser ||--|| Student : "has profile"

    Course ||--o{ Section : "has"
    Course }o--o{ Subject : "offers"
    Section }o--o{ Subject : "taught in"
    Staff ||--o{ Subject : "primary teacher"

    Student }o--|| Course : "enrolled in"
    Student }o--|| Session : "belongs to"
    Student }o--o{ Section : "assigned to"
    Student }o--o{ Semester : "assigned to"

    Session ||--o{ TimetableEntry : "scheduled for"
    Course ||--o{ TimetableEntry : ""
    Section ||--o{ TimetableEntry : ""
    Subject ||--o{ TimetableEntry : ""
    Staff ||--o{ TimetableEntry : "teaches"
    Room ||--o{ TimetableEntry : "hosts"

    Attendance ||--o{ AttendanceReport : "per-student status"
    Student ||--o{ AttendanceReport : ""
    Session ||--o{ Attendance : ""
    Subject ||--o{ Attendance : ""

    Student ||--o{ StudentResult : "has results"
    Subject ||--o{ StudentResult : ""

    Staff ||--|| ProctorAssignment : "mentors"
    Student ||--|| ProctorAssignment : "assigned proctor"

    MCQTest ||--o{ MCQQuestion : "contains"
    MCQQuestion ||--o{ MCQOption : "has"
    MCQTest ||--o{ MCQSubmission : "submitted"
    Student ||--o{ MCQSubmission : ""
    MCQSubmission ||--o{ MCQAnswer : "contains"
    MCQAnswer }o--|| MCQOption : "selected"

    Student ||--o{ LeaveReportStudent : "requests"
    Staff ||--o{ LeaveReportStaff : "requests"
    Student ||--o{ FeePayment : "pays"
    Staff ||--o{ Book : "adds"
    Student }o--o{ Book : "library"
```

### Example records (illustrative)

```
CustomUser: {email: "bhuvana@gmail.com", user_type: "2", first_name: "Bhuvana"}
  └─ Staff: {course: "Computer Science", sections: ["A"], semesters: [3]}

CustomUser: {email: "pragyanshu@gmail.com", user_type: "3"}
  └─ Student: {course: "Computer Science", session: "2023-2024", section: "A", semester: 3}

TimetableEntry: {session: "2023-2024", course: "CS", section: "A", subject: "Data Structures",
                  staff: "Bhuvana", room: "R101", day: "Mon", period_number: 2, is_lab: false, duration_periods: 1}

StudentResult: {student: "pragyanshu", subject: "Data Structures",
                 test1: 18, test2: 17, quiz: 9, experiential: 10, see: 45}   # total = 99, computed in template
```

### Keys & constraints summary
- Every profile model (`Admin`/`Staff`/`Student`) is `OneToOneField(CustomUser)` — enforces exactly one profile per role account.
- `TimetableEntry` has **three separate composite unique constraints** (staff, room, section — each scoped to session+day+period) — this is what makes "no double-booking" a database-enforced guarantee, not just an application-level check.
- `ProctorAssignment.student` is unique — a student can have only one active proctor at the DB level.
- `MCQSubmission` and `MCQAnswer` both have composite uniques preventing duplicate test attempts and duplicate answers to the same question.
- `Room` FK on `TimetableEntry`/`ExtraClassAvailability`/`ExtraClassSchedule` uses `on_delete=PROTECT` — a room cannot be deleted while timetable entries reference it (data-integrity guard).
- Most other FKs cascade (`on_delete=CASCADE`) — deleting a `Staff` or `Student` cleans up their dependent rows automatically.

---

## 8. API / Endpoint Documentation

All endpoints are internal (consumed by this app's own templates/JS), not a public API. Grouped by role. `[AJAX]` = returns JSON, intended for fetch/jQuery calls, not full page navigation.

### Authentication
| Endpoint | Method | Inputs | Outputs | Validation / Errors |
|---|---|---|---|---|
| `/` (`login_page`) | GET | — | Login form, or redirect to role home if already authenticated | — |
| `/doLogin/` (`user_login`) | POST | `email`, `password` | Session cookie + redirect to role-specific home | Invalid credentials → error message + redirect back to login |
| `/logout_user/` | GET | — | Clears session, redirect to `/` | — |
| `/get_attendance` | POST `[AJAX]` | `subject`, `session` | JSON list of attendance records (id, date, session) | CSRF-exempt |
| `/firebase-messaging-sw.js` | GET | — | JS service worker file (FCM config) | — |

### HOD/Admin — CRUD & management
| Endpoint | Method | Purpose |
|---|---|---|
| `/admin/home/` | GET | Dashboard with analytics |
| `/staff/add`, `/student/add/`, `/course/add`, `/subject/add/`, `/add_session/` | GET/POST | Create forms — POST validates via the matching `ModelForm`, creates `CustomUser`+profile (staff/student) or the plain model (course/subject/session) |
| `/staff/manage/`, `/student/manage/`, `/course/manage/`, `/subject/manage/`, `/session/manage/` | GET | List views |
| `/staff/edit/<id>`, `/student/edit/<id>`, `/course/edit/<id>`, `/subject/edit/<id>`, `/session/edit/<id>` | GET/POST | Update views |
| `/staff/delete/<id>`, `/student/delete/<id>`, `/course/delete/<id>`, `/subject/delete/<id>`, `/session/delete/<id>` | GET | Delete (cascades per FK config) |
| `/check_email_availability` | POST `[AJAX]` | Returns `{is_available: bool}` — live validation on add-staff/add-student forms; CSRF-exempt |

### HOD/Admin — Timetable & scheduling
| Endpoint | Method | Purpose |
|---|---|---|
| `/admin/timetable/manage/` | GET/POST | Multi-purpose: room creation, manual entry creation, erase-all-entries, or trigger auto-generate. Response includes an audit table (coverage/conflicts) |
| `/admin/extra/requests/` | GET | List `ExtraClassRequest`, filterable by status |
| `/admin/extra/requests/<id>/status/` | POST `[AJAX]` | Approve/reject/cancel a request; notifies staff; logs to audit trail; CSRF-exempt |
| `/admin/extra/schedule/` | GET/POST | HOD directly schedules an extra class (chooses staff) |
| `/admin/extra/classes/` | GET | Dashboard of all `ExtraClassSchedule` |
| `/admin/extra/classes/<id>/status/` | POST `[AJAX]` | Update a scheduled extra class's status; CSRF-exempt |
| `/admin/unavailability/` | GET | Read-only list of staff unavailability |
| `/admin/proctors/manage/` | GET/POST | Assign proctors (validates via `ProctorAssignment.clean()`) |
| `/admin/reset/maintenance/` | GET/POST | Maintenance/reset action |

### HOD/Admin — Analytics, feedback, leave, notifications
| Endpoint | Method | Purpose |
|---|---|---|
| `/attendance/view/`, `/attendance/fetch/` | GET / POST `[AJAX]` | Attendance analytics view + fetch |
| `/student/view/feedback/`, `/staff/view/feedback/` | GET | Feedback inbox + reply UI |
| `/student/view/leave/`, `/staff/view/leave/` | GET | Leave approval queue |
| `/admin_notify_staff`, `/admin_notify_student` | GET | Notification management UI |
| `/send_student_notification/`, `/send_staff_notification/` | POST | Broadcast a notification to all students/staff |

### Staff
| Endpoint | Method | Purpose |
|---|---|---|
| `/staff/home/`, `/staff/view/profile/` | GET | Dashboard/profile |
| `/staff/apply/leave/` | GET/POST | Submit `LeaveReportStaff` |
| `/staff/feedback/` | GET/POST | Submit `FeedbackStaff` |
| `/staff/fcmtoken/` | POST `[AJAX]` | Register FCM push token against `CustomUser` |
| `/staff/view/notification/` | GET | Notification inbox |
| `/staff/attendance/take/` | GET/POST | Attendance-taking UI |
| `/staff/get_sections/`, `/staff/get_students/` | POST `[AJAX]` | Cascading dropdown data for attendance |
| `/staff/attendance/save/` | POST `[AJAX]` | Bulk-create `Attendance` + `AttendanceReport` rows; CSRF-exempt |
| `/staff/attendance/update/` (×2 routes, `staff_update_attendance` and `update_attendance`) | GET/POST | Correct previously entered attendance |
| `/staff/attendance/fetch/` | POST `[AJAX]` | Fetch a student's attendance records |
| `/staff/result/add/` | GET/POST | Enter `StudentResult` components |
| `/staff/result/edit/` | GET/POST | `EditResultView` CBV — edit existing result |
| `/staff/result/fetch/` | POST `[AJAX]` | Fetch a student's result for a subject |
| `/staff/timetable/` | GET | Staff's personal timetable |
| `/staff/unavailability/` | GET/POST | Mark unavailability (one-off/recurring/exception) |
| `/staff/extra/schedule/` | GET/POST | Self-schedule an extra class (own subject only) |
| `/staff/extra/request/` | GET/POST | Request an extra class (needs HOD approval) |
| `/staff/extra/slots/` | GET | List unclaimed `ExtraClassAvailability` for staff's course |
| `/staff/extra/slots/<id>/claim/` | POST | Claim a slot atomically; creates `TimetableEntry` |
| `/staff/extra/classes/` | GET | View extra classes in staff's course |
| `/staff/notes/` | GET/POST | Upload/list `Note` |
| `/staff/tests/` | GET/POST | Create/list `MCQTest` |
| `/staff/tests/<id>/toggle/` | POST | Toggle `MCQTest.is_active` |
| `/staff/tests/<id>/questions/` | GET/POST | Add a question (with 4 options) to a test |
| `/staff/addbook/`, `/staff/issue_book/`, `/staff/view_issued_book/` | GET/POST, GET/POST, GET | Library management |
| `/staff/proctor/dashboard/` | GET | Assigned students + fee review queue |
| `/staff/fees/review/<id>/` | GET/POST | Approve/reject a `FeePayment` |

### Student
| Endpoint | Method | Purpose |
|---|---|---|
| `/student/home/`, `/student/view/profile/` | GET | Dashboard/profile |
| `/student/view/attendance/` | GET | Attendance summary |
| `/student/apply/leave/` | GET/POST | `LeaveReportStudent` with optional attachment |
| `/student/feedback/` | GET/POST | Submit `FeedbackStudent` |
| `/student/fcmtoken/` | POST `[AJAX]` | Register FCM token |
| `/student/view/notification/` | GET | Notification inbox |
| `/student/view/result/` | GET | Result breakdown + total |
| `/student/notes/` | GET | Browse/download notes |
| `/student/tests/` | GET | List available `MCQTest` |
| `/student/tests/<id>/take/` | GET/POST | Take test; POST grades & records `MCQSubmission`+`MCQAnswer` |
| `/student/timetable/` | GET | Personal timetable |
| `/student/extra/classes/` | GET | Extra classes in their course |
| `/student/fees/` | GET/POST | View fee history / submit new payment |
| `/student/viewbooks/` | GET | Library catalog |

### Validation & error handling patterns (cross-cutting)
- Most forms use Django `ModelForm` validation (`is_valid()` → field + `clean()` errors)
- Complex domain rules (timetable conflicts, proctor load caps, extra-class overlaps) are enforced in **model-level `clean()`/`full_clean()`**, not just form validation — so the same rule applies whether the entry comes from manual admin entry, the auto-generation heuristic, or the extra-slot-claim flow
- AJAX endpoints (`get_sections`, `get_students`, `check_email_availability`, attendance/result fetch, extra-request/class status updates) are marked `@csrf_exempt` since they're POSTed via JS without necessarily including the Django CSRF token in all cases — **this is a security trade-off worth flagging** (see [Section 9](#9-authentication--security))
- `staff_mark_unavailability` and `staff_schedule_extra_class` were specifically hardened (per `docs/unavailability_extra_classes.md`) to log exceptions server-side via `logger.exception()` while showing generic, non-leaking error messages to the user, and to **not redirect away on failure** so the user's form input and inline errors remain visible

---

## 9. Authentication & Security

### Login flow
1. User submits email + password to `/doLogin/`
2. `views.doLogin` calls Django's `authenticate(username=email, password=password)`, which is dispatched to the configured backend: `AUTHENTICATION_BACKENDS = ['main_app.EmailBackend.EmailBackend']`
3. `EmailBackend.authenticate()`:
   ```python
   def authenticate(self, request, username=None, password=None, **kwargs):
       try:
           user = CustomUser.objects.get(email=username)
           if user.check_password(password):
               return user
       except CustomUser.DoesNotExist:
           return None
   ```
   This is why the app can use **email as the login identifier** even though Django's session/auth machinery is username-based under the hood — `USERNAME_FIELD = 'email'` on `CustomUser` plus this backend together redefine "username" to mean "email" throughout.
4. On success, Django's `login()` establishes a session; `doLogin` then reads `user.user_type` and redirects to `admin_home` / `staff_home` / `student_home`.
5. On failure, an error message is set and the user is redirected back to the login page.

### Session handling
Standard Django session middleware (`django.contrib.sessions.middleware.SessionMiddleware`) — session ID stored in a cookie, session data server-side (default: DB-backed session store since no cache backend is configured). No custom session logic.

### Token handling
- **CSRF tokens**: Django's built-in CSRF protection (`CsrfViewMiddleware`) applies to all standard form POSTs. Several AJAX POST endpoints are explicitly decorated `@csrf_exempt` (see the list in [Section 8](#8-api--endpoint-documentation)) — this bypasses CSRF protection for those specific endpoints, which is a deliberate but risky simplification (see [Section 13](#13-common-bugs--debugging-guide)).
- **FCM tokens**: `CustomUser.fcm_token` stores a Firebase Cloud Messaging device/browser token, updated via `/staff/fcmtoken/` and `/student/fcmtoken/`. This is for push notification targeting, not authentication.
- No JWT/OAuth is used anywhere — this is a traditional server-rendered, cookie-session app.

### Authorization rules
Enforced entirely by `LoginCheckMiddleWare` based on **which views module** the target view lives in (see [Section 6](#6-backend-analysis) for the exact logic). Effectively:
- HOD can access anything except `student_views`
- Staff can access `staff_views` + shared `views` only (blocked from `hod_views` and `student_views`)
- Student can access `student_views` + shared `views` only (blocked from `hod_views` and `staff_views`)
- Unauthenticated users can only reach the login page and Django's built-in auth views (password reset flow)

**Important caveat:** this is a *module-level*, not *object-level*, permission system. It correctly prevents a student from ever reaching an HOD view function, but it does **not** verify, e.g., that a staff member editing a `StudentResult` actually teaches that student's subject, or that a student viewing `/student/view/result/` can't manipulate a query param to see another student's data — those checks (where present) are done ad hoc inside each view by filtering querysets against `request.user`, not by a generic framework. This is worth double-checking view-by-view if hardening the app.

### Security measures present
- Django's default protections: CSRF middleware, clickjacking (`XFrameOptionsMiddleware`), password hashing (PBKDF2 by default via `check_password`)
- Password validators are **conditionally disabled in dev** (`if not DEBUG: AUTH_PASSWORD_VALIDATORS = [...]` — meaning in the current `DEBUG=True` state, **no password strength validation runs at all**)
- File uploads (profile pics, notes, leave attachments, fee receipts, MCQ-irrelevant) are stored under `MEDIA_ROOT` via Django's default `FileSystemStorage` — no antivirus/type scanning is implemented

### Known security gaps (see also [Section 13](#13-common-bugs--debugging-guide))
- `SECRET_KEY` is **hardcoded in `settings.py`** (not read from environment) — must rotate and externalize before any real deployment
- `DEBUG = True` is hardcoded — Django's debug error pages would leak stack traces/source in production if this ships as-is
- `ALLOWED_HOSTS = ['*']` — accepts any Host header, appropriate only for local dev
- `EMAIL_HOST_USER = os.environ.get('majidgt786@gmail.com')` and `EMAIL_HOST_PASSWORD = os.environ.get('sshswdwuwaokhghd')` — these pass the **literal email/password as the environment variable *name*** instead of a variable name like `'EMAIL_HOST_USER'`, so both calls always return `None`. Email sending (e.g. for password reset) is currently non-functional as configured.
- Multiple endpoints are `@csrf_exempt` to simplify AJAX calls — an intentional but security-relevant trade-off; the safer fix is to send the CSRF token in the AJAX request headers instead of exempting the view.
- Firebase config in `showFirebaseJS` is hardcoded in source (client-side Firebase config is not inherently secret, but should still be reviewed before shipping).

---

## 10. Important Algorithms & Logic

### 10.1 Timetable auto-generation — greedy randomized heuristic (`scheduling.py`)

**Problem:** Given a set of subjects (each needing N classes/week, per `Subject.credits`), assign each to a (day, period, room) slot such that no staff member, room, or section is double-booked, and labs get contiguous 2-period blocks.

**Why greedy + randomization (not a full CSP/backtracking solver or ILP)?** A greedy first-fit is O(subjects × days × periods) and simple to reason about/debug — appropriate for the problem size (≤6 periods/day × 5 days × a handful of subjects/sections). Full backtracking or integer-programming would guarantee a *globally optimal* (or provably-infeasible) schedule but adds real complexity for marginal benefit at this scale. Randomizing the order subjects/days/periods are attempted in each run avoids the classic greedy failure mode where the *same* early subjects always claim the *same* early slots, starving later subjects of options — different runs of "Auto-Generate" can produce different (still valid) schedules and are more likely to eventually find a fit for all subjects.

```
generate_for_session(session):
    shuffle(subjects with credits > 0)
    for subject in subjects:
        is_lab = "lab" or "practical" in subject.name.lower()
        duration = 2 periods if is_lab else 1
        for (course, section) in subject's course/section offerings:
            classes_needed = subject.credits
            shuffle(days)
            for day in days:
                if classes_needed == 0: break
                shuffle(periods)  # periods 1-5 if lab (needs pair), 1-6 otherwise
                for period in periods:
                    if staff already booked at (session, day, period): skip
                    if section already booked at (session, day, period): skip
                    if staff is unavailable (StaffUnavailability, with duration overlap): skip
                    room = _find_free_room_for(day, period, duration)
                    if room is None: skip
                    create TimetableEntry(...).full_clean()  # re-validates ALL model constraints
                    save()
                    classes_needed -= 1
                    if classes_needed == 0: break
    return {"created": N, "skipped": N, "errors": [...]}
```

**Key design choice:** the generator calls `entry.full_clean()` before saving — meaning **all the same validation the model enforces for manual entry** (staff/room/section conflicts, lab duration=2, no-consecutive-same-subject-per-day, weekly credit caps) is reused, so there's exactly one source of truth for "what makes a valid timetable entry," not duplicated logic between manual and automatic paths.

**`_find_free_room_for(day, start_period, duration)`** — shuffles room order (again, to avoid always packing everyone into "Room 1") and returns the first room with no conflicting `TimetableEntry` across the full period span needed.

**`TimetableEntry.clean()`** (called both by generation and by manual/admin forms) additionally validates:
- subject must actually belong to the selected course
- if a section is given, it must belong to both the course and the subject
- staff must actually teach that subject
- `period_number` must be in range 1–6
- labs must span exactly 2 periods
- no overlap with any `StaffUnavailability` window (including recurring/weekly patterns and one-time exceptions)
- the subject's weekly credit cap isn't exceeded for that section
- no more than one occurrence of the same subject for the same section on the same day
- no two *consecutive* periods with the same subject for the same section/day (pedagogical rule — avoid back-to-back repeats)
- when a conflict is detected, `_suggest_alternatives_message(limit=5)` scans for open day/period combinations and surfaces up to 5 suggestions in the error message — a UX nicety so manual timetable entry isn't just "rejected," it's "rejected, try these instead"

### 10.2 Attendance normalization

`Attendance` (one row per class event: session+subject+date) is deliberately separated from `AttendanceReport` (one row per student per event, boolean present/absent). This is standard database normalization applied to a many-students-per-event scenario: instead of one wide table with a column per student (which would need schema changes every time enrollment changes), you get a clean `Attendance 1───M AttendanceReport` relationship that scales to any class size and lets you query "this student's attendance history" or "this event's roster" equally efficiently.

### 10.3 Results as separate components, not a stored total

`StudentResult` stores `test1, test2, quiz, experiential, see` as independent fields rather than one aggregate `marks` field. The total is computed on the fly (template/frontend), not persisted. **Why:** keeps the weighting/formula flexible — if grading policy changes (e.g., SEE becomes worth more), no data migration or backfill is needed, since the total was never stored in the first place; it's always derived from current component values.

### 10.4 Extra-class workflow — a small state machine

Two related but distinct flows exist:
1. **Staff-initiated request** → `ExtraClassRequest.status` cycles `requested → approved/rejected → scheduled/cancelled`, with HOD approval as a gate.
2. **Unavailability-triggered availability** → when staff mark themselves `StaffUnavailability`, the system can surface that freed slot as an `ExtraClassAvailability` (optionally linked back via `created_from` to the original `TimetableEntry`), which *other* staff can then atomically claim (`staff_claim_extra_slot`, wrapped in `@transaction.atomic`) — converting the availability into a fresh `TimetableEntry` for their own subject, provided they teach it and it's offered in that course.

This two-path design reflects two real-world triggers for an "extra class": a teacher proactively wanting more time with a class (request path), versus a slot opening up because someone else is unexpectedly out (claim path).

### 10.5 Proctor load balancing

`ProctorAssignment.clean()` enforces (a) proctor and student share the same course, and (b) a hard cap of 25 students per proctor — a simple business rule preventing any one staff member from being overloaded with mentee responsibilities, checked at the model layer so it can't be bypassed by any entry point (admin form, script, shell).

### 10.6 MCQ auto-grading

On `student_take_test` POST: for each question, the student's `selected_option` is recorded as an `MCQAnswer`; the score is computed by counting how many selected options have `is_correct=True`, then persisted once as `MCQSubmission.score`. The `UniqueConstraint(test, student)` on `MCQSubmission` is the mechanism preventing re-takes — it's a database guarantee, not just a UI restriction (an attempt to submit twice would raise an `IntegrityError` if the view didn't guard against it first).

---

## 11. Complete User Journey

### Opening the application
- Any request to any path first passes through `LoginCheckMiddleWare`. If unauthenticated and not requesting the login page or Django's password-reset views, the user is redirected to `/`.
- `/` renders `login_page` (or, if a valid session already exists, immediately redirects to the user's role home).

### Logging in
- User submits email + password → `doLogin` → `EmailBackend.authenticate()` looks up `CustomUser` by email, checks the hashed password.
- On success: Django creates a session, `user.user_type` is read, and the browser is redirected to `admin_home`, `staff_home`, or `student_home` accordingly.
- On failure: an error is flashed and the user stays on the login page.

### Using major features (per role)

**As HOD:**
1. Lands on `admin_home` — sees dashboard totals and 4-5 charts (attendance trends, feedback trends, leave composition, notification trend).
2. Adds staff/students/courses/subjects/sessions via the "Add" pages — each creation writes a `CustomUser` + auto-created profile (via signal) + role-specific fields.
3. Builds the timetable: either manually (Room + Entry forms) or clicks "Auto-Generate," which calls `scheduling.generate_for_session()` and reports created/skipped counts plus any errors.
4. Reviews the audit/coverage table on the same page to spot under/over-scheduled subjects or unresolved conflicts.
5. Reviews and approves/rejects staff extra-class requests, replies to feedback, approves/rejects leave requests, assigns proctors, and broadcasts notifications.

**As Staff:**
1. Lands on `staff_home`.
2. Takes attendance: picks course → AJAX loads sections → picks section → AJAX loads students → marks present/absent → `save_attendance` bulk-writes `Attendance` + `AttendanceReport` rows.
3. Enters results per student/subject (5 components) via `staff_add_result`, or corrects via `EditResultView`.
4. Marks themselves unavailable for a slot (one-off or recurring) — this can free up an `ExtraClassAvailability` for another teacher to claim.
5. Requests or directly schedules an extra class for their own subject; claims open extra slots from other teachers' unavailability.
6. Uploads notes, authors MCQ tests (question by question, with 4 options and a marked correct answer), toggles test activity.
7. If assigned as a proctor: reviews their mentee list and pending fee submissions on `proctor_dashboard`, approving/rejecting via `staff_review_fee`.
8. Manages library: adds books, issues books to students (auto 14-day expiry).

**As Student:**
1. Lands on `student_home`.
2. Views attendance (per-subject present/absent breakdown), views results (component breakdown + computed total), views/downloads notes, views their timetable and any extra classes in their course.
3. Applies for leave (with optional attachment), submits feedback.
4. Takes available MCQ tests (respecting `scheduled_at` and `is_active`) — one attempt enforced at the DB level; sees auto-computed score.
5. Submits fee payments (receipt upload) and tracks approval status.
6. Browses the library catalog.

### Logging out
- `/logout_user/` calls Django's `logout()` (clears the session) and redirects to `/`, where the middleware will again gate all further access until the user logs back in.

---

## 12. Interview Preparation Notes

### Feature: Role-Based Access Control via `user_type` + module-based middleware
- **Why it exists:** three genuinely different user experiences (Admin/Staff/Student) need to share one login system without duplicating auth infrastructure three times.
- **Design decision:** rather than decorating every view with `@staff_required` etc., the app encodes permission in *file location* — a view's allowed roles are implied by which `*_views.py` module it lives in, checked once in middleware via `view_func.__module__`.
- **Alternatives considered (implicitly):** Django's built-in `Group`/`Permission` system, or per-view decorators (`@login_required` + custom role checks), or Django REST Framework permission classes. The chosen approach is simpler to write but couples "where a function lives" to "who can call it," which is an unusual (if pragmatic) trade — a misplaced view (e.g., accidentally defined in the wrong module) would silently get the wrong permission behavior.
- **Possible interviewer questions:**
  - "What happens if you `from hod_views import x` and re-export it from `staff_views`?" → `view_func.__module__` would still report `hod_views`, since `__module__` tracks where the function was *defined*, not where it's imported — so the wrapper import wouldn't bypass the check. Good to verify this claim if asked in depth.
  - "How would you extend this to sub-roles (e.g., 'senior staff')?" → would likely need to move beyond module-based checks to per-view or per-object permission checks.

### Feature: Timetable auto-generation (greedy randomized heuristic)
- **Why it exists:** manually building a conflict-free weekly timetable by hand is tedious and error-prone at scale (many subjects × sections × staff × rooms × 30 weekly slots).
- **Design decision:** greedy with randomized ordering + reuse of the model's own `clean()`/constraint logic, rather than a formal constraint solver.
- **Alternatives considered:** backtracking CSP solver, integer linear programming (guarantees optimality/feasibility proof but is significantly more complex to implement and debug); a deterministic greedy (simpler, but consistently fails the same way on the same input, whereas randomization lets retries succeed).
- **Possible interviewer questions:**
  - "What happens if there's no valid slot for a subject?" → it's skipped and reported in the `skipped`/`errors` return value; the algorithm doesn't backtrack to undo earlier assignments to make room.
  - "How do you guarantee no room/staff double-booking?" → DB-level `UniqueConstraint`s on `TimetableEntry`, so even if application logic had a bug, the database itself would reject a conflicting insert.
  - "Why not an ILP/SAT solver?" → complexity/time trade-off is appropriate for a small college's weekly schedule size; would reconsider at much larger scale (multiple campuses, hundreds of sections).

### Feature: Attendance normalization (Attendance / AttendanceReport split)
- **Why it exists:** need to record per-student status for large, variable-size classes without a wide/sparse schema.
- **Design decision:** classic 1-to-many normalization — event table + detail table.
- **Alternatives considered:** a single denormalized table with a JSON blob of student statuses (simpler queries in some ORMs, but loses relational integrity/FK guarantees and complicates per-student history queries).
- **Possible interviewer questions:** "How would you compute a student's overall attendance percentage?" → join `AttendanceReport` on `student`, count `status=True` / total rows, optionally filtered by subject/session.

### Feature: Email-based auth via custom backend
- **Why it exists:** UX preference for logging in with email rather than a separate username.
- **Design decision:** custom `EmailBackend` + `USERNAME_FIELD='email'` on `CustomUser`, rather than keeping username and just displaying email in the UI.
- **Possible interviewer questions:** "What if two users have the same email?" → prevented by `unique=True` on `CustomUser.email`; "What does `ModelBackend` normally do differently?" → default backend authenticates by `username`; this subclass swaps the lookup field to `email` and otherwise reuses password-check logic.

### Feature: Results as separate components rather than stored total
- **Why it exists:** grading policy (weights, formula) can change over time; storing only raw components avoids needing to migrate/backfill a derived total.
- **Alternatives considered:** storing a computed `total` field updated via `save()` override or signal — would be faster to read but risks drift if components are edited without the signal firing correctly (e.g. bulk updates bypass `save()`).

### Feature: Extra-class two-path workflow (request vs. claim)
- **Why it exists:** two different real triggers — a teacher wanting more time (proactive) vs. a slot becoming free because someone is out (reactive).
- **Possible interviewer questions:** "How do you prevent two teachers claiming the same freed slot simultaneously?" → `staff_claim_extra_slot` is wrapped in `@transaction.atomic`, and the `ExtraClassAvailability`/`TimetableEntry` unique constraints would reject a duplicate claim at the DB layer even under a race.

---

## 13. Common Bugs & Debugging Guide

### Known issues (confirmed by reading the code directly)

1. **Email sending is broken.** `EMAIL_HOST_USER = os.environ.get('majidgt786@gmail.com')` and `EMAIL_HOST_PASSWORD = os.environ.get('sshswdwuwaokhghd')` pass literal strings as the *environment variable name* instead of a name like `'EMAIL_HOST_USER'`. Since those exact env vars almost certainly don't exist, both always evaluate to `None`, so any code path relying on Django's SMTP email backend (e.g., password-reset emails) will fail silently or error at send time.
   - **Fix:** `EMAIL_HOST_USER = os.environ.get('EMAIL_HOST_USER')`, `EMAIL_HOST_PASSWORD = os.environ.get('EMAIL_HOST_PASSWORD')`, and set those env vars in the deployment environment (never commit real credentials to `settings.py`).

2. **MongoDB path is not actually usable.** `settings.py` will switch `DATABASES['default']['ENGINE']` to `'djongo'` if `MONGODB_URI` is set, but `djongo` is **not listed in `requirements.txt`**, so `pip install -r requirements.txt` won't install it — attempting to run with `MONGODB_URI` set would raise an import/engine error.
   - **Fix:** add `djongo` (and its `pymongo` dependency) to `requirements.txt` if this path is meant to be supported, or remove the dead code if it isn't.

3. **Hardcoded secrets** (`SECRET_KEY`, and the broken email vars above) are committed directly in `settings.py`, and `DEBUG = True` / `ALLOWED_HOSTS = ['*']` are hardcoded rather than environment-driven. Fine for a class project demo; must be fixed before any real deployment (see [Section 9](#9-authentication--security)).

4. **No CI/CD.** `.github/` exists but is empty — no automated test/lint/deploy pipeline. Any regression must be caught manually.

5. **Minimal test coverage.** `main_app/tests.py` exists as effectively a placeholder; there's no meaningful automated regression protection for the scheduling algorithm or the various `clean()` validation rules, which are exactly the kind of logic most likely to regress silently.

6. **CSRF-exempt AJAX endpoints** — a number of JSON endpoints (`get_attendance`, `check_email_availability`, `save_attendance`, `update_extra_request_status`, `update_extra_class_status`, etc.) are `@csrf_exempt`. This is a common shortcut when AJAX calls don't easily include the CSRF token, but it reopens CSRF risk for those specific endpoints — worth revisiting by sending `X-CSRFToken` headers instead.

### Troubleshooting steps for common problems
- **"TemplateDoesNotExist: base.html"** — this exact issue was hit and fixed historically (see `docs/unavailability_extra_classes.md`): templates must `{% extends 'main_app/base.html' %}` (fully-qualified path), not `{% extends 'base.html' %}`, because `TEMPLATE_DIRS`/app-dirs resolution needs the `main_app/` prefix.
- **"Timetable entry rejected but I don't know why"** — check `TimetableEntry.clean()`'s error message; it calls `_suggest_alternatives_message()` to propose valid alternative slots, which should appear in the form's non-field errors.
- **"Auto-generate skipped some subjects"** — check the `errors`/`skipped` counts returned by `generate_for_session()`; common causes are insufficient free rooms, staff unavailability overlapping all remaining slots, or credits exceeding what 5 days × 6 periods can fit given existing bookings.
- **"A student/staff can't log in"** — verify their `CustomUser.email` is correct and unique, and that `EmailBackend.authenticate()` isn't silently failing due to a `DoesNotExist` (typo'd email) — check via Django shell: `CustomUser.objects.filter(email__iexact=...)`.
- **"Profile fields (course/section) are empty after creating a staff/student"** — remember `Admin`/`Staff`/`Student` profile rows are auto-created by the `post_save` signal on `CustomUser` creation *before* the view sets role-specific fields; the view must fetch and update that auto-created row (not create a second one) — a common mistake when extending `add_staff`/`add_student`.

### Common mistakes developers make in this codebase
- Adding a new view to the wrong `*_views.py` file — since permission is inferred from module location, this is a silent security bug, not just a routing bug.
- Bypassing `TimetableEntry.full_clean()` (e.g., calling `.save()` directly without `.clean()`/`.full_clean()` first) when writing new timetable-creation code paths — this skips all the conflict/credit-cap validation.
- Forgetting that `StudentResult`'s total is *not* a stored field — querying/sorting by "total marks" requires computing it in the query or annotating it, not filtering on a nonexistent column.
- Assuming `MONGODB_URI` support works out of the box — see bug #2 above.

---

## 14. Future Improvements

### Scalability concerns
- SQLite is fine for a single-college demo but not for concurrent-write production load; the MongoDB/Djongo path is aspirational but currently broken (missing dependency) — a cleaner path would be to properly support PostgreSQL via `dj-database-url` + `DATABASE_URL`, which is already partially wired in.
- No caching layer (Redis/Memcached) — dashboard analytics (`admin_home`) recompute several aggregate queries on every request; these are good candidates for caching or periodic pre-computation if the school grows.
- No background task queue (Celery/RQ) — notification fan-out (`send_staff_notification`/`send_student_notification` creating one row per recipient) and any real email/FCM sending are currently synchronous within the request; at scale this should move to async tasks.

### Performance improvements
- Some list views likely N+1 query risk (e.g., iterating students/subjects to build dashboard charts) — auditing with `select_related`/`prefetch_related` would help.
- Static assets are reasonably handled via WhiteNoise; media files (user uploads) aren't offloaded to object storage (S3/GCS) — fine locally, but won't survive ephemeral filesystem deployments (e.g., typical Heroku dynos) in production.

### Security improvements
- Move `SECRET_KEY`, email credentials, and `DEBUG`/`ALLOWED_HOSTS` fully to environment variables (partially done for Mongo config already — extend the same pattern).
- Fix the broken `EMAIL_HOST_USER`/`EMAIL_HOST_PASSWORD` env var references.
- Replace `@csrf_exempt` AJAX endpoints with proper CSRF-token-forwarding JS.
- Add rate limiting to the login endpoint (currently no brute-force protection beyond Django defaults).
- Add file-type/size validation on uploads (profile pics, receipts, attachments) beyond what Pillow/Django provide by default.

### Feature ideas
- REST API layer (Django REST Framework) to support a future mobile app, since FCM push-token plumbing already exists but there's no API to pair with a native client.
- Real-time notifications (WebSockets/Django Channels) instead of poll-on-page-load.
- Finish the FCM integration (actually sending push notifications, not just storing tokens).
- Object-level permission checks layered on top of the existing module-level RBAC (e.g., confirm a staff member editing a result actually teaches that subject).
- Automated test suite covering `scheduling.py` and the various model `clean()` methods, given how much business logic lives there.

---

## 15. Project Explanation Scripts

### 30-second explanation
"It's a Django-based College Management System — a single web app with three logins (Admin, Staff, Student) that replaces paper processes: attendance, results, leave, and timetables. The standout feature is automatic timetable generation — a greedy scheduling algorithm that assigns every subject a conflict-free day/period/room slot, enforced both in code and with database-level uniqueness constraints so double-booking is literally impossible."

### 2-minute explanation
"This is a College ERP built with Django, following the classic Model-View-Template pattern with server-rendered HTML — no separate frontend framework. There's one custom user model with a role flag (Admin, Staff, or Student), and a custom middleware that gates every request based on which Python module the target view lives in, so permission enforcement doesn't need per-view decorators scattered everywhere.

The core academic entities are Course, Subject, Session, Section, and Semester, all tied together for the timetable engine — which is the most interesting part technically. Instead of a full constraint solver, I used a greedy heuristic with randomized ordering: it tries subjects, days, and periods in shuffled order, checking staff/room/section availability at each step, and falls back to database-enforced uniqueness constraints as a safety net so a bug in the algorithm can never actually produce a double-booked slot.

Beyond timetabling, there's attendance tracking (normalized into an event table plus a per-student report table so it scales to any class size), a five-component results system, leave requests with HOD approval, a feedback channel, MCQ test authoring with auto-grading, a small library module, fee payment tracking, and a proctor/mentor assignment system with a load cap. It's fully role-gated end to end, and every complex business rule — like 'no two double-bookings' or 'a proctor can't exceed 25 students' — is enforced at the model layer, not just in forms, so it holds regardless of which code path creates the record."

### 5-minute explanation
"This project is a Django-based College Management System — think of it as a lightweight ERP for a college's day-to-day academic operations, covering Admin, Staff, and Student workflows in one app.

**Architecture:** It's a monolith — one Django project (`college_management_system`) with one app (`main_app`) containing everything: models, views, forms, templates. There's no separate API layer or SPA; pages are rendered server-side with Django templates styled using the AdminLTE Bootstrap theme, with jQuery handling the dynamic bits like cascading dropdowns.

**Identity & access control:** There's a single `CustomUser` model (extending Django's `AbstractUser`) with a `user_type` field distinguishing HOD/Staff/Student, and each role has a linked one-to-one profile model (`Admin`, `Staff`, `Student`) that's auto-created via a `post_save` signal the moment a user account is made. Authentication is email-based via a custom auth backend, not Django's default username login. Authorization is the interesting architectural choice: instead of decorating every view with permission checks, there's one custom middleware that inspects which Python *module* the target view function was defined in — `hod_views.py`, `staff_views.py`, or `student_views.py` — and redirects if that doesn't match the logged-in user's role. So a view's permission is basically 'baked into its file location.'

**The academic model:** Courses have Sections and offer Subjects (a subject can be shared across multiple courses/sections via many-to-many relationships); Subjects have a primary teaching Staff member and a weekly credit cap. All of this feeds into the timetable engine.

**Timetable generation — the technical centerpiece:** Rather than a formal constraint solver, I implemented a greedy randomized heuristic. It shuffles the order subjects, days, and periods are attempted in, and for each subject tries to place its required weekly classes into open slots — checking staff availability, room availability, section availability, and any staff-marked unavailability windows (including recurring weekly patterns). What makes this safe rather than just 'probably correct' is that every entry, whether created by this algorithm or by a human filling out a manual form, goes through the same model-level `clean()` validation and the same three database-level `UniqueConstraint`s (on staff+slot, room+slot, and section+slot) — so even a bug in the algorithm's Python logic can't produce an actual double-booking, because the database itself would reject the insert.

**Everything else layers on top of that foundation:** attendance is normalized into an event table (`Attendance`) plus a per-student detail table (`AttendanceReport`) so it scales cleanly to any class size; results store five raw components (two tests, a quiz, experiential learning, and the semester-end exam) rather than a precomputed total, so grading-weight changes never require a data migration; there's a two-path 'extra class' workflow — staff can proactively request extra time with HOD approval, or claim a slot that opened up because another teacher marked themselves unavailable, with the claim path wrapped in a database transaction to make it race-safe; there's MCQ test authoring with auto-grading and a one-submission-per-student database constraint; a small library module; fee payment tracking with staff review; and a proctor/mentor assignment system that enforces a maximum caseload per staff member.

**Where it stands today:** it's functionally complete and demo-ready — SQLite by default, with an (currently non-functional, due to a missing dependency) path to MongoDB via Djongo, and a partially-wired path to any RDBMS via `dj-database-url`. Production hardening is the honest next step: the `SECRET_KEY` and `DEBUG` flag are currently hardcoded, the SMTP email credentials are misconfigured (a copy-paste bug passes the literal email address as the environment-variable *name*), and several AJAX endpoints are CSRF-exempt as a simplification. None of that affects the correctness of the core academic logic, but it's exactly what I'd tackle first before letting a real college run on this."

---

*Generated as a comprehensive knowledge transfer document — last updated 2026-07-10.*
