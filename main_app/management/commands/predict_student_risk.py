from django.core.management.base import BaseCommand, CommandError

from main_app.models import Student, StudentRiskPrediction
from main_app.risk import config
from main_app.risk import model as risk_model
from main_app.risk.features import build_student_features


class Command(BaseCommand):
    help = (
        "Generate/update at-risk predictions for students, storing one row "
        "per student in StudentRiskPrediction. Uses the latest trained model "
        "if train_risk_model has been run, otherwise falls back to the "
        "heuristic risk score directly."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--student", type=int, default=None,
            help="Only predict for this Student id (default: all students).",
        )

    def handle(self, *args, **options):
        bundle = risk_model.load_latest()
        if bundle is None:
            self.stdout.write(self.style.WARNING(
                "No trained model found -- using the heuristic risk score directly. "
                "Run `python manage.py train_risk_model` first for model-driven "
                "confidence scores."
            ))
            model_version = config.HEURISTIC_ONLY_VERSION
        else:
            self.stdout.write(f"Using trained model {bundle['version']} ({bundle['model_name']}).")
            model_version = bundle["version"]

        students_qs = Student.objects.select_related("admin", "course", "semester")
        if options["student"] is not None:
            students_qs = students_qs.filter(id=options["student"])
            if not students_qs.exists():
                raise CommandError(f"No student with id {options['student']}")

        students = list(students_qs)
        counts = {config.RISK_LEVEL_LOW: 0, config.RISK_LEVEL_MEDIUM: 0, config.RISK_LEVEL_HIGH: 0}

        for student in students:
            features = build_student_features(student)
            score, level, confidence, factors = risk_model.predict_one(features, bundle)
            counts[level] += 1

            StudentRiskPrediction.objects.update_or_create(
                student=student,
                defaults={
                    "risk_score": score,
                    "risk_level": level,
                    "confidence": confidence,
                    "key_factors": factors,
                    "attendance_pct": features.get("attendance_pct"),
                    "academic_avg_pct": features.get("academic_avg_pct"),
                    "failed_subjects": features.get("failed_subjects_current") or 0,
                    "total_backlogs": features.get("total_backlogs") or 0,
                    "insufficient_data": features.get("insufficient_data", False),
                    "model_version": model_version,
                },
            )

        self.stdout.write(f"\nStudents analyzed: {len(students)}\n")
        self.stdout.write(f"High Risk: {counts[config.RISK_LEVEL_HIGH]}")
        self.stdout.write(f"Medium Risk: {counts[config.RISK_LEVEL_MEDIUM]}")
        self.stdout.write(f"Low Risk: {counts[config.RISK_LEVEL_LOW]}")
        self.stdout.write(self.style.SUCCESS("\nPredictions updated successfully."))
