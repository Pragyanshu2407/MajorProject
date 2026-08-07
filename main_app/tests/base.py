import shutil
import tempfile

from django.test import TestCase, override_settings


class MediaIsolatedTestCase(TestCase):
    """Base TestCase for anything that creates a CustomUser (profile_pic is
    a required ImageField) or otherwise saves through file storage.

    Django's TestCase rolls back database writes after each test, but does
    NOT sandbox filesystem writes -- without this, every test run leaves
    real files behind in the project's actual media/ directory, forever
    (discovered because a full run of this suite left ~350 stray files
    there). Subclass this instead of plain TestCase for any test that goes
    through create_staff_user/create_student_user/create_hod_user or
    otherwise touches default_storage.
    """

    @classmethod
    def setUpClass(cls):
        cls._media_root = tempfile.mkdtemp(prefix="cms_test_media_")
        cls._media_override = override_settings(MEDIA_ROOT=cls._media_root)
        cls._media_override.enable()
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls._media_override.disable()
        shutil.rmtree(cls._media_root, ignore_errors=True)
