from rest_framework.views import exception_handler
from rest_framework.response import Response
from rest_framework import status


def custom_exception_handler(exc, context):
    """
    Custom exception handler for consistent error responses
    """
    # Call REST framework's default exception handler first
    response = exception_handler(exc, context)
    
    if response is not None:
        # Standardize error response format
        error_data = {
            'error': {
                'code': exc.__class__.__name__,
                'message': str(exc),
                'details': response.data if isinstance(response.data, dict) else {'detail': response.data}
            }
        }
        response.data = error_data
    
    return response


class ServiceUnavailableError(Exception):
    """Raised when external service is unavailable"""
    pass


class DataValidationError(Exception):
    """Raised when data validation fails"""
    pass
