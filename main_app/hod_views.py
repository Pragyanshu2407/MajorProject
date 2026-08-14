import json
from django.conf import settings
from django.contrib import messages
from django.core.cache import cache
from django.core.files.storage import default_storage
from django.core.paginator import Paginator
from django.http import HttpResponse, JsonResponse
from django.shortcuts import (HttpResponse, HttpResponseRedirect,
                              get_object_or_404, redirect, render)
from django.urls import reverse
from django.views.generic import UpdateView
from django.db.models import Count, Q
from django.db.models.functions import TruncDate
from django.db import transaction
from django.utils import timezone
from datetime import timedelta

from .forms import *
from .models import *
from . import notifications

MANAGEMENT_TABLE_PAGE_SIZE = 20


# Single shared key: the admin dashboard's stats are system-wide aggregates,
# not per-user, so every HOD/admin who visits it sees (and can share) the
# same cached snapshot.
ADMIN_DASHBOARD_CACHE_KEY = "admin_home:dashboard:v1"


def invalidate_admin_dashboard_cache():
    """Force the next admin_home request to recompute stats from the DB.

    Not wired into per-model save signals on purpose: this view aggregates
    counts across a dozen+ models (staff, students, subjects, attendance,
    notifications, feedback, leave...), so a fully write-triggered
    invalidation scheme would mean hooking signals on all of them for a
    dashboard where a few minutes of staleness is an acceptable trade-off.
    Time-based expiry (CACHE_DASHBOARD_TIMEOUT) handles the common case;
    this function exists for call sites that need an immediate refresh.
    """
    cache.delete(ADMIN_DASHBOARD_CACHE_KEY)


def admin_home(request):
    force_refresh = request.GET.get('refresh') == '1'
    dashboard_context = None if force_refresh else cache.get(ADMIN_DASHBOARD_CACHE_KEY)

    if dashboard_context is not None:
        return render(request, 'hod_template/home_content.html', dashboard_context)

    dashboard_context = _build_admin_dashboard_context()
    cache.set(ADMIN_DASHBOARD_CACHE_KEY, dashboard_context, settings.CACHE_DASHBOARD_TIMEOUT)
    return render(request, 'hod_template/home_content.html', dashboard_context)


def _build_admin_dashboard_context():
    # NOTE: this used to also compute per-subject attendance counts,
    # per-course subject/student counts, a second per-subject student
    # count, and per-student present/absent/leave breakdowns -- ~55 of the
    # 71 queries this view made. None of that data is referenced anywhere
    # in hod_template/home_content.html (verified: grepped the whole
    # templates/ tree for every one of those context keys, zero hits) --
    # it's the template this view has always rendered, unconditionally, so
    # it wasn't a "maybe used elsewhere" situation. Removed rather than
    # optimized, since zero queries beats however-few an annotate() would
    # take for data nothing displays.
    total_staff = Staff.objects.count()
    total_students = Student.objects.count()
    total_subject = Subject.objects.count()
    total_course = Course.objects.count()

    # Attendance trend (14 days): was 14 separate COUNT queries (one per
    # day); grouping by date in a single query does the same job in one.
    days14 = [timezone.now().date() - timedelta(days=i) for i in range(13, -1, -1)]
    att_labels = [d.strftime("%b %d") for d in days14]
    att_by_date = dict(
        Attendance.objects.filter(date__range=(days14[0], days14[-1]))
        .values_list('date')
        .annotate(count=Count('id'))
    )
    att_counts = [att_by_date.get(d, 0) for d in days14]

    # Feedback trend (14 days, staff vs student): was 28 separate COUNT
    # queries; TruncDate + one grouped query each replaces that with 2.
    days14_dt = [timezone.now() - timedelta(days=i) for i in range(13, -1, -1)]
    fb_labels = [d.strftime("%b %d") for d in days14_dt]
    day_dates = [d.date() for d in days14_dt]

    fb_student_by_date = dict(
        FeedbackStudent.objects.filter(created_at__date__range=(day_dates[0], day_dates[-1]))
        .annotate(day=TruncDate('created_at')).values_list('day')
        .annotate(count=Count('id'))
    )
    fb_student = [fb_student_by_date.get(d, 0) for d in day_dates]

    fb_staff_by_date = dict(
        FeedbackStaff.objects.filter(created_at__date__range=(day_dates[0], day_dates[-1]))
        .annotate(day=TruncDate('created_at')).values_list('day')
        .annotate(count=Count('id'))
    )
    fb_staff = [fb_staff_by_date.get(d, 0) for d in day_dates]

    # Leave composition (30 days): already just 2 queries, no change needed.
    days30_dt = [timezone.now() - timedelta(days=i) for i in range(29, -1, -1)]
    leave_student_30 = LeaveReportStudent.objects.filter(created_at__date__in=[d.date() for d in days30_dt]).count()
    leave_staff_30 = LeaveReportStaff.objects.filter(created_at__date__in=[d.date() for d in days30_dt]).count()
    leave_comp_json = json.dumps({"student": leave_student_30, "staff": leave_staff_30})

    context = {
        'page_title': "Administrative Dashboard",
        'total_students': total_students,
        'total_staff': total_staff,
        'total_course': total_course,
        'total_subject': total_subject,
        "att_labels": att_labels,
        "att_counts": att_counts,
        "fb_labels": fb_labels,
        "fb_student": fb_student,
        "fb_staff": fb_staff,
        "leave_comp_json": leave_comp_json,
    }
    return context


def manage_proctors(request):
    form = ProctorAssignmentForm(request.POST or None)
    assignments = ProctorAssignment.objects.select_related("proctor", "student").all()
    context = {
        "page_title": "Manage Proctors",
        "form": form,
        "assignments": assignments,
    }
    if request.method == "POST":
        if form.is_valid():
            try:
                obj = form.save(commit=False)
                obj.clean()
                obj.save()
                messages.success(request, "Proctor assigned successfully")
                return redirect(reverse("manage_proctors"))
            except Exception as e:
                messages.error(request, f"Could not assign proctor: {e}")
        else:
            messages.error(request, "Please correct the errors below")
    return render(request, "hod_template/manage_proctors.html", context)


def add_staff(request):
    form = StaffForm(request.POST or None, request.FILES or None)
    # On initial GET, if a course is provided, filter sections to that course
    if request.method == 'GET':
        course_id = request.GET.get('course_id')
        if course_id:
            try:
                course = Course.objects.get(id=int(course_id))
                form.fields['sections'].queryset = Section.objects.filter(course=course)
                # Reflect selected course in the form
                form.fields['course'].initial = course.id
            except (ValueError, TypeError, Course.DoesNotExist):
                pass
    context = {'form': form, 'page_title': 'Add Staff'}
    if request.method == 'POST':
        if form.is_valid():
            first_name = form.cleaned_data.get('first_name')
            last_name = form.cleaned_data.get('last_name')
            address = form.cleaned_data.get('address')
            email = form.cleaned_data.get('email')
            gender = form.cleaned_data.get('gender')
            password = form.cleaned_data.get('password')
            course = form.cleaned_data.get('course')
            sections = form.cleaned_data.get('sections')
            semesters = form.cleaned_data.get('semesters')
            passport = request.FILES.get('profile_pic')
            fs = default_storage
            filename = fs.save(passport.name, passport)
            passport_url = fs.url(filename)
            try:
                user = CustomUser.objects.create_user(
                    email=email, password=password, user_type=2, first_name=first_name, last_name=last_name, profile_pic=passport_url)
                user.gender = gender
                user.address = address
                user.staff.course = course
                # Assign sections the staff can teach
                if sections is not None:
                    user.staff.save()
                    user.staff.sections.set(sections)
                # Assign semesters the staff can teach
                if semesters is not None:
                    user.staff.save()
                    user.staff.semesters.set(semesters)
                user.save()
                messages.success(request, "Successfully Added")
                return redirect(reverse('add_staff'))

            except Exception as e:
                messages.error(request, "Could Not Add " + str(e))
        else:
            messages.error(request, "Please fulfil all requirements")

    return render(request, 'hod_template/add_staff_template.html', context)


def add_student(request):
    student_form = StudentForm(request.POST or None, request.FILES or None)
    context = {'form': student_form, 'page_title': 'Add Student'}
    if request.method == 'POST':
        if student_form.is_valid():
            first_name = student_form.cleaned_data.get('first_name')
            last_name = student_form.cleaned_data.get('last_name')
            address = student_form.cleaned_data.get('address')
            email = student_form.cleaned_data.get('email')
            gender = student_form.cleaned_data.get('gender')
            password = student_form.cleaned_data.get('password')
            course = student_form.cleaned_data.get('course')
            session = student_form.cleaned_data.get('session')
            section = student_form.cleaned_data.get('section')
            semester = student_form.cleaned_data.get('semester')
            passport = request.FILES['profile_pic']
            fs = default_storage
            filename = fs.save(passport.name, passport)
            passport_url = fs.url(filename)
            try:
                user = CustomUser.objects.create_user(
                    email=email, password=password, user_type=3, first_name=first_name, last_name=last_name, profile_pic=passport_url)
                user.gender = gender
                user.address = address
                user.student.session = session
                user.student.course = course
                user.student.section = section
                user.student.semester = semester
                user.save()
                messages.success(request, "Successfully Added")
                return redirect(reverse('add_student'))
            except Exception as e:
                messages.error(request, "Could Not Add: " + str(e))
        else:
            messages.error(request, "Could Not Add: ")
    return render(request, 'hod_template/add_student_template.html', context)


def add_course(request):
    form = CourseForm(request.POST or None)
    context = {
        'form': form,
        'page_title': 'Add Course'
    }
    if request.method == 'POST':
        if form.is_valid():
            name = form.cleaned_data.get('name')
            try:
                course = Course()
                course.name = name
                course.save()
                messages.success(request, "Successfully Added")
                return redirect(reverse('add_course'))
            except:
                messages.error(request, "Could Not Add")
        else:
            messages.error(request, "Could Not Add")
    return render(request, 'hod_template/add_course_template.html', context)


def add_subject(request):
    form = SubjectForm(request.POST or None)
    context = {
        'form': form,
        'page_title': 'Add Subject'
    }
    if request.method == 'POST':
        if form.is_valid():
            try:
                # Persist all fields (including credits) using the model form
                form.save()
                messages.success(request, "Successfully Added")
                return redirect(reverse('add_subject'))

            except Exception as e:
                messages.error(request, "Could Not Add " + str(e))
        else:
            messages.error(request, "Fill Form Properly")

    return render(request, 'hod_template/add_subject_template.html', context)


def manage_staff(request):
    all_staff_qs = (
        CustomUser.objects.filter(user_type=2)
        .select_related('staff__course')
        .order_by('last_name', 'first_name')
    )
    page_obj = Paginator(all_staff_qs, MANAGEMENT_TABLE_PAGE_SIZE).get_page(request.GET.get('page'))
    context = {
        'allStaff': page_obj,
        'page_obj': page_obj,
        'page_title': 'Manage Staff'
    }
    return render(request, "hod_template/manage_staff.html", context)


def manage_student(request):
    students_qs = (
        CustomUser.objects.filter(user_type=3)
        .select_related('student__course')
        .order_by('last_name', 'first_name')
    )
    page_obj = Paginator(students_qs, MANAGEMENT_TABLE_PAGE_SIZE).get_page(request.GET.get('page'))
    context = {
        'students': page_obj,
        'page_obj': page_obj,
        'page_title': 'Manage Students'
    }
    return render(request, "hod_template/manage_student.html", context)


RISK_SORT_OPTIONS = {"-risk_score", "risk_score", "student__admin__last_name", "-predicted_at"}


def risk_dashboard(request):
    predictions_qs = StudentRiskPrediction.objects.select_related(
        "student__admin", "student__course"
    )

    risk_filter = request.GET.get("risk", "")
    if risk_filter in dict(StudentRiskPrediction.RISK_CHOICES):
        predictions_qs = predictions_qs.filter(risk_level=risk_filter)

    course_filter = request.GET.get("course", "")
    if course_filter:
        predictions_qs = predictions_qs.filter(student__course_id=course_filter)

    search = request.GET.get("q", "").strip()
    if search:
        predictions_qs = predictions_qs.filter(
            Q(student__admin__first_name__icontains=search)
            | Q(student__admin__last_name__icontains=search)
            | Q(student__admin__email__icontains=search)
        )

    sort = request.GET.get("sort", "-risk_score")
    predictions_qs = predictions_qs.order_by(sort if sort in RISK_SORT_OPTIONS else "-risk_score")

    # Summary cards always reflect institution-wide totals, independent of
    # whatever filters are currently applied to the table below.
    summary = {
        level: StudentRiskPrediction.objects.filter(risk_level=level).count()
        for level, _ in StudentRiskPrediction.RISK_CHOICES
    }
    unanalyzed_count = Student.objects.count() - StudentRiskPrediction.objects.count()

    page_obj = Paginator(predictions_qs, MANAGEMENT_TABLE_PAGE_SIZE).get_page(request.GET.get("page"))

    qs_params = request.GET.copy()
    qs_params.pop("page", None)
    qs = qs_params.urlencode()

    context = {
        "page_title": "At-Risk Students",
        "predictions": page_obj,
        "page_obj": page_obj,
        "summary": summary,
        "unanalyzed_count": unanalyzed_count,
        "courses": Course.objects.order_by("name"),
        "risk_choices": StudentRiskPrediction.RISK_CHOICES,
        "current_risk": risk_filter,
        "current_course": course_filter,
        "current_q": search,
        "current_sort": sort,
        "qs_prefix": f"{qs}&" if qs else "",
    }
    return render(request, "hod_template/risk_dashboard.html", context)


def admin_student_risk_detail(request, student_id):
    student = get_object_or_404(
        Student.objects.select_related("admin", "course", "semester"), id=student_id
    )
    prediction = StudentRiskPrediction.objects.filter(student=student).first()
    context = {
        "page_title": f"Risk: {student.admin.first_name} {student.admin.last_name}",
        "student": student,
        "prediction": prediction,
    }
    return render(request, "hod_template/student_risk_detail.html", context)


def manage_course(request):
    courses_qs = Course.objects.order_by('name')
    page_obj = Paginator(courses_qs, MANAGEMENT_TABLE_PAGE_SIZE).get_page(request.GET.get('page'))
    context = {
        'courses': page_obj,
        'page_obj': page_obj,
        'page_title': 'Manage Courses'
    }
    return render(request, "hod_template/manage_course.html", context)


def manage_subject(request):
    subjects_qs = (
        Subject.objects.select_related('staff__admin')
        .prefetch_related('courses', 'sections')
        .order_by('name')
    )
    page_obj = Paginator(subjects_qs, MANAGEMENT_TABLE_PAGE_SIZE).get_page(request.GET.get('page'))
    context = {
        'subjects': page_obj,
        'page_obj': page_obj,
        'page_title': 'Manage Subjects'
    }
    return render(request, "hod_template/manage_subject.html", context)


def edit_staff(request, staff_id):
    staff = get_object_or_404(Staff, id=staff_id)
    form = StaffForm(request.POST or None, instance=staff)
    context = {
        'form': form,
        'staff_id': staff_id,
        'page_title': 'Edit Staff'
    }
    if request.method == 'POST':
        if form.is_valid():
            first_name = form.cleaned_data.get('first_name')
            last_name = form.cleaned_data.get('last_name')
            address = form.cleaned_data.get('address')
            username = form.cleaned_data.get('username')
            email = form.cleaned_data.get('email')
            gender = form.cleaned_data.get('gender')
            password = form.cleaned_data.get('password') or None
            course = form.cleaned_data.get('course')
            sections = form.cleaned_data.get('sections')
            semesters = form.cleaned_data.get('semesters')
            passport = request.FILES.get('profile_pic') or None
            try:
                user = CustomUser.objects.get(id=staff.admin.id)
                user.username = username
                user.email = email
                if password != None:
                    user.set_password(password)
                if passport != None:
                    fs = default_storage
                    filename = fs.save(passport.name, passport)
                    passport_url = fs.url(filename)
                    user.profile_pic = passport_url
                user.first_name = first_name
                user.last_name = last_name
                user.gender = gender
                user.address = address
                staff.course = course
                # Update teachable sections
                if sections is not None:
                    staff.save()
                    staff.sections.set(sections)
                # Update teachable semesters
                if semesters is not None:
                    staff.save()
                    staff.semesters.set(semesters)
                user.save()
                staff.save()
                messages.success(request, "Successfully Updated")
                return redirect(reverse('edit_staff', args=[staff_id]))
            except Exception as e:
                messages.error(request, "Could Not Update " + str(e))
        else:
                messages.error(request, "Please fil form properly")
    else:
        # Staff instance already loaded via get_object_or_404; simply render the form
        return render(request, "hod_template/edit_staff_template.html", context)


def edit_student(request, student_id):
    student = get_object_or_404(Student, id=student_id)
    form = StudentForm(request.POST or None, instance=student)
    context = {
        'form': form,
        'student_id': student_id,
        'page_title': 'Edit Student'
    }
    if request.method == 'POST':
        if form.is_valid():
            first_name = form.cleaned_data.get('first_name')
            last_name = form.cleaned_data.get('last_name')
            address = form.cleaned_data.get('address')
            username = form.cleaned_data.get('username')
            email = form.cleaned_data.get('email')
            gender = form.cleaned_data.get('gender')
            password = form.cleaned_data.get('password') or None
            course = form.cleaned_data.get('course')
            session = form.cleaned_data.get('session')
            section = form.cleaned_data.get('section')
            semester = form.cleaned_data.get('semester')
            passport = request.FILES.get('profile_pic') or None
            try:
                user = CustomUser.objects.get(id=student.admin.id)
                if passport != None:
                    fs = default_storage
                    filename = fs.save(passport.name, passport)
                    passport_url = fs.url(filename)
                    user.profile_pic = passport_url
                user.username = username
                user.email = email
                if password != None:
                    user.set_password(password)
                user.first_name = first_name
                user.last_name = last_name
                student.session = session
                user.gender = gender
                user.address = address
                student.course = course
                student.section = section
                student.semester = semester
                user.save()
                student.save()
                messages.success(request, "Successfully Updated")
                return redirect(reverse('edit_student', args=[student_id]))
            except Exception as e:
                messages.error(request, "Could Not Update " + str(e))
        else:
            messages.error(request, "Please Fill Form Properly!")
    else:
        return render(request, "hod_template/edit_student_template.html", context)


def edit_course(request, course_id):
    instance = get_object_or_404(Course, id=course_id)
    form = CourseForm(request.POST or None, instance=instance)
    context = {
        'form': form,
        'course_id': course_id,
        'page_title': 'Edit Course'
    }
    if request.method == 'POST':
        if form.is_valid():
            name = form.cleaned_data.get('name')
            try:
                course = Course.objects.get(id=course_id)
                course.name = name
                course.save()
                messages.success(request, "Successfully Updated")
            except:
                messages.error(request, "Could Not Update")
        else:
            messages.error(request, "Could Not Update")

    return render(request, 'hod_template/edit_course_template.html', context)


def edit_subject(request, subject_id):
    instance = get_object_or_404(Subject, id=subject_id)
    form = SubjectForm(request.POST or None, instance=instance)
    context = {
        'form': form,
        'subject_id': subject_id,
        'page_title': 'Edit Subject'
    }
    if request.method == 'POST':
        if form.is_valid():
            try:
                # Persist all fields (including credits) using the model form
                form.save()
                messages.success(request, "Successfully Updated")
                return redirect(reverse('edit_subject', args=[subject_id]))
            except Exception as e:
                messages.error(request, "Could Not Add " + str(e))
        else:
            messages.error(request, "Fill Form Properly")
    return render(request, 'hod_template/edit_subject_template.html', context)


def add_session(request):
    form = SessionForm(request.POST or None)
    context = {'form': form, 'page_title': 'Add Session'}
    if request.method == 'POST':
        if form.is_valid():
            try:
                form.save()
                messages.success(request, "Session Created")
                return redirect(reverse('add_session'))
            except Exception as e:
                messages.error(request, 'Could Not Add ' + str(e))
        else:
            messages.error(request, 'Fill Form Properly ')
    return render(request, "hod_template/add_session_template.html", context)


def manage_session(request):
    sessions = Session.objects.all()
    context = {'sessions': sessions, 'page_title': 'Manage Sessions'}
    return render(request, "hod_template/manage_session.html", context)


def edit_session(request, session_id):
    instance = get_object_or_404(Session, id=session_id)
    form = SessionForm(request.POST or None, instance=instance)
    context = {'form': form, 'session_id': session_id,
               'page_title': 'Edit Session'}
    if request.method == 'POST':
        if form.is_valid():
            try:
                form.save()
                messages.success(request, "Session Updated")
                return redirect(reverse('edit_session', args=[session_id]))
            except Exception as e:
                messages.error(
                    request, "Session Could Not Be Updated " + str(e))
                return render(request, "hod_template/edit_session_template.html", context)
        else:
            messages.error(request, "Invalid Form Submitted ")
            return render(request, "hod_template/edit_session_template.html", context)

    else:
        return render(request, "hod_template/edit_session_template.html", context)


def check_email_availability(request):
    email = request.POST.get("email")
    try:
        user = CustomUser.objects.filter(email=email).exists()
        if user:
            return HttpResponse(True)
        return HttpResponse(False)
    except Exception as e:
        return HttpResponse(False)


def student_feedback_message(request):
    if request.method != 'POST':
        feedbacks_qs = (
            FeedbackStudent.objects.select_related('student__admin', 'student__session')
            .order_by('-created_at')
        )
        page_obj = Paginator(feedbacks_qs, MANAGEMENT_TABLE_PAGE_SIZE).get_page(request.GET.get('page'))
        context = {
            'feedbacks': page_obj,
            'page_obj': page_obj,
            'page_title': 'Student Feedback Messages'
        }
        return render(request, 'hod_template/student_feedback_template.html', context)
    else:
        feedback_id = request.POST.get('id')
        try:
            feedback = get_object_or_404(FeedbackStudent, id=feedback_id)
            reply = request.POST.get('reply')
            feedback.reply = reply
            feedback.save()
            return HttpResponse(True)
        except Exception as e:
            return HttpResponse(False)


def staff_feedback_message(request):
    if request.method != 'POST':
        feedbacks_qs = (
            FeedbackStaff.objects.select_related('staff__admin', 'staff__course')
            .order_by('-created_at')
        )
        page_obj = Paginator(feedbacks_qs, MANAGEMENT_TABLE_PAGE_SIZE).get_page(request.GET.get('page'))
        context = {
            'feedbacks': page_obj,
            'page_obj': page_obj,
            'page_title': 'Staff Feedback Messages'
        }
        return render(request, 'hod_template/staff_feedback_template.html', context)
    else:
        feedback_id = request.POST.get('id')
        try:
            feedback = get_object_or_404(FeedbackStaff, id=feedback_id)
            reply = request.POST.get('reply')
            feedback.reply = reply
            feedback.save()
            return HttpResponse(True)
        except Exception as e:
            return HttpResponse(False)


def view_staff_leave(request):
    if request.method != 'POST':
        leave_qs = (
            LeaveReportStaff.objects.select_related('staff__admin', 'staff__course')
            .order_by('-created_at')
        )
        page_obj = Paginator(leave_qs, MANAGEMENT_TABLE_PAGE_SIZE).get_page(request.GET.get('page'))
        context = {
            'allLeave': page_obj,
            'page_obj': page_obj,
            'page_title': 'Leave Applications From Staff'
        }
        return render(request, "hod_template/staff_leave_view.html", context)
    else:
        id = request.POST.get('id')
        status = request.POST.get('status')
        if (status == '1'):
            status = 1
        else:
            status = -1
        try:
            leave = get_object_or_404(LeaveReportStaff, id=id)
            leave.status = status
            leave.save()
            return HttpResponse(True)
        except Exception as e:
            return False


def view_student_leave(request):
    if request.method != 'POST':
        leave_qs = (
            LeaveReportStudent.objects.select_related('student__admin', 'student__course')
            .order_by('-created_at')
        )
        page_obj = Paginator(leave_qs, MANAGEMENT_TABLE_PAGE_SIZE).get_page(request.GET.get('page'))
        context = {
            'allLeave': page_obj,
            'page_obj': page_obj,
            'page_title': 'Leave Applications From Students'
        }
        return render(request, "hod_template/student_leave_view.html", context)
    else:
        id = request.POST.get('id')
        status = request.POST.get('status')
        if (status == '1'):
            status = 1
        else:
            status = -1
        try:
            leave = get_object_or_404(LeaveReportStudent, id=id)
            leave.status = status
            leave.save()
            return HttpResponse(True)
        except Exception as e:
            return False


def admin_view_attendance(request):
    subjects = Subject.objects.all()
    sessions = Session.objects.all()
    context = {
        'subjects': subjects,
        'sessions': sessions,
        'page_title': 'View Attendance'
    }

    return render(request, "hod_template/admin_view_attendance.html", context)


def manage_timetable(request):
    page_title = "Manage Timetable"
    room_form = RoomForm(prefix="room")
    entry_form = TimetableEntryForm(prefix="entry")

    if request.method == "POST":
        # Decide which action was submitted
        post_keys = list(request.POST.keys())
        if any(k.startswith("room-") for k in post_keys):
            room_form = RoomForm(request.POST, prefix="room")
            if room_form.is_valid():
                room_form.save()
                messages.success(request, "Room added")
                return redirect("manage_timetable")
            else:
                messages.error(request, "Please fix room form errors")
        elif any(k.startswith("entry-") for k in post_keys):
            entry_form = TimetableEntryForm(request.POST, prefix="entry")
            if entry_form.is_valid():
                try:
                    entry_form.save()
                    messages.success(request, "Timetable entry created")
                    return redirect("manage_timetable")
                except Exception as e:
                    messages.error(request, f"Error creating entry: {e}")
            else:
                messages.error(request, "Please fix timetable form errors")
        elif request.POST.get("erase_entries"):
            # Erase timetable entries for the selected session (or latest if not provided)
            session_id = request.POST.get("erase_session_id")
            session = None
            if session_id:
                try:
                    session = Session.objects.get(id=int(session_id))
                except (Session.DoesNotExist, ValueError):
                    session = None
            if session is None:
                session = Session.objects.order_by('-end_year').first()
            if session is None:
                messages.error(request, "No session found. Please create a session first.")
                return redirect("manage_timetable")

            deleted_count, _ = TimetableEntry.objects.filter(session=session).delete()
            messages.warning(request, f"Erased {deleted_count} timetable entr{'y' if deleted_count == 1 else 'ies'} for session {session}.")
            return redirect("manage_timetable")
        elif request.POST.get("auto_generate"):
            # One-click auto-generate using scheduling heuristic
            session = Session.objects.order_by('-end_year').first()
            if session is None:
                messages.error(request, "No session found. Please create a session first.")
                return redirect("manage_timetable")

            from .scheduling import generate_for_session

            summary = generate_for_session(session)
            created = summary.get("created", 0)
            skipped = summary.get("skipped", 0)
            errors = summary.get("errors", [])
            if created > 0:
                messages.success(request, f"Auto-generated {created} timetable entr{'y' if created == 1 else 'ies'} across all subjects.")
            else:
                messages.warning(request, "No entries generated. Ensure subjects have credits and free slots exist.")
            if skipped > 0:
                messages.info(request, f"Skipped {skipped} slot{'s' if skipped != 1 else ''} due to conflicts or validation.")
            if errors:
                messages.warning(request, f"{len(errors)} validation issues encountered during generation.")
            return redirect("manage_timetable")

    entries = TimetableEntry.objects.select_related("session", "course", "section", "subject", "staff", "room").order_by(
        "session__start_year", "day", "period_number"
    )

    sessions = Session.objects.order_by('-end_year')

    # Build audit summary for latest session
    latest_session = sessions.first()
    audit = None
    if latest_session:
        # Credits coverage per subject/section.
        # Was 1 COUNT query per (subject, section) pair -- for a college
        # with, say, 30 subjects x 3 sections each, that's 90+ queries on
        # every visit to this page. Pre-compute all counts for the session
        # in one grouped query, and prefetch each subject's sections (and
        # their course, needed for the label below) instead of a query per
        # subject for .sections.all().
        coverage = []
        entry_counts = {
            (row["subject_id"], row["course_id"], row["section_id"]): row["c"]
            for row in TimetableEntry.objects.filter(session=latest_session)
            .values("subject_id", "course_id", "section_id")
            .annotate(c=Count("id"))
        }
        for subj in Subject.objects.prefetch_related("sections__course"):
            credits = int(getattr(subj, "credits", 0) or 0)
            for section in subj.sections.all():
                cnt = entry_counts.get((subj.id, section.course_id, section.id), 0)
                status = "ok" if cnt == credits else ("under" if cnt < credits else "over")
                coverage.append({
                    "subject": subj.name,
                    "course": section.course.name,
                    "section": section.name,
                    "count": cnt,
                    "credits": credits,
                    "status": status,
                })

        # Conflicts (should be zero thanks to constraints; still compute for visibility)
        staff_conflicts = list(
            TimetableEntry.objects.filter(session=latest_session)
            .values("day", "period_number", "staff_id")
            .annotate(c=models.Count("id"))
            .filter(c__gt=1)
        )
        room_conflicts = list(
            TimetableEntry.objects.filter(session=latest_session)
            .values("day", "period_number", "room_id")
            .annotate(c=models.Count("id"))
            .filter(c__gt=1)
        )
        section_conflicts = list(
            TimetableEntry.objects.filter(session=latest_session)
            .values("day", "period_number", "section_id")
            .annotate(c=models.Count("id"))
            .filter(c__gt=1)
        )
        per_day_dupes = list(
            TimetableEntry.objects.filter(session=latest_session)
            .values("day", "section_id", "subject_id")
            .annotate(c=models.Count("id"))
            .filter(c__gt=1)
        )

        concurrency_slots = list(
            TimetableEntry.objects.filter(session=latest_session)
            .values("day", "period_number", "course_id")
            .annotate(sec_count=models.Count("section_id"))
            .filter(sec_count__gt=1)
        )

        audit = {
            "session": latest_session,
            "coverage": coverage,
            "conflicts": {
                "staff": staff_conflicts,
                "room": room_conflicts,
                "section": section_conflicts,
                "per_day_dupes": per_day_dupes,
            },
            "concurrency": concurrency_slots,
        }
    from .models import Room
    rooms = Room.objects.all().order_by("name")

    context = {
        "page_title": page_title,
        "room_form": room_form,
        "entry_form": entry_form,
        "entries": entries,
        "sessions": sessions,
        "audit": audit,
        "rooms": rooms,
    }
    return render(request, "hod_template/manage_timetable.html", context)


def manage_extra_requests(request):
    page_title = "Manage Extra Class Requests"
    # Filter and sort
    status = request.GET.get("status")
    qs = ExtraClassRequest.objects.select_related("staff", "subject", "course", "session").order_by("-created_at")
    if status in {"requested", "approved", "scheduled", "rejected", "cancelled"}:
        qs = qs.filter(status=status)
    context = {
        "page_title": page_title,
        "requests": qs,
        "status": status or "all",
    }
    return render(request, "hod_template/manage_extra_requests.html", context)


def update_extra_request_status(request, request_id: int):
    if request.method != "POST":
        return HttpResponse(status=405)
    action = request.POST.get("action")
    req = get_object_or_404(ExtraClassRequest, id=request_id)
    valid = {"approve": "approved", "reject": "rejected", "cancel": "cancelled"}
    if action not in valid:
        messages.error(request, "Invalid action")
        return redirect(reverse("manage_extra_requests"))
    new_status = valid[action]
    req.status = new_status
    req.save()
    # Notify staff
    note = f"Your extra class request for {req.subject} ({req.session}) is {new_status}."
    NotificationStaff.objects.create(staff=req.staff, message=note)
    TimetableAuditLog.objects.create(
        actor=request.user,
        action="extra_request",
        details=f"{new_status} {req.subject} by {req.staff}"
    )
    messages.success(request, f"Request {new_status}.")
    return redirect(reverse("manage_extra_requests"))


def extra_classes_dashboard(request):
    page_title = "Extra Classes Dashboard"
    status = request.GET.get("status")
    session_id = request.GET.get("session_id")

    schedules = ExtraClassSchedule.objects.select_related("staff", "subject", "course").order_by("-start_datetime")
    if status in {"requested", "approved", "rejected", "scheduled", "cancelled"}:
        schedules = schedules.filter(status=status)
    if session_id:
        try:
            schedules = schedules.filter(session_id=int(session_id))
        except ValueError:
            pass

    # Aggregate unavailability counts per staff for display/color coding
    unavailability = StaffUnavailability.objects.values("staff_id").annotate(count=models.Count("id"))
    unavail_map = {u["staff_id"]: u["count"] for u in unavailability}
    # Attach count to each schedule for template access
    for s in schedules:
        s.unavail_count = unavail_map.get(s.staff_id, 0)

    context = {
        "page_title": page_title,
        "schedules": schedules,
        "status": status or "all",
        "unavail_map": unavail_map,
        "sessions": Session.objects.all(),
        "selected_session_id": session_id or "",
    }
    return render(request, "hod_template/extra_classes_dashboard.html", context)


def view_staff_unavailability(request):
    """List all staff unavailability entries for admins/HOD with basic filtering."""
    page_title = "Staff Unavailability"
    # Optional filters
    course_id = request.GET.get("course_id")
    staff_id = request.GET.get("staff_id")
    session_id = request.GET.get("session_id")
    day = request.GET.get("day")

    qs = StaffUnavailability.objects.select_related("staff", "session").order_by("-created_at")
    if course_id:
        qs = qs.filter(staff__course_id=course_id)
    if staff_id:
        qs = qs.filter(staff_id=staff_id)
    if session_id:
        qs = qs.filter(session_id=session_id)
    if day:
        qs = qs.filter(day=day)

    context = {
        "page_title": page_title,
        "entries": qs,
        "courses": Course.objects.all(),
        "staffs": Staff.objects.all(),
        "sessions": Session.objects.all(),
        "selected": {
            "course_id": course_id or "",
            "staff_id": staff_id or "",
            "session_id": session_id or "",
            "day": day or "",
        },
    }
    return render(request, "hod_template/staff_unavailability.html", context)


def admin_reset_maintenance(request):
    """Admin tool to reset teacher unavailability and extra classes data.
    Supports full reset or by selected session.
    """
    page_title = "Reset Unavailability & Extra Classes"
    session_id = request.GET.get("session_id") or request.POST.get("session_id")
    selected_session = None
    if session_id:
        try:
            selected_session = Session.objects.get(id=session_id)
        except Session.DoesNotExist:
            selected_session = None

    # Counts for display
    def count_qs(qs):
        return qs.count()

    unavail_qs = StaffUnavailability.objects.all()
    extra_slots_qs = ExtraClassAvailability.objects.all()
    extra_requests_qs = ExtraClassRequest.objects.all()
    extra_schedules_qs = ExtraClassSchedule.objects.all()
    if selected_session:
        unavail_qs = unavail_qs.filter(session=selected_session)
        extra_slots_qs = extra_slots_qs.filter(session=selected_session)
        extra_requests_qs = extra_requests_qs.filter(session=selected_session)
        extra_schedules_qs = extra_schedules_qs.filter(session=selected_session)

    if request.method == "POST":
        action = request.POST.get("action")
        try:
            with transaction.atomic():
                if action == "reset_unavailability":
                    deleted, _ = unavail_qs.delete()
                    messages.success(request, f"Reset {deleted} unavailability records" + (f" for session {selected_session}" if selected_session else ""))
                elif action == "reset_extra_slots":
                    deleted, _ = extra_slots_qs.delete()
                    messages.success(request, f"Reset {deleted} extra slots" + (f" for session {selected_session}" if selected_session else ""))
                elif action == "reset_extra_requests":
                    deleted, _ = extra_requests_qs.delete()
                    messages.success(request, f"Reset {deleted} extra class requests" + (f" for session {selected_session}" if selected_session else ""))
                elif action == "reset_extra_schedules":
                    deleted, _ = extra_schedules_qs.delete()
                    messages.success(request, f"Reset {deleted} extra class schedules" + (f" for session {selected_session}" if selected_session else ""))
                elif action == "reset_all":
                    d1, _ = unavail_qs.delete()
                    d2, _ = extra_slots_qs.delete()
                    d3, _ = extra_requests_qs.delete()
                    d4, _ = extra_schedules_qs.delete()
                    messages.success(request, (
                        f"Reset all: {d1} unavailability, {d2} extra slots, {d3} requests, {d4} schedules"
                        + (f" for session {selected_session}" if selected_session else "")
                    ))
                else:
                    messages.error(request, "Invalid action")
                    return redirect(reverse("admin_reset_maintenance"))

                # Audit
                try:
                    TimetableAuditLog.objects.create(
                        actor=request.user,
                        action="admin_reset",
                        details=f"action={action} session={selected_session or 'all'}",
                    )
                except Exception:
                    pass
        except Exception as e:
            messages.error(request, f"Could not perform reset: {e}")
        return redirect(reverse("admin_reset_maintenance") + (f"?session_id={session_id}" if session_id else ""))

    context = {
        "page_title": page_title,
        "sessions": Session.objects.all(),
        "selected_session": selected_session,
        "counts": {
            "unavailability": count_qs(unavail_qs),
            "extra_slots": count_qs(extra_slots_qs),
            "extra_requests": count_qs(extra_requests_qs),
            "extra_schedules": count_qs(extra_schedules_qs),
        },
    }
    return render(request, "hod_template/admin_reset.html", context)


def admin_schedule_extra_class(request):
    page_title = "Schedule Extra Class (Admin)"
    form = AdminExtraClassScheduleForm(request.POST or None)
    recent = ExtraClassSchedule.objects.select_related("staff", "subject", "course").order_by("-start_datetime")[:25]
    context = {
        "page_title": page_title,
        "form": form,
        "recent": recent,
    }

    if request.method == "POST" and form.is_valid():
        sched = form.save(commit=False)
        sched.requires_hod_approval = False
        sched.status = "scheduled"
        try:
            with transaction.atomic():
                sched.full_clean()
                sched.save()
                # Notify the assigned staff
                NotificationStaff.objects.create(
                    staff=sched.staff,
                    message=f"Extra class scheduled: {sched.subject} on {sched.start_datetime}"
                )
                # Broadcast to all staff in the course
                try:
                    course_staff = Staff.objects.filter(course=sched.course).exclude(id=sched.staff_id)
                    msg_staff = f"Extra class scheduled for {sched.course.name}: {sched.subject.name} on {sched.start_datetime}"
                    for s in course_staff:
                        NotificationStaff.objects.create(staff=s, message=msg_staff)
                except Exception:
                    pass
                # Notify students in the course
                try:
                    students = Student.objects.filter(course=sched.course)
                    msg_student = f"Extra class scheduled: {sched.subject.name} on {sched.start_datetime}"
                    for stu in students:
                        NotificationStudent.objects.create(student=stu, message=msg_student)
                except Exception:
                    pass
                TimetableAuditLog.objects.create(
                    actor=request.user,
                    action="schedule_extra",
                    details=f"Admin scheduled {sched.subject} for {sched.staff} on {sched.start_datetime}"
                )
                # Create a TimetableEntry so it appears in staff/student timetables
                try:
                    # Map datetime to weekday and period
                    from datetime import time, timedelta
                    dow_map = {0: "Mon", 1: "Tue", 2: "Wed", 3: "Thu", 4: "Fri", 5: "Sat", 6: "Sun"}
                    weekday = dow_map.get(sched.start_datetime.weekday())
                    period_ranges = [
                        (time(9, 0), time(10, 0)),
                        (time(10, 0), time(11, 0)),
                        (time(11, 0), time(12, 0)),
                        (time(12, 0), time(13, 0)),
                        (time(13, 0), time(14, 0)),
                        (time(14, 0), time(15, 0)),
                    ]
                    st = sched.start_datetime.time()
                    period_number = None
                    for idx, (ps, pe) in enumerate(period_ranges, start=1):
                        if ps <= st < pe:
                            period_number = idx
                            break
                    duration_periods = max(1, int(round(sched.duration_minutes / 60)))
                    if sched.room and weekday in [c[0] for c in TimetableEntry.DAY_CHOICES] and period_number:
                        entry = TimetableEntry(
                            session=sched.session,
                            course=sched.course,
                            subject=sched.subject,
                            staff=sched.staff,
                            room=sched.room,
                            day=weekday,
                            period_number=period_number,
                            is_lab=False,
                            duration_periods=duration_periods,
                        )
                        entry.clean()
                        entry.save()
                    else:
                        messages.info(request, "Timetable not updated: ensure room is set and time falls within 9-15.")
                except Exception:
                    # Non-fatal; schedule remains recorded and visible on extra classes pages
                    pass
                messages.success(request, "Extra class scheduled successfully.")
                return redirect(reverse("admin_schedule_extra_class"))
        except Exception:
            messages.error(request, "Failed to schedule extra class. Please review form errors.")

    return render(request, "hod_template/extra_class_schedule_admin.html", context)


def update_extra_class_status(request, schedule_id: int):
    if request.method != "POST":
        return HttpResponse(status=405)
    action = request.POST.get("action")
    sched = get_object_or_404(ExtraClassSchedule, id=schedule_id)
    valid = {"approve": "approved", "reject": "rejected", "cancel": "cancelled"}
    if action not in valid:
        messages.error(request, "Invalid action")
        return redirect(reverse("extra_classes_dashboard"))
    new_status = valid[action]
    sched.status = new_status
    sched.save()
    # Notify requesting staff
    note = f"Your extra class for {sched.subject} on {sched.start_datetime} is {new_status}."
    NotificationStaff.objects.create(staff=sched.staff, message=note)
    # If scheduled or cancelled, notify course teachers and students
    try:
        if new_status in ["scheduled", "approved"]:
            # Teachers in course
            others = Staff.objects.filter(course=sched.course).exclude(id=sched.staff_id)
            msg_staff = f"Extra class {new_status}: {sched.subject.name} on {sched.start_datetime}"
            for s in others:
                NotificationStaff.objects.create(staff=s, message=msg_staff)
        if new_status == "scheduled":
            students = Student.objects.filter(course=sched.course)
            msg_student = f"Extra class scheduled: {sched.subject.name} on {sched.start_datetime}"
            for stu in students:
                NotificationStudent.objects.create(student=stu, message=msg_student)
        if new_status == "cancelled":
            students = Student.objects.filter(course=sched.course)
            msg_student = f"Extra class cancelled: {sched.subject.name} on {sched.start_datetime}"
            for stu in students:
                NotificationStudent.objects.create(student=stu, message=msg_student)
    except Exception:
        pass
    TimetableAuditLog.objects.create(
        actor=request.user,
        action="extra_schedule_status",
        details=f"{new_status} {sched.subject} by {sched.staff}"
    )
    messages.success(request, f"Extra class {new_status}.")
    # If scheduled, add to weekly timetable
    try:
        if new_status == "scheduled":
            from datetime import time, timedelta
            dow_map = {0: "Mon", 1: "Tue", 2: "Wed", 3: "Thu", 4: "Fri", 5: "Sat", 6: "Sun"}
            weekday = dow_map.get(sched.start_datetime.weekday())
            period_ranges = [
                (time(9, 0), time(10, 0)),
                (time(10, 0), time(11, 0)),
                (time(11, 0), time(12, 0)),
                (time(12, 0), time(13, 0)),
                (time(13, 0), time(14, 0)),
                (time(14, 0), time(15, 0)),
            ]
            st = sched.start_datetime.time()
            period_number = None
            for idx, (ps, pe) in enumerate(period_ranges, start=1):
                if ps <= st < pe:
                    period_number = idx
                    break
            duration_periods = max(1, int(round(sched.duration_minutes / 60)))
            if sched.room and weekday in [c[0] for c in TimetableEntry.DAY_CHOICES] and period_number:
                entry = TimetableEntry(
                    session=sched.session,
                    course=sched.course,
                    subject=sched.subject,
                    staff=sched.staff,
                    room=sched.room,
                    day=weekday,
                    period_number=period_number,
                    is_lab=False,
                    duration_periods=duration_periods,
                )
                entry.clean()
                entry.save()
            else:
                messages.info(request, "Timetable not updated: set a room and a start time within 9-15.")
    except Exception:
        pass
    return redirect(reverse("extra_classes_dashboard"))


def get_admin_attendance(request):
    subject_id = request.POST.get('subject')
    session_id = request.POST.get('session')
    attendance_date_id = request.POST.get('attendance_date_id')
    try:
        subject = get_object_or_404(Subject, id=subject_id)
        session = get_object_or_404(Session, id=session_id)
        attendance = get_object_or_404(
            Attendance, id=attendance_date_id, session=session)
        attendance_reports = AttendanceReport.objects.filter(
            attendance=attendance)
        json_data = []
        for report in attendance_reports:
            data = {
                "status":  str(report.status),
                "name": str(report.student)
            }
            json_data.append(data)
        return JsonResponse(json.dumps(json_data), safe=False)
    except Exception as e:
        return None


def admin_view_profile(request):
    admin = get_object_or_404(Admin, admin=request.user)
    form = AdminForm(request.POST or None, request.FILES or None,
                     instance=admin)
    context = {'form': form,
               'page_title': 'View/Edit Profile'
               }
    if request.method == 'POST':
        try:
            if form.is_valid():
                first_name = form.cleaned_data.get('first_name')
                last_name = form.cleaned_data.get('last_name')
                password = form.cleaned_data.get('password') or None
                passport = request.FILES.get('profile_pic') or None
                custom_user = admin.admin
                if password != None:
                    custom_user.set_password(password)
                if passport != None:
                    fs = default_storage
                    filename = fs.save(passport.name, passport)
                    passport_url = fs.url(filename)
                    custom_user.profile_pic = passport_url
                custom_user.first_name = first_name
                custom_user.last_name = last_name
                custom_user.save()
                messages.success(request, "Profile Updated!")
                return redirect(reverse('admin_view_profile'))
            else:
                messages.error(request, "Invalid Data Provided")
        except Exception as e:
            messages.error(
                request, "Error Occured While Updating Profile " + str(e))
    return render(request, "hod_template/admin_view_profile.html", context)


def admin_notify_staff(request):
    staff = CustomUser.objects.filter(user_type=2)
    context = {
        'page_title': "Send Notifications To Staff",
        'allStaff': staff
    }
    return render(request, "hod_template/staff_notification.html", context)


def admin_notify_student(request):
    student = CustomUser.objects.filter(user_type=3)
    context = {
        'page_title': "Send Notifications To Students",
        'students': student
    }
    return render(request, "hod_template/student_notification.html", context)


def send_student_notification(request):
    id = request.POST.get('id')
    message = request.POST.get('message')
    student = get_object_or_404(Student, admin_id=id)
    try:
        notifications.notify_student(student, message)
        return HttpResponse("True")
    except Exception as e:
        return HttpResponse("False")


def send_staff_notification(request):
    id = request.POST.get('id')
    message = request.POST.get('message')
    staff = get_object_or_404(Staff, admin_id=id)
    try:
        notifications.notify_staff(staff, message)
        return HttpResponse("True")
    except Exception as e:
        return HttpResponse("False")


def delete_staff(request, staff_id):
    staff = get_object_or_404(CustomUser, staff__id=staff_id)
    staff.delete()
    messages.success(request, "Staff deleted successfully!")
    return redirect(reverse('manage_staff'))


def delete_student(request, student_id):
    student = get_object_or_404(CustomUser, student__id=student_id)
    student.delete()
    messages.success(request, "Student deleted successfully!")
    return redirect(reverse('manage_student'))


def delete_course(request, course_id):
    course = get_object_or_404(Course, id=course_id)
    try:
        course.delete()
        messages.success(request, "Course deleted successfully!")
    except Exception:
        messages.error(
            request, "Sorry, some students are assigned to this course already. Kindly change the affected student course and try again")
    return redirect(reverse('manage_course'))


def delete_subject(request, subject_id):
    subject = get_object_or_404(Subject, id=subject_id)
    subject.delete()
    messages.success(request, "Subject deleted successfully!")
    return redirect(reverse('manage_subject'))


def delete_session(request, session_id):
    session = get_object_or_404(Session, id=session_id)
    try:
        session.delete()
        messages.success(request, "Session deleted successfully!")
    except Exception:
        messages.error(
            request, "There are students assigned to this session. Please move them to another session.")
    return redirect(reverse('manage_session'))
