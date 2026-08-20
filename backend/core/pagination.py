from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response


class StandardResultsSetPagination(PageNumberPagination):
    """
    Standard pagination for list views
    """
    page_size = 20
    page_size_query_param = 'page_size'
    max_page_size = 20000
    
    def get_paginated_response(self, data):
        return Response({
            'count': self.page.paginator.count,
            'next': self.get_next_link(),
            'previous': self.get_previous_link(),
            'total_pages': self.page.paginator.num_pages,
            'current_page': self.page.number,
            'results': data
        })


class LargePagination(PageNumberPagination):
    """
    Large pagination for candles (up to 500 records)
    """
    page_size = 100
    page_size_query_param = 'page_size'
    max_page_size = 500
