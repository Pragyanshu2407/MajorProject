from django.core.management.base import BaseCommand

from main_app.models import Student
from main_app.risk import model as risk_model
from main_app.risk.features import build_student_features


class Command(BaseCommand):
    help = (
        "Train the student at-risk classifier: builds features for every "
        "student, cross-validates Logistic Regression vs Random Forest "
        "against the heuristic risk labels, and saves the better model. "
        "Run python manage.py predict_student_risk afterwards to generate "
        "and store predictions."
    )

    def handle(self, *args, **options):
        students = list(Student.objects.select_related("admin", "course", "semester"))
        if not students:
            self.stdout.write(self.style.WARNING("No students found. Nothing to train on."))
            return

        feature_dicts = [build_student_features(s) for s in students]
        usable = [f for f in feature_dicts if not f["insufficient_data"]]

        self.stdout.write(f"Students on file: {len(students)}")
        self.stdout.write(f"Students with usable attendance + marks data: {len(usable)}")

        if len(usable) < 2:
            self.stdout.write(self.style.ERROR(
                "Fewer than 2 students have both attendance and marks recorded -- "
                "nothing to train on yet."
            ))
            return

        result = risk_model.train(usable)

        for warning in result["warnings"]:
            self.stdout.write(self.style.WARNING(f"Warning: {warning}"))

        self.stdout.write(f"Label distribution (from the heuristic): {result['label_distribution']}")

        if result["cv_metrics"]:
            self.stdout.write("\nCross-validated comparison (Logistic Regression vs Random Forest):")
            for name, metrics in result["cv_metrics"].items():
                self.stdout.write(
                    f"  {name}: accuracy={metrics['accuracy']:.2f} "
                    f"precision(macro)={metrics['precision_macro']:.2f} "
                    f"recall(macro)={metrics['recall_macro']:.2f} "
                    f"f1(macro)={metrics['f1_macro']:.2f} "
                    f"high_risk_recall={metrics['high_risk_recall']:.2f}"
                )
                self.stdout.write(f"    confusion matrix {metrics['confusion_matrix_labels']}:")
                for row in metrics["confusion_matrix"]:
                    self.stdout.write(f"      {row}")
            self.stdout.write(
                "\nHigh-risk recall is the deciding metric: missing a genuinely "
                "at-risk student (a false negative) is worse here than flagging "
                "one who turns out fine (a false positive), since the intervention "
                "itself is just a check-in, not a punitive action."
            )

        if result["chosen_model"] is None:
            self.stdout.write(self.style.WARNING(
                "\nNo model was trained (see warning above). "
                "predict_student_risk will use the heuristic score directly."
            ))
            return

        version = risk_model.save(result)
        self.stdout.write(self.style.SUCCESS(
            f"\nSaved {result['chosen_model']} as model {version}."
        ))
