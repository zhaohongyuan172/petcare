import uuid

from django.conf import settings
from django.db import models
from django.db.models import F, Q

User = settings.AUTH_USER_MODEL


def order_number():
    return uuid.uuid4().hex


class Profile(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="care_profile")
    openid = models.CharField(max_length=128, unique=True, null=True, blank=True)
    sitter = models.BooleanField("喂养师", default=False)

    def __str__(self):
        return self.user.get_full_name() or self.user.get_username()


class Pet(models.Model):
    owner = models.ForeignKey(User, on_delete=models.CASCADE)
    name = models.CharField(max_length=40)
    species = models.CharField(max_length=30)
    notes = models.CharField(max_length=500, blank=True)

    def __str__(self):
        return self.name


class Address(models.Model):
    owner = models.ForeignKey(User, on_delete=models.CASCADE)
    contact = models.CharField(max_length=40)
    phone = models.CharField(max_length=24)
    area = models.CharField(max_length=60)
    detail = models.CharField(max_length=180)

    def snapshot(self):
        return {name: getattr(self, name) for name in ("contact", "phone", "area", "detail")}


class Service(models.Model):
    name = models.CharField(max_length=80)
    description = models.TextField()
    price = models.PositiveIntegerField("单次价格（分）")
    checklist = models.JSONField(default=list, help_text="例如 [\"添粮\", \"换水\", \"清理猫砂\"]")
    enabled = models.BooleanField(default=True)

    def __str__(self):
        return self.name


class Slot(models.Model):
    service = models.ForeignKey(Service, on_delete=models.PROTECT, related_name="slots")
    area = models.CharField(max_length=60)
    starts = models.DateTimeField()
    ends = models.DateTimeField()
    capacity = models.PositiveIntegerField(default=1)
    reserved = models.PositiveIntegerField(default=0, editable=False)
    enabled = models.BooleanField(default=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(ends__gt=F("starts")), name="slot_end_after_start"),
            models.CheckConstraint(condition=Q(reserved__lte=F("capacity")), name="slot_within_capacity"),
            models.UniqueConstraint(fields=("service", "area", "starts", "ends"), name="unique_service_slot"),
        ]

    def __str__(self):
        return f"{self.service} · {self.area} · {self.starts:%m-%d %H:%M}"


class Product(models.Model):
    name = models.CharField(max_length=100)
    description = models.TextField()
    image_url = models.URLField(blank=True)
    category = models.CharField(max_length=50, blank=True)
    enabled = models.BooleanField(default=True)

    def __str__(self):
        return self.name


class SKU(models.Model):
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="skus")
    label = models.CharField(max_length=100)
    price = models.PositiveIntegerField("单价（分）")
    stock = models.PositiveIntegerField("可售库存")
    enabled = models.BooleanField(default=True)

    def __str__(self):
        return f"{self.product} · {self.label}"


class Banner(models.Model):
    class Placement(models.TextChoices):
        CAROUSEL = "carousel", "轮播"
        AD = "ad", "广告"

    title = models.CharField(max_length=80)
    image_url = models.URLField()
    placement = models.CharField(max_length=12, choices=Placement)
    service = models.ForeignKey(Service, null=True, blank=True, on_delete=models.SET_NULL)
    product = models.ForeignKey(Product, null=True, blank=True, on_delete=models.SET_NULL)
    enabled = models.BooleanField(default=True)
    priority = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [models.CheckConstraint(
            condition=Q(service__isnull=True) | Q(product__isnull=True), name="banner_single_destination"
        )]


class Order(models.Model):
    class Kind(models.TextChoices):
        CARE = "care", "上门喂养"
        SHOP = "shop", "商城"

    class Status(models.TextChoices):
        PENDING = "pending", "待付款"
        PAID = "paid", "已付款"
        SHIPPED = "shipped", "已发货"
        COMPLETE = "complete", "已完成"
        CLOSED = "closed", "已关闭"
        REFUNDED = "refunded", "已退款"

    number = models.CharField(max_length=32, default=order_number, unique=True, editable=False)
    owner = models.ForeignKey(User, on_delete=models.PROTECT)
    kind = models.CharField(max_length=8, choices=Kind)
    status = models.CharField(max_length=12, choices=Status, default=Status.PENDING)
    title = models.CharField(max_length=160)
    total = models.PositiveIntegerField("金额（分）")
    address = models.JSONField()
    pet = models.JSONField(default=dict, blank=True)
    created = models.DateTimeField(auto_now_add=True)
    expires = models.DateTimeField(db_index=True)
    paid_at = models.DateTimeField(null=True, blank=True)
    provider_id = models.CharField(max_length=64, null=True, blank=True, unique=True)
    sku = models.ForeignKey(SKU, null=True, blank=True, on_delete=models.PROTECT)
    quantity = models.PositiveIntegerField(default=0)
    carrier = models.CharField(max_length=60, blank=True)
    tracking = models.CharField(max_length=80, blank=True)
    request_key = models.UUIDField()
    request_fingerprint = models.CharField(max_length=64)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["owner", "request_key"], name="unique_checkout_request")]

    def __str__(self):
        return f"{self.number} · {self.title}"


class Visit(models.Model):
    class Status(models.TextChoices):
        WAITING = "waiting", "待派单"
        OFFERED = "offered", "待接单"
        ACCEPTED = "accepted", "已接单"
        STARTED = "started", "服务中"
        ISSUE = "issue", "异常待处理"
        DONE = "done", "已完成"
        CANCELLED = "cancelled", "已取消"

    order = models.ForeignKey(Order, on_delete=models.PROTECT, related_name="visits")
    slot = models.ForeignKey(Slot, on_delete=models.PROTECT)
    starts = models.DateTimeField(db_index=True)
    ends = models.DateTimeField()
    cost = models.PositiveIntegerField()
    checklist = models.JSONField(default=list)
    sitter = models.ForeignKey(User, null=True, blank=True, on_delete=models.PROTECT, related_name="visits")
    status = models.CharField(max_length=12, choices=Status, default=Status.WAITING)
    offer_until = models.DateTimeField(null=True, blank=True, db_index=True)
    arrived_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f"{self.order.number} · #{self.pk}"


class VisitLog(models.Model):
    visit = models.ForeignKey(Visit, on_delete=models.PROTECT, related_name="logs")
    actor = models.ForeignKey(User, on_delete=models.PROTECT, null=True)
    event = models.CharField(max_length=24)
    note = models.CharField(max_length=1000, blank=True)
    checklist = models.JSONField(default=list, blank=True)
    photo_key = models.CharField(max_length=160, blank=True)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("id",)


class Refund(models.Model):
    class Status(models.TextChoices):
        REQUESTED = "requested", "待审核"
        SUBMITTED = "submitted", "退款处理中"
        SUCCESS = "success", "退款成功"
        REJECTED = "rejected", "已驳回"
        FAILED = "failed", "退款失败"

    number = models.CharField(max_length=32, default=order_number, unique=True, editable=False)
    order = models.ForeignKey(Order, on_delete=models.PROTECT, related_name="refunds")
    visit = models.ForeignKey(Visit, null=True, blank=True, on_delete=models.PROTECT)
    amount = models.PositiveIntegerField()
    reason = models.CharField(max_length=240)
    status = models.CharField(max_length=12, choices=Status, default=Status.REQUESTED)
    created = models.DateTimeField(auto_now_add=True)
    restock = models.BooleanField(default=False)
    decision_note = models.CharField(max_length=240, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["visit"], condition=Q(
                status__in=["requested", "submitted", "success"], visit__isnull=False
            ), name="one_active_visit_refund"),
            models.UniqueConstraint(fields=["order"], condition=Q(
                status__in=["requested", "submitted", "success"], visit__isnull=True
            ), name="one_active_order_refund"),
        ]


class Review(models.Model):
    order = models.OneToOneField(Order, on_delete=models.PROTECT, related_name="review")
    rating = models.PositiveSmallIntegerField()
    comment = models.CharField(max_length=500, blank=True)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(rating__gte=1, rating__lte=5), name="valid_rating")]


class Ticket(models.Model):
    class Status(models.TextChoices):
        OPEN = "open", "待处理"
        WORKING = "working", "处理中"
        DONE = "done", "已处理"

    order = models.ForeignKey(Order, on_delete=models.PROTECT, related_name="tickets")
    subject = models.CharField(max_length=100)
    description = models.CharField(max_length=1000)
    status = models.CharField(max_length=12, choices=Status, default=Status.OPEN)
    resolution = models.CharField(max_length=1000, blank=True)
    created = models.DateTimeField(auto_now_add=True)
    updated = models.DateTimeField(auto_now=True)


class Audit(models.Model):
    order = models.ForeignKey(Order, on_delete=models.PROTECT, related_name="audits")
    actor = models.ForeignKey(User, on_delete=models.PROTECT, null=True)
    event = models.CharField(max_length=50)
    data = models.JSONField(default=dict)
    created = models.DateTimeField(auto_now_add=True)
