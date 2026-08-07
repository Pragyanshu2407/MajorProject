from django.db import migrations

# NOTE: main_app.Room and main_app.TimetableEntry are already created portably
# by 0001_initial's CreateModel operations. This migration's raw SQL predates
# that (or was meant as a belt-and-suspenders safeguard) and used SQLite-only
# syntax ("... AUTOINCREMENT"), which is a no-op in practice on SQLite (the
# tables already exist by the time this runs, so "IF NOT EXISTS" short-circuits
# it) but a hard syntax error on Postgres, since AUTOINCREMENT isn't valid
# there and the statement fails to parse before "IF NOT EXISTS" is even
# considered. Restricting execution to the sqlite vendor preserves the exact
# original (no-op) behavior for existing SQLite installs while making this a
# clean no-op elsewhere, since 0001_initial already covers table creation.

_CREATE_ROOM_SQLITE = """
CREATE TABLE IF NOT EXISTS "main_app_room" (
    "id" integer NOT NULL PRIMARY KEY AUTOINCREMENT,
    "name" varchar(64) NOT NULL UNIQUE,
    "capacity" integer NOT NULL DEFAULT 0
);
"""

_CREATE_TIMETABLEENTRY_SQLITE = """
CREATE TABLE IF NOT EXISTS "main_app_timetableentry" (
    "id" integer NOT NULL PRIMARY KEY AUTOINCREMENT,
    "day" varchar(3) NOT NULL,
    "period_number" smallint NOT NULL,
    "created_at" datetime NOT NULL,
    "updated_at" datetime NOT NULL,
    "course_id" integer NOT NULL REFERENCES "main_app_course" ("id"),
    "room_id" integer NOT NULL REFERENCES "main_app_room" ("id"),
    "session_id" integer NOT NULL REFERENCES "main_app_session" ("id"),
    "staff_id" integer NOT NULL REFERENCES "main_app_staff" ("id"),
    "subject_id" integer NOT NULL REFERENCES "main_app_subject" ("id"),
    UNIQUE ("session_id", "day", "period_number", "staff_id"),
    UNIQUE ("session_id", "day", "period_number", "room_id"),
    UNIQUE ("session_id", "day", "period_number", "course_id")
);
"""


def create_tables_sqlite_only(apps, schema_editor):
    if schema_editor.connection.vendor != "sqlite":
        return
    schema_editor.execute(_CREATE_ROOM_SQLITE)
    schema_editor.execute(_CREATE_TIMETABLEENTRY_SQLITE)


def drop_tables_sqlite_only(apps, schema_editor):
    if schema_editor.connection.vendor != "sqlite":
        return
    schema_editor.execute("DROP TABLE IF EXISTS main_app_timetableentry;")
    schema_editor.execute("DROP TABLE IF EXISTS main_app_room;")


class Migration(migrations.Migration):
    dependencies = [
        ("main_app", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(create_tables_sqlite_only, reverse_code=drop_tables_sqlite_only),
    ]
