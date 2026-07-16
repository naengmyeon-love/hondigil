from django.conf import settings
from django.http import FileResponse, Http404
from django.views.decorators.csrf import ensure_csrf_cookie


@ensure_csrf_cookie
def home(request):
    """Serve the existing standalone front end without rewriting the source file."""
    index_path = settings.BASE_DIR / "index.html"
    if not index_path.is_file():
        raise Http404("index.html을 찾을 수 없습니다.")
    return FileResponse(index_path.open("rb"), content_type="text/html; charset=utf-8")
