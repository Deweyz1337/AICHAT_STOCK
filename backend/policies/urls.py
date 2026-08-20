from django.urls import path
from .views import PolicyListView, PolicyDetailView, PolicyCategoryListView

urlpatterns = [
    path('', PolicyListView.as_view(), name='policy-list'),
    path('categories/', PolicyCategoryListView.as_view(), name='policy-category-list'),
    path('<str:pk>/', PolicyDetailView.as_view(), name='policy-detail'),
]
