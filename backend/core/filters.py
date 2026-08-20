"""
Custom ordering filter with nulls_last support to handle NULL values properly.
NULL values will be pushed to the end of sorted results instead of the beginning.
"""
from rest_framework import filters
from django.db.models import F


class NullsLastOrderingFilter(filters.OrderingFilter):
    """
    Custom ordering filter that pushes NULL values to the end of results.
    Works for both ascending and descending order.
    """
    
    def filter_queryset(self, request, queryset, view):
        ordering = self.get_ordering(request, queryset, view)
        
        if ordering:
            # Build ordering with nulls_last
            order_expressions = []
            for field in ordering:
                # Check if descending (starts with -)
                if field.startswith('-'):
                    field_name = field[1:]
                    order_expressions.append(F(field_name).desc(nulls_last=True))
                else:
                    order_expressions.append(F(field).asc(nulls_last=True))
            
            return queryset.order_by(*order_expressions)
        
        return queryset
