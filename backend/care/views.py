import json
import logging
from datetime import date, datetime, time, timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db.models import F, Prefetch, Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.extensions import OpenApiAuthenticationExtension
from drf_spectacular.utils import extend_schema
from rest_framework import generics, status, viewsets
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from . import auth, domain, payments, serializers as s, storage
from .models import Address, Banner, Order, Pet, Product, Profile, Service, SKU, Slot, Ticket, Visit, VisitLog

logger = logging.getLogger(__name__)


class SessionTokenScheme(OpenApiAuthenticationExtension):
    target_class = "care.auth.SessionTokenAuthentication"
    name = "tokenAuth"

    def get_security_definition(self, auto_schema):
        return {"type": "apiKey", "in": "header", "name": "Authorization", "description": "Token <token>"}


def serialize(cls, value, request, *, many=False):
    return cls(value, context={"request": request}, many=many).data


def validate(cls, request, data=None):
    serializer = cls(data=request.data if data is None else data)
    serializer.is_valid(raise_exception=True)
    return serializer.validated_data


def active_sitter(user):
    if not Profile.objects.filter(user=user, sitter=True).exists():
        raise PermissionDenied("该账号还未开通喂养师权限。")


def get_order(request, number):
    return get_object_or_404(Order, owner=request.user, number=number)


def order_data(order, request):
    obj = Order.objects.select_related("review").prefetch_related(
        "refunds", Prefetch("visits", queryset=Visit.objects.order_by("starts").prefetch_related("logs")),
    ).get(pk=order.pk)
    return serialize(s.OrderData, obj, request)


class Login(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "login"

    @extend_schema(request=s.LoginInput, responses=s.SessionOutput)
    def post(self, request):
        data = validate(s.LoginInput, request)
        if "demo_role" in data:
            if not settings.DEBUG or settings.PAYMENT_MODE != "demo":
                raise PermissionDenied()
            username = "demo_sitter" if data["demo_role"] == "sitter" else "demo_customer"
            user = get_object_or_404(get_user_model(), username=username, is_active=True, is_staff=False)
        elif data.get("code") and settings.WX_APP_ID and settings.WX_APP_SECRET:
            user = auth.wechat_user(data["code"])
        else:
            raise ValidationError("缺少微信登录参数。")
        token = auth.issue_token(user)
        return Response({
            "token": token.key, "name": user.get_full_name() or user.get_username(),
            "sitter": Profile.objects.filter(user=user, sitter=True).exists(),
        })


class Logout(APIView):
    @extend_schema(request=None, responses={204: None})
    def post(self, request):
        request.auth.delete()
        return Response(status=204)


class OwnedViewSet(viewsets.ModelViewSet):
    http_method_names = ["get", "post", "put", "patch", "delete", "head", "options"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return self.serializer_class.Meta.model.objects.none()
        return self.serializer_class.Meta.model.objects.filter(owner=self.request.user).order_by("-id")

    def perform_create(self, serializer):
        serializer.save(owner=self.request.user)


class Pets(OwnedViewSet):
    serializer_class = s.PetData


class Addresses(OwnedViewSet):
    serializer_class = s.AddressData


class Services(viewsets.ReadOnlyModelViewSet):
    serializer_class = s.ServiceData
    permission_classes = [AllowAny]
    queryset = Service.objects.filter(enabled=True).order_by("id")

    def get_queryset(self):
        keyword = self.request.query_params.get("q", "").strip()[:80]
        return self.queryset.filter(Q(name__icontains=keyword) | Q(description__icontains=keyword))


class Slots(generics.ListAPIView):
    serializer_class = s.SlotData
    permission_classes = [AllowAny]

    def get_queryset(self):
        now = timezone.now()
        qs = Slot.objects.filter(
            service__enabled=True, enabled=True, starts__gt=now + timedelta(minutes=20),
            starts__lte=now + timedelta(days=90), reserved__lt=F("capacity"),
        ).order_by("starts", "id")
        service = self.request.query_params.get("service", "")
        area = self.request.query_params.get("area", "")[:60]
        if len(service) <= 19 and service.isdecimal() and 0 < int(service) < 2**63:
            qs = qs.filter(service_id=int(service))
        elif service:
            return qs.none()
        return (qs.filter(area=area) if area else qs)[:100]


class Products(viewsets.ReadOnlyModelViewSet):
    serializer_class = s.ProductData
    permission_classes = [AllowAny]
    queryset = Product.objects.filter(enabled=True).order_by("id")

    def get_queryset(self):
        keyword = self.request.query_params.get("q", "").strip()[:80]
        return self.queryset.filter(
            Q(name__icontains=keyword) | Q(category__icontains=keyword) | Q(description__icontains=keyword),
        ).prefetch_related(Prefetch("skus", queryset=SKU.objects.filter(enabled=True), to_attr="available_skus"))


class Banners(generics.ListAPIView):
    serializer_class = s.BannerData
    permission_classes = [AllowAny]
    queryset = Banner.objects.filter(enabled=True).filter(
        Q(service__isnull=True) | Q(service__enabled=True),
        Q(product__isnull=True) | Q(product__enabled=True),
    ).order_by("-priority", "id")[:20]


class Quote(APIView):
    @extend_schema(request=s.CheckoutSelection, responses=s.QuoteOutput)
    def post(self, request):
        _, _, total = domain.selection(request.user, validate(s.CheckoutSelection, request))
        return Response({"total": total})


class Orders(APIView):
    @extend_schema(operation_id="orders_list", responses=s.OrderPage)
    def get(self, request):
        qs = Order.objects.filter(owner=request.user)
        kind = request.query_params.get("kind")
        if kind:
            qs = qs.filter(kind=kind)
        before = request.query_params.get("before_id", "")
        if len(before) <= 19 and before.isdecimal() and 0 < int(before) < 2**63:
            qs = qs.filter(id__lt=int(before))
        items = list(qs.order_by("-id")[:51])
        return Response({
            "results": serialize(s.OrderSummary, items[:50], request, many=True),
            "next_cursor": str(items[49].pk) if len(items) > 50 else "",
        })

    @extend_schema(request=s.CheckoutInput, responses={201: s.OrderData})
    def post(self, request):
        order = domain.checkout(request.user, validate(s.CheckoutInput, request))
        return Response(order_data(order, request), status=status.HTTP_201_CREATED)


class OrderDetail(APIView):
    @extend_schema(responses=s.OrderData)
    def get(self, request, number):
        return Response(order_data(get_order(request, number), request))


class Pay(APIView):
    @extend_schema(request=None, responses=s.PaymentOutput)
    def post(self, request, number):
        order = get_order(request, number)
        return Response(payments.begin(order.pk, request.user))


class OrderStatus(APIView):
    @extend_schema(request=None, responses=s.OrderData)
    def post(self, request, number):
        order = get_order(request, number)
        payments.sync_order(order.pk, actor=request.user)
        return Response(order_data(order, request))


class Cancel(APIView):
    @extend_schema(request=None, responses=s.OrderData)
    def post(self, request, number):
        order = get_order(request, number)
        if order.status not in {Order.Status.PENDING, Order.Status.CLOSED}:
            raise domain.Conflict("订单已付款，请申请退款。")
        payments.sync_order(order.pk, close=True, actor=request.user)
        return Response(order_data(order, request))


class Receive(APIView):
    @extend_schema(request=None, responses=s.OrderData)
    def post(self, request, number):
        order = get_order(request, number)
        domain.receive(order.pk, request.user)
        return Response(order_data(order, request))


class Refunds(APIView):
    @extend_schema(request=s.RefundInput, responses={201: s.RefundData})
    def post(self, request, number):
        order = get_order(request, number)
        data = validate(s.RefundInput, request)
        refund = domain.request_refund(order.pk, request.user, data["reason"], data.get("visit"))
        return Response(serialize(s.RefundData, refund, request), status=201)


class Reviews(APIView):
    @extend_schema(request=s.ReviewData, responses={201: s.ReviewData})
    def post(self, request, number):
        order = get_order(request, number)
        result = domain.review(order.pk, request.user, **validate(s.ReviewData, request))
        return Response(serialize(s.ReviewData, result, request), status=201)


class Tickets(APIView):
    @extend_schema(responses=s.TicketData(many=True))
    def get(self, request, number):
        order = get_order(request, number)
        tickets = order.tickets.select_related("order").order_by("-created")
        return Response(serialize(s.TicketData, tickets, request, many=True))

    @extend_schema(request=s.TicketInput, responses={201: s.TicketData})
    def post(self, request, number):
        order = get_order(request, number)
        result = Ticket.objects.create(order=order, **validate(s.TicketInput, request))
        return Response(serialize(s.TicketData, result, request), status=201)


class SitterTasks(APIView):
    @extend_schema(responses=s.SitterVisitData(many=True))
    def get(self, request):
        active_sitter(request.user)
        tasks = Visit.objects.filter(sitter=request.user).select_related("order").prefetch_related("logs", "order__refunds")
        task_status = request.query_params.get("status")
        keyword = request.query_params.get("q", "")[:80]
        day = request.query_params.get("date", "")
        if task_status:
            tasks = tasks.filter(status=task_status)
        if keyword:
            tasks = tasks.filter(order__number__icontains=keyword)
        if day:
            try:
                tasks = tasks.filter(starts__date=date.fromisoformat(day))
            except ValueError as exc:
                raise ValidationError("日期应为 YYYY-MM-DD。") from exc
        return Response(serialize(s.SitterVisitData, tasks.order_by("-starts")[:100], request, many=True))


class SitterTask(APIView):
    parser_classes = [JSONParser, MultiPartParser, FormParser]

    def get_task(self, user, pk):
        active_sitter(user)
        return get_object_or_404(
            Visit.objects.select_related("order").prefetch_related("logs", "order__refunds"), sitter=user, pk=pk,
        )

    @extend_schema(responses=s.SitterVisitData)
    def get(self, request, pk):
        return Response(serialize(s.SitterVisitData, self.get_task(request.user, pk), request))

    @extend_schema(request=s.VisitAction, responses={200: s.SitterVisitData, 204: None})
    def post(self, request, pk):
        task = self.get_task(request.user, pk)
        raw = request.data
        if (request.content_type or "").startswith("multipart/"):
            raw = {key: request.data[key] for key in request.data}
            try:
                raw["checklist"] = json.loads(raw.get("checklist", "[]"))
            except (ValueError, TypeError) as exc:
                raise ValidationError("服务清单格式有误。") from exc
        data = validate(s.VisitAction, request, raw)
        photo = data.pop("photo", None)
        if photo and (data["action"] != "finish" or task.status != Visit.Status.STARTED):
            raise ValidationError("只有服务中任务提交完工时可以上传照片。")
        key = storage.upload_photo(photo) if photo else ""
        try:
            visit = domain.transition_visit(pk, request.user, **data, photo_key=key)
        except Exception:
            if key:
                try:
                    storage.delete_photo(key)
                except Exception:
                    logger.exception("Failed to delete unreferenced visit photo")
            raise
        if visit.sitter_id is None:
            return Response(status=204)
        return Response(serialize(s.SitterVisitData, self.get_task(request.user, pk), request))


class Metrics(APIView):
    @extend_schema(responses=s.MetricsOutput)
    def get(self, request):
        active_sitter(request.user)
        today = timezone.localdate()
        try:
            first = date.fromisoformat(request.query_params.get("from", (today - timedelta(days=29)).isoformat()))
            last = date.fromisoformat(request.query_params.get("to", today.isoformat()))
            if not 0 <= (last - first).days <= 365:
                raise ValueError
            start = timezone.make_aware(datetime.combine(first, time.min))
            stop = timezone.make_aware(datetime.combine(last + timedelta(days=1), time.min))
        except (ValueError, OverflowError) as exc:
            raise ValidationError("请选择不超过 366 天的有效日期范围。") from exc
        logs = VisitLog.objects.filter(actor=request.user, visit__starts__gte=start, visit__starts__lt=stop)
        accepted = logs.filter(event="accept").values("visit_id").distinct().count()
        started = logs.filter(event="arrive")
        arrivals = started.values("visit_id").distinct().count()
        punctual = started.filter(created__lte=F("visit__starts") + timedelta(minutes=5)).values("visit_id").distinct().count()
        completed = logs.filter(event="finish").values("visit_id").distinct().count()
        issues = logs.filter(event="issue").values("visit_id").distinct().count()
        issue_base = logs.filter(event__in=["accept", "issue"]).values("visit_id").distinct().count()
        return Response({
            "accepted": accepted, "completed": completed, "punctual": punctual, "arrivals": arrivals,
            "issues": issues, "issue_base": issue_base, "punctual_rate": round(punctual / arrivals, 4) if arrivals else None,
            "issue_rate": round(issues / issue_base, 4) if issue_base else None,
        })


class WeChatNotify(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    topic = "payment"

    @extend_schema(exclude=True)
    def post(self, request):
        if settings.PAYMENT_MODE != "wechat":
            raise NotFound()
        event, result = payments.WeChatPay().decode_notification(request.headers, request.body)
        if self.topic == "payment" and event == "TRANSACTION.SUCCESS":
            payments.apply_payment(result)
        elif self.topic == "refund" and event in {"REFUND.SUCCESS", "REFUND.ABNORMAL", "REFUND.CLOSED"}:
            payments.apply_refund(result)
        else:
            raise ValidationError("通知事件类型不匹配。")
        return Response(status=204)
