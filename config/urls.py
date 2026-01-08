from django.contrib import admin
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static
from django.conf.urls.i18n import i18n_patterns

urlpatterns = [
    path('i18n/', include('django.conf.urls.i18n')),  # URL untuk ganti bahasa
]

# Pattern dengan prefix bahasa
urlpatterns += i18n_patterns(
    path('admin/', admin.site.urls),
    path('', include('apps.landing.urls')),
    path('accounts/', include('apps.accounts.urls')),
    path('admin-produksi/', include('apps.admin_produksi.urls')),
    path('operators/', include('apps.operators.urls')),
    path('warehouse/', include('apps.warehouse.urls')),
    path('supervisor/', include('apps.supervisor.urls')),
    path('keuangan/', include('apps.keuangan.urls')),
    path('maintenance/', include('apps.maintenance.urls')),
    path('chat/', include('apps.chat.urls')),
    path('editorial/', include('apps.editorial.urls')),
    prefix_default_language=True,
)

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL,
                          document_root=settings.MEDIA_ROOT)
    urlpatterns += static(settings.STATIC_URL,
                          document_root=settings.STATIC_ROOT)
