from django.urls import path
from . import views

urlpatterns = [
    path("", views.home, name="home"),
    path("poojas/", views.poojas, name="poojas"),
    path("nagapanchami/", views.nagapanchami, name="nagapanchami"),
    path("individual/", views.individual, name="individual"),
    path("family/", views.family, name="family"),
    path(
        "payment/<uuid:booking_id>/",
        views.payment,
        name="payment"
    ),
    path(
        "success/<uuid:booking_id>/",
        views.success,
        name="success"
    ),
]