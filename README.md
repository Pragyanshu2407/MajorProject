# College ERP – Minor Project

An end‑to‑end campus management system built with Django. It provides dashboards for Admin, Staff, and Students, covering attendance, timetables, notifications, MCQ tests, results, fees, and more.

## Demo Accounts

Use these sample credentials after seeding your data or on the current demo:

- Admin: create via `python manage.py createsuperuser` (example used: email `admin@cms.local`, password `admin123`)
- Teacher: email `bhuvana@gmail.com`, password `bhuvana`
- Student: email `pragyanshu@gmail.com`, password `pragyanshum`

## Screenshots

Dashboard and UI are based on AdminLTE. Sample images:

![Dashboard](main_app/static/dist/img/virusx.png)

> Replace/append with your own screenshots as needed.

## Key Features

- Role‑based dashboards for Admin, Staff, and Students
- Notifications panel with 7‑day trends
- Attendance, feedback, leave analytics (Admin)
- Timetable management with rooms and capacities
- MCQ tests creation, scheduling, and submissions
- Notes upload and student access
- Leave requests with attachments (visible to Proctor and HOD)
- Results entry with components:
  - Test 1, Test 2, Quiz, Experiential Learning, SEE
  - Student view shows the breakdown and total

## Requirements

- Python 3.10+
- Django 3.1.1
- Recommended: virtualenv
- Optional: MySQL connector (`mysql-connector==2.2.9`) if using MySQL
- See `requirements.txt` for full list

## Quick Start (Local)

```bash
python3 -m venv .venv310
source .venv310/bin/activate
pip install -r requirements.txt
python manage.py migrate
python manage.py createsuperuser  # set your admin email/password
python manage.py runserver 0.0.0.0:8000
```

Open `http://localhost:8000/` and log in with the accounts above.

## Environment & Configuration

- Default DB: SQLite (suitable for local dev). For MySQL, configure `DATABASES` in `college_management_system/settings.py` and install `mysql-connector`.
- Static and media files:
  - Static assets under `main_app/static/`
  - Uploaded media under `media/`
- Recommended OS: macOS/Linux; Windows also works with equivalent commands.

## Project Structure (Highlights)

- `main_app/models.py` – core data models (Users, Attendance, Timetable, Results, etc.)
- `main_app/hod_views.py` – admin views and dashboards
- `main_app/staff_views.py` – staff views (attendance, tests, results, notes)
- `main_app/student_views.py` – student views (results, notes, tests)
- `main_app/templates/` – role‑specific pages (`hod_template/`, `staff_template/`, `student_template/`)

## Results Entry – Teachers

Teachers can add results per student and subject with fields:

- Test 1
- Test 2
- Quiz
- Experiential Learning
- SEE

Students can view the detailed breakdown and total on their “View Results” page.

## Timetable & Rooms

Under Manage Timetable, rooms can be added with capacity, and an “Existing Rooms” table lists current rooms for quick reference.

## Notes & MCQ Tests

Staff can upload notes per subject, create MCQ tests, add questions, and manage schedules. Students can access notes and take available tests.

## Student At-Risk Prediction

An early-warning module (`main_app/risk/`) that flags students who may need academic support, based on attendance and marks data that already exists in the system.

> **Disclaimer:** This is an early-warning tool based on available academic and attendance indicators. A high-risk prediction does not mean that a student will necessarily drop out. It is meant to prompt a check-in, not to make disciplinary decisions.

### What it predicts

A **risk score (0–100)** and a **risk level** (Low / Medium / High), plus the plain-English factors behind the score. There is no genuine historical dropout outcome anywhere in this database, so the system does **not** claim to predict real dropout probability — it predicts risk according to a transparent, documented heuristic built from academic and attendance indicators. If real outcome labels (e.g. confirmed dropouts) become available later, only the label-generation step (`main_app/risk/model.py:build_labels`) needs to change to turn this into a genuine outcome-trained model — nothing else in the pipeline does.

### Features used

All derived from existing data — nothing invented:

| Feature | Source |
|---|---|
| Attendance % | `AttendanceReport` |
| Attendance trend (last 14 days vs the 14 before) | `AttendanceReport` + `Attendance.date` |
| Consecutive absences | `AttendanceReport`, chronological |
| Current-semester academic average % | `StudentResult` (test1+test2+quiz+experiential+see), scoped to the student's own semester |
| Failed subjects this semester | `StudentResult` below the pass mark, current semester only |
| Total backlogs (all semesters) | `StudentResult` below the pass mark, across every semester on record |
| Subjects enrolled this semester | `Subject` scoped to the student's course + semester |

Not available in this schema, so not used: CGPA/SGPA, a real dropout label, "late arrival" attendance (present/absent only), and explicit completed-vs-pending subject tracking. A student with no attendance and/or no results yet is flagged `insufficient_data` rather than scored as if genuinely low-risk.

### How the score works

A transparent, weighted formula (not a black box) — see `main_app/risk/config.py` for the exact weights and `main_app/risk/scoring.py` for the formula:

```text
score = 0.35 × attendance shortfall
      + 0.35 × academic shortfall
      + 0.20 × failed-subjects penalty
      + 0.10 × negative attendance-trend penalty
```

Bands: **0–39 Low**, **40–69 Medium**, **70–100 High** — all configurable in one place (`main_app/risk/config.py`), not scattered as magic numbers throughout the codebase.

### Training and evaluation

```bash
python manage.py train_risk_model
```

Builds features for every student, uses the heuristic score above to generate training labels, then cross-validates **Logistic Regression** vs **Random Forest** (stratified k-fold, since the seeded dataset is small — a single train/test split would leave too few test rows to trust) and saves the model with the better **recall on the High-risk class**. Recall is prioritized over raw accuracy deliberately: missing a genuinely at-risk student (a false negative) is worse here than flagging one who turns out fine (a false positive), since the intervention itself is just a check-in. Prints accuracy, precision, recall, F1, and a confusion matrix per class. If every student in the data currently falls into a single risk category (true of the seeded demo data — nothing to differentiate), it says so and skips fitting a model rather than faking a result; predictions then fall back to the heuristic score directly.

```bash
python manage.py predict_student_risk [--student <id>]
```

Loads the latest trained model (or the heuristic alone if none exists yet), computes and stores one `StudentRiskPrediction` row per student, and prints a summary. Predictions are **not** recomputed on every page load — this command is the only thing that updates them; re-run it after new attendance/results are entered or at the end of a term. (The project has `django-rq` available as optional infra if you want to automate that later — not wired up by default, to keep this first version simple.)

### Where to see it

- **HOD/Admin**: sidebar → "At-Risk Students" (`/admin/risk/`) — summary counts, filter/search/sort, and a per-student detail page.
- **Staff**: the existing Proctor Dashboard now shows a Risk badge next to each proctored student, linking to a detail view. A staff member can only view risk details for students they actively proctor (object-level check, same pattern as the existing fee-review permission).
- **Students** do not see their own risk classification — internal academic risk assessments are treated as sensitive information, not shown to the student it's about.

### Limitations

- Trained on a small seeded demo dataset (23 students in one course) — the model-comparison numbers are illustrative of the pipeline, not a validated real-world evaluation.
- The risk score is a heuristic, not a calibrated probability, unless/until trained on genuine outcome labels.
- No personal/sensitive attributes (race, religion, caste, etc.) are used or available as features — only academic and attendance indicators.