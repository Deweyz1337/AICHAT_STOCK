from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from companies.models import Company
from .models import Watchlist, ViewHistory, SavedFilter
from .serializers import (
    WatchlistSerializer, WatchlistCreateSerializer,
    ViewHistorySerializer, ViewHistoryCreateSerializer,
    SavedFilterSerializer,
)


class WatchlistView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses={200: WatchlistSerializer(many=True)})
    def get(self, request):
        items = Watchlist.objects.filter(user=request.user).select_related('company')
        return Response(WatchlistSerializer(items, many=True).data)

    @extend_schema(request=WatchlistCreateSerializer, responses={201: WatchlistSerializer})
    def post(self, request):
        serializer = WatchlistCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        company = Company.objects.get(ticker=serializer.validated_data['ticker'])
        obj, created = Watchlist.objects.get_or_create(user=request.user, company=company)

        if not created:
            return Response({'detail': 'Stock already in watchlist.'}, status=status.HTTP_400_BAD_REQUEST)

        return Response(WatchlistSerializer(obj).data, status=status.HTTP_201_CREATED)


class WatchlistDeleteView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses={204: None})
    def delete(self, request, ticker):
        deleted, _ = Watchlist.objects.filter(
            user=request.user, company__ticker=ticker.upper()
        ).delete()

        if not deleted:
            return Response({'detail': 'Not found in watchlist.'}, status=status.HTTP_404_NOT_FOUND)

        return Response(status=status.HTTP_204_NO_CONTENT)


class ViewHistoryView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses={200: ViewHistorySerializer(many=True)})
    def get(self, request):
        items = ViewHistory.objects.filter(user=request.user).select_related('company')[:50]
        return Response(ViewHistorySerializer(items, many=True).data)

    @extend_schema(request=ViewHistoryCreateSerializer, responses={200: ViewHistorySerializer})
    def post(self, request):
        serializer = ViewHistoryCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        company = Company.objects.get(ticker=serializer.validated_data['ticker'])
        obj, created = ViewHistory.objects.get_or_create(
            user=request.user, company=company,
            defaults={'view_count': 1},
        )
        if not created:
            obj.view_count += 1
            obj.save()

        return Response(ViewHistorySerializer(obj).data, status=status.HTTP_200_OK)

    @extend_schema(request=None, responses={200: None})
    def delete(self, request):
        ViewHistory.objects.filter(user=request.user).delete()
        return Response({'message': 'History cleared.'})


class SavedFilterView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses={200: SavedFilterSerializer(many=True)})
    def get(self, request):
        items = SavedFilter.objects.filter(user=request.user)
        return Response(SavedFilterSerializer(items, many=True).data)

    @extend_schema(request=SavedFilterSerializer, responses={201: SavedFilterSerializer})
    def post(self, request):
        serializer = SavedFilterSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save(user=request.user)
        return Response(serializer.data, status=status.HTTP_201_CREATED)


class SavedFilterDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def _get_filter(self, request, pk):
        try:
            return SavedFilter.objects.get(pk=pk, user=request.user)
        except SavedFilter.DoesNotExist:
            return None

    @extend_schema(request=SavedFilterSerializer, responses={200: SavedFilterSerializer})
    def put(self, request, pk):
        obj = self._get_filter(request, pk)
        if not obj:
            return Response({'detail': 'Not found.'}, status=status.HTTP_404_NOT_FOUND)

        serializer = SavedFilterSerializer(obj, data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)

    @extend_schema(responses={204: None})
    def delete(self, request, pk):
        obj = self._get_filter(request, pk)
        if not obj:
            return Response({'detail': 'Not found.'}, status=status.HTTP_404_NOT_FOUND)

        obj.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
