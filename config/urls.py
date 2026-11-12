from django.contrib import admin
from django.urls import path
from django.views.generic import TemplateView

from dss.api import api

urlpatterns = [
    path("", TemplateView.as_view(template_name="dss/index.html"), name="home"),
    path("api/", api.urls),
    path("admin/", admin.site.urls),
]
