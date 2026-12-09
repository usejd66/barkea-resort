from django.conf import settings
from django.contrib import admin
from django.templatetags.static import static
from django.urls import include, path, re_path
from django.views.generic.base import RedirectView
from django.views.static import serve

from resort import views as resort_views

urlpatterns = [
    # Adresa e admin-it mund të ndryshohet me DJANGO_ADMIN_URL, që të mos jetë e parashikueshme.
    path(settings.ADMIN_URL, admin.site.urls),
    path('', include('resort.urls')),
    # Disa shfletues e kërkojnë /favicon.ico direkt, edhe pa <link rel="icon">.
    path('favicon.ico', RedirectView.as_view(url=static('favicon.svg'), permanent=True)),
]

# Shërben skedarët e ngarkuar (media) në zhvillim, ose kur hosti nuk mund t'i shërbejë vetë.
if settings.SERVE_MEDIA:
    media_prefix = settings.MEDIA_URL.lstrip('/')
    urlpatterns += [
        re_path(rf'^{media_prefix}(?P<path>.*)$', serve, {'document_root': settings.MEDIA_ROOT}),
    ]

# Parapamje e faqeve të gabimeve (/preview-errors/404/ etj.), vetëm gjatë zhvillimit.
if settings.DEBUG:
    urlpatterns += [
        path('preview-errors/<str:code>/', resort_views.error_preview_view, name='error_preview'),
    ]
