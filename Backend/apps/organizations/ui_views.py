"""Serve the Flutter Web Glassmorphism Admin UI without custom HTML/CSS templates."""
from pathlib import Path

from django.conf import settings
from django.http import FileResponse, Http404, HttpResponse
from django.views import View
from django.views.static import serve

FLUTTER_WEB_DIR = Path(settings.BASE_DIR) / "admin_flutter" / "build" / "web"


class FlutterAdminAppView(View):
    """Serve the compiled Flutter Web `index.html` entrypoint."""

    def get(self, request, *args, **kwargs):
        index_file = FLUTTER_WEB_DIR / "index.html"
        if not index_file.exists():
            return HttpResponse(
                "Flutter Web build not found. Run `flutter build web --release --base-href /` inside `Backend/admin_flutter/`.",
                status=503,
                content_type="text/plain",
            )
        return FileResponse(index_file.open("rb"), content_type="text/html")


class FlutterWebAssetView(View):
    """Serve compiled Flutter Web bundle assets (`main.dart.js`, `assets/`, `canvaskit/`, etc.)."""

    def get(self, request, asset_path: str):
        if not FLUTTER_WEB_DIR.exists():
            raise Http404("Flutter Web bundle missing.")
        return serve(request, asset_path, document_root=str(FLUTTER_WEB_DIR))
