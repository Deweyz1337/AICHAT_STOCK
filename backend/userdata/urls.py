from django.urls import path
from . import views

urlpatterns = [
    path('watchlist/', views.WatchlistView.as_view(), name='watchlist'),
    path('watchlist/<str:ticker>/', views.WatchlistDeleteView.as_view(), name='watchlist-delete'),
    path('history/', views.ViewHistoryView.as_view(), name='view-history'),
    path('saved-filters/', views.SavedFilterView.as_view(), name='saved-filters'),
    path('saved-filters/<int:pk>/', views.SavedFilterDetailView.as_view(), name='saved-filter-detail'),
]
