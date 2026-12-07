from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from .models import Address, Banner, Order, Pet, Product, Refund, Review, Service, SKU, Slot, Ticket, Visit, VisitLog
from .storage import photo_url


class LoginInput(serializers.Serializer):
    code = serializers.CharField(required=False, max_length=200)
    demo_role = serializers.ChoiceField(required=False, choices=["user", "sitter"])


class SessionOutput(serializers.Serializer):
    token = serializers.CharField()
    name = serializers.CharField()
    sitter = serializers.BooleanField()


class PetData(serializers.ModelSerializer):
    class Meta:
        model = Pet
        fields = ["id", "name", "species", "notes"]


class AddressData(serializers.ModelSerializer):
    class Meta:
        model = Address
        fields = ["id", "contact", "phone", "area", "detail"]


class ServiceData(serializers.ModelSerializer):
    class Meta:
        model = Service
        fields = ["id", "name", "description", "price", "checklist"]


class SlotData(serializers.ModelSerializer):
    remaining = serializers.SerializerMethodField()

    def get_remaining(self, slot) -> int:
        return max(0, slot.capacity - slot.reserved)

    class Meta:
        model = Slot
        fields = ["id", "service", "area", "starts", "ends", "remaining"]


class SKUData(serializers.ModelSerializer):
    class Meta:
        model = SKU
        fields = ["id", "label", "price", "stock"]


class ProductData(serializers.ModelSerializer):
    skus = SKUData(source="available_skus", many=True)

    class Meta:
        model = Product
        fields = ["id", "name", "description", "image_url", "category", "skus"]


class BannerData(serializers.ModelSerializer):
    class Meta:
        model = Banner
        fields = ["id", "title", "image_url", "placement", "service", "product"]


class CheckoutSelection(serializers.Serializer):
    kind = serializers.ChoiceField(choices=Order.Kind.choices)
    address = serializers.IntegerField(min_value=1)
    pet = serializers.IntegerField(min_value=1, required=False)
    slots = serializers.ListField(child=serializers.IntegerField(min_value=1), min_length=1, max_length=14, required=False)
    sku = serializers.IntegerField(min_value=1, required=False)
    quantity = serializers.IntegerField(min_value=1, max_value=20, required=False)

    def validate(self, data):
        if data["kind"] == Order.Kind.CARE:
            if not {"pet", "slots"} <= data.keys() or {"sku", "quantity"} & data.keys():
                raise serializers.ValidationError("服务订单需要宠物和时段。")
            if len(data["slots"]) != len(set(data["slots"])):
                raise serializers.ValidationError("预约时段不可重复。")
        elif not {"sku", "quantity"} <= data.keys() or {"pet", "slots"} & data.keys():
            raise serializers.ValidationError("商品订单需要规格和数量。")
        return data


class CheckoutInput(CheckoutSelection):
    request_key = serializers.UUIDField()
    expected_total = serializers.IntegerField(min_value=1)


class QuoteOutput(serializers.Serializer):
    total = serializers.IntegerField()


class LogData(serializers.ModelSerializer):
    photo = serializers.SerializerMethodField()

    def get_photo(self, obj) -> str:
        return photo_url(obj.photo_key, self.context["request"])

    class Meta:
        model = VisitLog
        fields = ["id", "event", "note", "checklist", "photo", "created"]


class VisitData(serializers.ModelSerializer):
    logs = LogData(many=True)
    refund_pending = serializers.SerializerMethodField()

    def get_refund_pending(self, visit) -> bool:
        return any(refund.visit_id == visit.pk and refund.status in {"requested", "submitted"}
                   for refund in visit.order.refunds.all())

    class Meta:
        model = Visit
        fields = [
            "id", "starts", "ends", "status", "cost", "offer_until", "arrived_at", "finished_at",
            "checklist", "refund_pending", "logs",
        ]


class SitterVisitData(VisitData):
    title = serializers.CharField(source="order.title")
    order_number = serializers.CharField(source="order.number")
    pet = serializers.JSONField(source="order.pet")
    address = serializers.SerializerMethodField()

    @extend_schema_field(serializers.JSONField(allow_null=True))
    def get_address(self, visit):
        if visit.status in {Visit.Status.ACCEPTED, Visit.Status.STARTED} and not self.get_refund_pending(visit):
            return visit.order.address
        return {"area": visit.order.address["area"]}

    class Meta(VisitData.Meta):
        fields = VisitData.Meta.fields + ["title", "order_number", "pet", "address"]


class RefundData(serializers.ModelSerializer):
    class Meta:
        model = Refund
        fields = ["number", "visit", "amount", "reason", "status", "decision_note", "created"]


class ReviewData(serializers.ModelSerializer):
    rating = serializers.IntegerField(min_value=1, max_value=5)

    class Meta:
        model = Review
        fields = ["rating", "comment", "created"]
        read_only_fields = ["created"]


class OrderSummary(serializers.ModelSerializer):
    class Meta:
        model = Order
        fields = ["number", "kind", "status", "title", "total", "created", "paid_at"]


class OrderPage(serializers.Serializer):
    results = OrderSummary(many=True)
    next_cursor = serializers.CharField(allow_blank=True)


class OrderData(OrderSummary):
    visits = VisitData(many=True)
    refunds = RefundData(many=True)
    review = ReviewData(allow_null=True, read_only=True)

    class Meta(OrderSummary.Meta):
        fields = OrderSummary.Meta.fields + [
            "address", "pet", "expires", "quantity", "carrier", "tracking", "visits", "refunds", "review",
        ]


class RefundInput(serializers.Serializer):
    visit = serializers.IntegerField(min_value=1, required=False)
    reason = serializers.CharField(max_length=240)


class TicketInput(serializers.Serializer):
    subject = serializers.CharField(max_length=100)
    description = serializers.CharField(max_length=1000)


class TicketData(serializers.ModelSerializer):
    order = serializers.CharField(source="order.number")

    class Meta:
        model = Ticket
        fields = ["id", "order", "subject", "description", "status", "resolution", "created", "updated"]


class VisitAction(serializers.Serializer):
    action = serializers.ChoiceField(choices=["accept", "reject", "arrive", "finish", "issue"])
    note = serializers.CharField(required=False, allow_blank=True, max_length=1000)
    checklist = serializers.ListField(child=serializers.CharField(max_length=100), required=False, max_length=30)
    photo = serializers.FileField(required=False, write_only=True)


class PaymentParameters(serializers.Serializer):
    timeStamp = serializers.CharField()
    nonceStr = serializers.CharField()
    package = serializers.CharField()
    signType = serializers.CharField()
    paySign = serializers.CharField()


class PaymentOutput(serializers.Serializer):
    mode = serializers.ChoiceField(choices=["demo", "wechat"])
    parameters = PaymentParameters(required=False)


class MetricsOutput(serializers.Serializer):
    accepted = serializers.IntegerField()
    completed = serializers.IntegerField()
    punctual = serializers.IntegerField()
    arrivals = serializers.IntegerField()
    issues = serializers.IntegerField()
    issue_base = serializers.IntegerField()
    punctual_rate = serializers.FloatField(allow_null=True)
    issue_rate = serializers.FloatField(allow_null=True)
