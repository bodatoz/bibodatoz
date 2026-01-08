# apps/accounts/urls.py
from django.urls import path
from . import views

app_name = 'accounts'

urlpatterns = [
    # Admin Produksi
    path('login/admin-produksi/', views.login_admin_produksi,
         name='login_admin_produksi'),
    # Operator Mesin
    path('login/operators/', views.login_operators,
         name='login_operators'),
    # Warehouse Admin
    path('login/warehouse-admin/', views.login_warehouse_admin,
         name='login_warehouse_admin'),
    # Supervisor
    path('login/supervisor/', views.login_supervisor,
         name='login_supervisor'),
    # Admin Keuangan
    path('login/keuangan/', views.login_keuangan,
         name='login_keuangan'),
    # Maintenance
    path('login/maintenance/', views.login_maintenance,
         name='login_maintenance'),
    path('login/editorial/', views.login_editorial, name='login_editorial'),
    # Logout
    path('logout/', views.logout_view, name='logout'),
]
