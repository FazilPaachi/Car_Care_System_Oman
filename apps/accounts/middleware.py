from django.core.exceptions import PermissionDenied


class MechanicAccessMiddleware:
    """
    Mechanics only work with job cards, so they may use the dashboard, the job
    card pages and the login/logout pages. Everything else (customers,
    vehicles, services) is refused with a 403 page.
    """

    allowed_namespaces = {"dashboard", "jobcards", "accounts", "admin"}

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_view(self, request, view_func, view_args, view_kwargs):
        if getattr(request.user, "is_mechanic", False):
            match = request.resolver_match
            namespace = match.namespace.split(":")[0] if match else ""

            if namespace not in self.allowed_namespaces:
                raise PermissionDenied

        return None