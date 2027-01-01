from rest_framework.authentication import SessionAuthentication


class SessionAuth(SessionAuthentication):
    """HttpOnly session cookie + CSRF token. Returns 401 (not 403) when signed out."""

    def authenticate_header(self, request):
        return "Session"
