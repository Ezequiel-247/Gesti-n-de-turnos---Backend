from django.urls import include, path

urlpatterns = []

urlpatterns += [path("", include("reservas.routes"))]
