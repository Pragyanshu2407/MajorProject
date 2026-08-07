from django.utils.deprecation import MiddlewareMixin
from django.urls import reverse
from django.shortcuts import redirect


class LoginCheckMiddleWare(MiddlewareMixin):
    def process_view(self, request, view_func, view_args, view_kwargs):
        modulename = view_func.__module__
        # The REST API (/api/...) authenticates via JWT, not the session
        # cookie this middleware checks -- request.user is always
        # AnonymousUser here for API calls (DRF's JWTAuthentication only
        # runs later, inside the view itself), so without this exemption
        # every unauthenticated-by-session API request would get redirected
        # to the login page instead of DRF returning a proper 401/403 JSON
        # response. A mobile client has no session cookie to begin with.
        # Checked by path, not view module, since the token endpoints
        # (rest_framework_simplejwt.views.TokenObtainPairView etc.) need the
        # same exemption but live outside main_app.api.
        if request.path.startswith('/api/'):
            return None
        user = request.user # Who is the current user ?
        if user.is_authenticated:
            if user.user_type == '1': # Is it the HOD/Admin
                if modulename == 'main_app.student_views':
                    return redirect(reverse('admin_home'))
            elif user.user_type == '2': #  Staff :-/ ?
                if modulename == 'main_app.student_views' or modulename == 'main_app.hod_views':
                    return redirect(reverse('staff_home'))
            elif user.user_type == '3': # ... or Student ?
                if modulename == 'main_app.hod_views' or modulename == 'main_app.staff_views':
                    return redirect(reverse('student_home'))
            else: # None of the aforementioned ? Please take the user to login page
                return redirect(reverse('login_page'))
        else:
            if request.path == reverse('login_page') or modulename == 'django.contrib.auth.views' or request.path == reverse('user_login'): # If the path is login or has anything to do with authentication, pass
                pass
            else:
                return redirect(reverse('login_page'))
