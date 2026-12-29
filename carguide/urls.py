from django.conf import settings
from django.contrib import admin
from django.urls import include, path, re_path
from django.views.static import serve

urlpatterns = [
    path('admin/', admin.site.urls),
    path('api/v1/auth/', include('carguide.auth_urls')),
    path('api/v1/brands/', include('portfolio.urls_brands')),
    path('api/v1/vehicles/', include('portfolio.urls_vehicles')),
    path('api/v1/blog/', include('blog.urls')),
    path('api/v1/calculator/', include('calculator.urls')),
    path('api/v1/admin/leads/', include('leads.urls')),
    path('api/v1/admin/vehicles/', include('portfolio.urls_admin_vehicles')),
    path('api/v1/reels/', include('portfolio.urls_reels')),
]

urlpatterns += [
    re_path(r'^media/(?P<path>.*)$', serve, {'document_root': settings.MEDIA_ROOT}),
]
