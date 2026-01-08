# apps/landing/urls.py
from django.urls import path
from . import views

app_name = 'landing'

urlpatterns = [
    # Main pages
    path('', views.home, name='home'),
    path('solutions/', views.solutions, name='solutions'),
    path('workflow/', views.workflow, name='workflow'),
    path('finance/', views.finance, name='finance'),
    path('contact/', views.contact, name='contact'),

    # Portal login (existing)
    path('portal/', views.login_portal, name='login_portal'),
]
