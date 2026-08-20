from django.core.exceptions import ObjectDoesNotExist
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from aiagents.entitlements import serialize_access_for_guest, serialize_access_for_user
from aiagents.constants import DISCLAIMER_VERSION
from aiagents.disclaimer_services import (
    has_current_disclaimer_acceptance,
    record_disclaimer_acceptance,
)
from aiagents.identity import resolve_ai_identity
from aiagents.models import AnalysisResult, AnalysisRun
from aiagents.quotas import AiQuotaError
from aiagents.serializers import (
    AnalysisComparisonSerializer,
    AnalysisCreateSerializer,
    AnalysisEventSerializer,
    AnalysisResultSerializer,
    AnalysisRunSerializer,
)
from aiagents.services import (
    create_analysis_run,
    get_owned_run,
)


class AnalysisListCreateView(APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        identity = resolve_ai_identity(request)
        qs = AnalysisRun.objects.filter(tenant_key=identity.tenant_key)
        if identity.user is not None:
            qs = qs.filter(user=identity.user)
        else:
            qs = qs.filter(user__isnull=True)
        ticker = request.query_params.get("ticker")
        if ticker:
            qs = qs.filter(ticker=ticker.strip().upper())
        return Response(AnalysisRunSerializer(qs[:20], many=True).data)

    def post(self, request):
        identity = resolve_ai_identity(request)
        if not has_current_disclaimer_acceptance(identity):
            return Response(
                {"error": {"code": "DISCLAIMER_REQUIRED", "message": "AI risk disclaimer acceptance is required."}},
                status=status.HTTP_403_FORBIDDEN,
            )
        serializer = AnalysisCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            run = create_analysis_run(identity, serializer.validated_data)
        except PermissionError:
            return Response(
                {"error": {"code": "MODEL_PROFILE_FORBIDDEN", "message": "Requested AI model profile is not allowed."}},
                status=status.HTTP_403_FORBIDDEN,
            )
        except AiQuotaError as exc:
            return Response(
                {"error": {"code": exc.code, "message": exc.message, "details": exc.details}},
                status=status.HTTP_429_TOO_MANY_REQUESTS,
            )
        return Response(AnalysisRunSerializer(run).data, status=status.HTTP_202_ACCEPTED)


class AnalysisDetailView(APIView):
    permission_classes = [AllowAny]

    def get(self, request, run_id):
        return Response(AnalysisRunSerializer(get_owned_run(resolve_ai_identity(request), run_id)).data)


class AnalysisEventsView(APIView):
    permission_classes = [AllowAny]

    def get(self, request, run_id):
        run = get_owned_run(resolve_ai_identity(request), run_id)
        return Response(AnalysisEventSerializer(run.events.all(), many=True).data)


class AnalysisResultView(APIView):
    permission_classes = [AllowAny]

    def get(self, request, run_id):
        """Return final or partial results.

        Completed runs always return the full result.
        Running/failed/cancelled runs return partial ``report_sections`` when
        the worker has already persisted intermediate analyst output (approach A).
        """
        run = get_owned_run(resolve_ai_identity(request), run_id)
        try:
            result = run.result
        except ObjectDoesNotExist:
            return Response(
                {"error": {"code": "RESULT_NOT_READY", "message": "Analysis result is not ready."}},
                status=status.HTTP_409_CONFLICT,
            )
        # Allow partial results for in-progress and failed runs that saved sections.
        if run.status != AnalysisRun.Status.COMPLETED:
            sections = result.report_sections or {}
            if not any(isinstance(v, str) and v.strip() for v in sections.values()):
                return Response(
                    {"error": {"code": "RESULT_NOT_READY", "message": "Analysis result is not ready."}},
                    status=status.HTTP_409_CONFLICT,
                )
        data = AnalysisResultSerializer(result).data
        data["is_partial"] = run.status != AnalysisRun.Status.COMPLETED
        data["run_status"] = run.status
        return Response(data)


class AnalysisCompareView(APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        identity = resolve_ai_identity(request)
        ticker = (request.query_params.get("ticker") or "").strip().upper()
        try:
            limit = min(max(int(request.query_params.get("limit") or 5), 1), 10)
        except ValueError:
            limit = 5
        qs = AnalysisResult.objects.select_related("analysis_run").filter(
            analysis_run__tenant_key=identity.tenant_key,
            analysis_run__ticker=ticker,
            analysis_run__status=AnalysisRun.Status.COMPLETED,
        )
        if identity.user is not None:
            qs = qs.filter(analysis_run__user=identity.user)
        else:
            qs = qs.filter(analysis_run__user__isnull=True)
        qs = qs.order_by("-analysis_run__analysis_date", "-created_at")[:limit]
        return Response(AnalysisComparisonSerializer(qs, many=True).data)


class DisclaimerView(APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        identity = resolve_ai_identity(request)
        return Response(
            {
                "version": DISCLAIMER_VERSION,
                "accepted": has_current_disclaimer_acceptance(identity),
            }
        )


class DisclaimerAcceptView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        record_disclaimer_acceptance(resolve_ai_identity(request))
        return Response({"version": DISCLAIMER_VERSION, "accepted": True})


class AiCapabilitiesView(APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        identity = resolve_ai_identity(request)
        access = serialize_access_for_user(identity.user) if identity.user is not None else serialize_access_for_guest()
        return Response(
            {
                "authenticated": identity.is_authenticated,
                "tenant_key_type": "user" if identity.is_authenticated else "guest",
                "model_access": access,
            }
        )
