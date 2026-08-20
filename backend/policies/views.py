from django.utils.decorators import method_decorator
from django.views.decorators.cache import cache_page
from rest_framework.generics import ListAPIView, RetrieveAPIView
from rest_framework.permissions import AllowAny

from .models import PolicyCategory, Policy
from .serializers import PolicyCategorySerializer, PolicySerializer


class PolicyListView(ListAPIView):
    """GET /api/v1/policies/ — published policies only, no pagination, cached 1h."""
    queryset = Policy.objects.filter(is_published=True).select_related('category')
    serializer_class = PolicySerializer
    permission_classes = [AllowAny]
    pagination_class = None  # 46 records, no need to paginate

    @method_decorator(cache_page(3600, key_prefix='policies'))
    def list(self, request, *args, **kwargs):
        return super().list(request, *args, **kwargs)


class PolicyDetailView(RetrieveAPIView):
    """GET /api/v1/policies/{id}/ — single published policy detail, cached 1h."""
    queryset = Policy.objects.filter(is_published=True).select_related('category')
    serializer_class = PolicySerializer
    permission_classes = [AllowAny]

    @method_decorator(cache_page(3600, key_prefix='policies'))
    def retrieve(self, request, *args, **kwargs):
        return super().retrieve(request, *args, **kwargs)


class PolicyCategoryListView(ListAPIView):
    """GET /api/v1/policies/categories/ — all categories, cached 6h."""
    queryset = PolicyCategory.objects.all()
    serializer_class = PolicyCategorySerializer
    permission_classes = [AllowAny]
    pagination_class = None

    @method_decorator(cache_page(21600, key_prefix='policy_categories'))
    def list(self, request, *args, **kwargs):
        return super().list(request, *args, **kwargs)
