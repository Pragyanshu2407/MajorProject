"""Shared helpers for building test fixtures without repeating CustomUser's
required-field boilerplate (profile_pic, gender, address, ...) in every
test module.
"""
from django.core.files.uploadedfile import SimpleUploadedFile

from main_app.models import CustomUser


def make_profile_pic():
    return SimpleUploadedFile("pic.jpg", b"filecontent", content_type="image/jpeg")


def create_staff_user(email, password="pass12345", course=None, **extra):
    user = CustomUser.objects.create_user(
        email=email, password=password, user_type=2,
        gender="M", address="Test", profile_pic=make_profile_pic(), **extra
    )
    if course is not None:
        user.staff.course = course
        user.staff.save()
    return user


def create_student_user(email, password="pass12345", course=None, session=None,
                         section=None, semester=None, **extra):
    user = CustomUser.objects.create_user(
        email=email, password=password, user_type=3,
        gender="F", address="Test", profile_pic=make_profile_pic(), **extra
    )
    student = user.student
    if course is not None:
        student.course = course
    if session is not None:
        student.session = session
    if section is not None:
        student.section = section
    if semester is not None:
        student.semester = semester
    student.save()
    return user


def create_hod_user(email, password="pass12345", **extra):
    return CustomUser.objects.create_user(
        email=email, password=password, user_type=1,
        gender="M", address="Test", profile_pic=make_profile_pic(), **extra
    )
