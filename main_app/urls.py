"""college_management_system URL Configuration

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/3.1/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.urls import path

from main_app.EditResultView import EditResultView

from . import hod_views, staff_views, student_views, views

urlpatterns = [
    path("", views.login_page, name='login_page'),
    path("get_attendance", views.get_attendance, name='get_attendance'),
    path("firebase-messaging-sw.js", views.showFirebaseJS, name='showFirebaseJS'),
    path("doLogin/", views.doLogin, name='user_login'),
    path("logout_user/", views.logout_user, name='user_logout'),
    path("admin/home/", hod_views.admin_home, name='admin_home'),
    path("staff/add", hod_views.add_staff, name='add_staff'),
    path("course/add", hod_views.add_course, name='add_course'),
    path("send_student_notification/", hod_views.send_student_notification,
         name='send_student_notification'),
    path("send_staff_notification/", hod_views.send_staff_notification,
         name='send_staff_notification'),
    path("add_session/", hod_views.add_session, name='add_session'),
    path("admin_notify_student", hod_views.admin_notify_student,
         name='admin_notify_student'),
    path("admin_notify_staff", hod_views.admin_notify_staff,
         name='admin_notify_staff'),
    path("admin_view_profile", hod_views.admin_view_profile,
         name='admin_view_profile'),
    path("check_email_availability", hod_views.check_email_availability,
         name="check_email_availability"),
    path("session/manage/", hod_views.manage_session, name='manage_session'),
    path("session/edit/<int:session_id>",
         hod_views.edit_session, name='edit_session'),
    path("student/view/feedback/", hod_views.student_feedback_message,
         name="student_feedback_message",),
    path("staff/view/feedback/", hod_views.staff_feedback_message,
         name="staff_feedback_message",),
    path("student/view/leave/", hod_views.view_student_leave,
         name="view_student_leave",),
    path("staff/view/leave/", hod_views.view_staff_leave, name="view_staff_leave",),
    path("attendance/view/", hod_views.admin_view_attendance,
         name="admin_view_attendance",),
    path("attendance/fetch/", hod_views.get_admin_attendance,
         name='get_admin_attendance'),
    path("admin/timetable/manage/", hod_views.manage_timetable,
         name='manage_timetable'),
    path("admin/extra/requests/", hod_views.manage_extra_requests, name='manage_extra_requests'),
    path("admin/extra/requests/<int:request_id>/status/", hod_views.update_extra_request_status, name='update_extra_request_status'),
    path("admin/extra/schedule/", hod_views.admin_schedule_extra_class, name='admin_schedule_extra_class'),
    path("admin/extra/classes/", hod_views.extra_classes_dashboard, name='extra_classes_dashboard'),
    path("admin/extra/classes/<int:schedule_id>/status/", hod_views.update_extra_class_status, name='update_extra_class_status'),
    path("admin/unavailability/", hod_views.view_staff_unavailability, name='view_staff_unavailability'),
    path("admin/reset/maintenance/", hod_views.admin_reset_maintenance, name='admin_reset_maintenance'),
    path("admin/proctors/manage/", hod_views.manage_proctors, name='manage_proctors'),
    path("student/add/", hod_views.add_student, name='add_student'),
    path("subject/add/", hod_views.add_subject, name='add_subject'),
    path("staff/manage/", hod_views.manage_staff, name='manage_staff'),
    path("student/manage/", hod_views.manage_student, name='manage_student'),
    path("course/manage/", hod_views.manage_course, name='manage_course'),
    path("subject/manage/", hod_views.manage_subject, name='manage_subject'),
    path("staff/edit/<int:staff_id>", hod_views.edit_staff, name='edit_staff'),
    path("staff/delete/<int:staff_id>",
         hod_views.delete_staff, name='delete_staff'),

    path("course/delete/<int:course_id>",
         hod_views.delete_course, name='delete_course'),

    path("subject/delete/<int:subject_id>",
         hod_views.delete_subject, name='delete_subject'),

    path("session/delete/<int:session_id>",
         hod_views.delete_session, name='delete_session'),

    path("student/delete/<int:student_id>",
         hod_views.delete_student, name='delete_student'),
    path("student/edit/<int:student_id>",
         hod_views.edit_student, name='edit_student'),
    path("course/edit/<int:course_id>",
         hod_views.edit_course, name='edit_course'),
    path("subject/edit/<int:subject_id>",
         hod_views.edit_subject, name='edit_subject'),

    path("admin/risk/", hod_views.risk_dashboard, name='risk_dashboard'),
    path("admin/risk/<int:student_id>/",
         hod_views.admin_student_risk_detail, name='admin_student_risk_detail'),


    # Staff
    path("staff/home/", staff_views.staff_home, name='staff_home'),
    path("staff/apply/leave/", staff_views.staff_apply_leave,
         name='staff_apply_leave'),
    path("staff/feedback/", staff_views.staff_feedback, name='staff_feedback'),
    path("staff/view/profile/", staff_views.staff_view_profile,
         name='staff_view_profile'),
    path("staff/notes/", staff_views.staff_manage_notes, name="staff_manage_notes"),
    path("staff/tests/", staff_views.staff_manage_tests, name="staff_manage_tests"),
    path("staff/tests/<int:test_id>/toggle/", staff_views.staff_toggle_test_active, name="staff_toggle_test_active"),
    path("staff/tests/<int:test_id>/questions/", staff_views.staff_add_question, name="staff_add_question"),
    path("staff/attendance/take/", staff_views.staff_take_attendance,
         name='staff_take_attendance'),
    path("staff/get_sections/", staff_views.get_sections, name='get_sections'),
    path("staff/attendance/update/", staff_views.staff_update_attendance,
         name='staff_update_attendance'),
    path("staff/get_students/", staff_views.get_students, name='get_students'),
     path("staff/addbook/", staff_views.add_book, name="add_book"),
    path("staff/issue_book/", staff_views.issue_book, name="issue_book"),
    path("staff/view_issued_book/", staff_views.view_issued_book, name="view_issued_book"),



    path("staff/attendance/fetch/", staff_views.get_student_attendance,
         name='get_student_attendance'),
    path("staff/attendance/save/",
         staff_views.save_attendance, name='save_attendance'),
    path("staff/attendance/update/save/",
         staff_views.update_attendance, name='update_attendance'),
    path("staff/fcmtoken/", staff_views.staff_fcmtoken, name='staff_fcmtoken'),
    path("staff/view/notification/", staff_views.staff_view_notification,
         name="staff_view_notification"),
    path("staff/result/add/", staff_views.staff_add_result, name='staff_add_result'),
    path("staff/result/edit/", EditResultView.as_view(),
         name='edit_student_result'),
    path('staff/result/fetch/', staff_views.fetch_student_result,
         name='fetch_student_result'),
    path("staff/timetable/", staff_views.staff_timetable, name='staff_timetable'),
    path("staff/proctor/dashboard/", staff_views.proctor_dashboard, name='proctor_dashboard'),
    path("staff/fees/review/<int:fee_id>/", staff_views.staff_review_fee, name='staff_review_fee'),
    path("staff/risk/<int:student_id>/", staff_views.staff_student_risk_detail, name='staff_student_risk_detail'),

    # Extra classes & unavailability
    path("staff/unavailability/", staff_views.staff_mark_unavailability, name='staff_mark_unavailability'),
    path("staff/extra/schedule/", staff_views.staff_schedule_extra_class, name='staff_schedule_extra_class'),
    path("staff/extra/request/", staff_views.staff_extra_class_request, name='staff_extra_class_request'),
    path("staff/extra/slots/", staff_views.staff_available_extra_slots, name='staff_available_extra_slots'),
    path("staff/extra/slots/<int:slot_id>/claim/", staff_views.staff_claim_extra_slot, name='staff_claim_extra_slot'),
    path("staff/extra/classes/", staff_views.staff_course_extra_classes, name='staff_extra_classes_course'),



    # Student
    path("student/home/", student_views.student_home, name='student_home'),
    path("student/view/attendance/", student_views.student_view_attendance,
         name='student_view_attendance'),
    path("student/apply/leave/", student_views.student_apply_leave,
         name='student_apply_leave'),
    path("student/feedback/", student_views.student_feedback,
         name='student_feedback'),
    path("student/view/profile/", student_views.student_view_profile,
         name='student_view_profile'),
    path("student/notes/", student_views.student_view_notes, name="student_view_notes"),
    path("student/tests/", student_views.student_available_tests, name="student_available_tests"),
    path("student/tests/<int:test_id>/take/", student_views.student_take_test, name="student_take_test"),
    path("student/fcmtoken/", student_views.student_fcmtoken,
         name='student_fcmtoken'),
     # path('student/todo',student_views.todo,name='todo'),

     
     path("student/viewbooks/", student_views.view_books, name="view_books"),

    path("student/view/notification/", student_views.student_view_notification,
         name="student_view_notification"),
    path('student/view/result/', student_views.student_view_result,
         name='student_view_result'),
    path("student/timetable/", student_views.student_timetable, name='student_timetable'),
    path("student/extra/classes/", student_views.student_extra_classes, name='student_extra_classes'),
    path("student/fees/", student_views.student_fees, name='student_fees'),

]
