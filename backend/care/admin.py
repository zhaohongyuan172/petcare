from django import forms
from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect
from django.template.response import TemplateResponse
from django.urls import path, reverse
from django.utils.html import format_html
from rest_framework.exceptions import APIException

from . import domain, payments, storage
from .models import Audit, Banner, Order, Product, Profile, Refund, Review, Service, SKU, Slot, Ticket, Visit, VisitLog

admin.site.site_header = "宠物到家 · 服务后台"
admin.site.site_title = "宠物到家后台"
admin.site.index_title = "订单、客服与商品管理"


class AssignForm(forms.Form):
    sitter = forms.ModelChoiceField(
        label="喂养师", queryset=Profile.objects.filter(sitter=True, user__is_active=True).select_related("user"),
    )


class ShipForm(forms.Form):
    carrier = forms.CharField(label="快递公司", max_length=60)
    tracking = forms.CharField(label="运单号", max_length=80)


class RefundDecisionForm(forms.Form):
    decision = forms.ChoiceField(label="决定", choices=[("approve", "批准"), ("reject", "驳回")])
    note = forms.CharField(label="处理说明", max_length=240, required=False)
    restock = forms.BooleanField(label="退款到账后恢复未发货商品库存", required=False)


class ReadOnlyAdmin(admin.ModelAdmin):
    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def get_readonly_fields(self, request, obj=None):
        return [field.name for field in self.model._meta.fields] + list(self.readonly_fields)


class OperationAdmin(ReadOnlyAdmin):
    operation = ""
    form_class = None

    def get_urls(self):
        name = f"care_{self.model._meta.model_name}_operate"
        return [path("<int:pk>/operate/", self.admin_site.admin_view(self.operate), name=name)] + super().get_urls()

    @admin.display(description="处理入口")
    def operation_link(self, obj):
        url = reverse(f"admin:care_{self.model._meta.model_name}_operate", args=[obj.pk])
        return format_html('<a href="{}">{}</a>', url, self.operation)

    def operate(self, request, pk):
        obj = get_object_or_404(self.model, pk=pk)
        if not self.has_change_permission(request, obj):
            raise PermissionDenied
        form = self.form_class(request.POST or None)
        if request.method == "POST" and form.is_valid():
            try:
                self.handle_operation(obj, request.user, form.cleaned_data)
            except APIException as exc:
                form.add_error(None, str(exc.detail))
            else:
                self.message_user(request, "操作已记录。", messages.SUCCESS)
                return redirect(f"admin:care_{self.model._meta.model_name}_change", pk)
        context = {
            **self.admin_site.each_context(request), "title": self.operation, "form": form,
            "opts": self.model._meta, "original": obj,
        }
        return TemplateResponse(request, "admin/care/operation.html", context)


@admin.register(Order)
class OrderAdmin(OperationAdmin):
    operation = "录入运单并发货"
    form_class = ShipForm
    readonly_fields = ["operation_link"]
    list_display = ["number", "title", "kind", "status", "total", "created"]
    list_filter = ["kind", "status"]
    search_fields = ["=number", "title", "owner__username", "=tracking"]
    list_select_related = ["owner"]

    def handle_operation(self, obj, actor, data):
        domain.ship(obj.pk, actor, **data)


@admin.register(Visit)
class VisitAdmin(OperationAdmin):
    operation = "派单 / 改派"
    form_class = AssignForm
    readonly_fields = ["operation_link"]
    list_display = ["id", "order", "starts", "status", "sitter", "offer_until"]
    list_filter = ["status", "starts"]
    search_fields = ["=order__number", "sitter__username"]
    list_select_related = ["order", "sitter"]

    def handle_operation(self, obj, actor, data):
        domain.assign(obj.pk, data["sitter"].user_id, actor)


@admin.register(Refund)
class RefundAdmin(OperationAdmin):
    operation = "审核退款"
    form_class = RefundDecisionForm
    readonly_fields = ["operation_link"]
    list_display = ["number", "order", "visit", "amount", "status", "created"]
    list_filter = ["status"]
    search_fields = ["=number", "=order__number"]
    list_select_related = ["order", "visit"]

    def handle_operation(self, obj, actor, data):
        approve = data.pop("decision") == "approve"
        refund = domain.prepare_refund(obj.pk, actor, approve=approve, **data)
        if approve:
            try:
                payments.send_refund(refund)
            except payments.ProviderError:
                # The recorded merchant refund number will be reconciled by tick.
                return


@admin.register(VisitLog)
class VisitLogAdmin(ReadOnlyAdmin):
    readonly_fields = ["photo_link"]
    list_display = ["visit", "event", "actor", "created"]
    list_filter = ["event"]
    search_fields = ["=visit__order__number"]
    list_select_related = ["visit__order", "actor"]

    @admin.display(description="履约照片")
    def photo_link(self, obj):
        if not obj.photo_key:
            return "—"
        return format_html('<a href="{}">查看照片</a>', reverse("admin:care_visitlog_photo", args=[obj.pk]))

    def get_urls(self):
        return [path("<int:pk>/photo/", self.admin_site.admin_view(self.view_photo), name="care_visitlog_photo")] + super().get_urls()

    def view_photo(self, request, pk):
        obj = get_object_or_404(VisitLog, pk=pk)
        if not self.has_view_or_change_permission(request, obj):
            raise PermissionDenied
        if not obj.photo_key:
            from django.http import Http404
            raise Http404
        return redirect(storage.photo_url(obj.photo_key, request))


@admin.register(Audit)
class AuditAdmin(ReadOnlyAdmin):
    list_display = ["order", "event", "actor", "created"]
    list_filter = ["event"]
    search_fields = ["=order__number"]
    list_select_related = ["order", "actor"]


@admin.register(Review)
class ReviewAdmin(ReadOnlyAdmin):
    list_display = ["order", "rating", "created"]
    search_fields = ["=order__number"]


@admin.register(Ticket)
class TicketAdmin(admin.ModelAdmin):
    list_display = ["id", "order", "subject", "status", "updated"]
    list_filter = ["status"]
    search_fields = ["=order__number", "subject"]
    list_select_related = ["order"]
    autocomplete_fields = ["order"]

    def get_readonly_fields(self, request, obj=None):
        return ["order", "subject", "description", "created", "updated"] if obj else []

    def has_delete_permission(self, request, obj=None):
        return False

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        domain.audit(obj.order, "ticket_updated" if change else "ticket_created", request.user, ticket=obj.pk, status=obj.status)


@admin.register(Profile)
class ProfileAdmin(admin.ModelAdmin):
    list_display = ["user", "sitter"]
    search_fields = ["user__username", "user__first_name"]
    readonly_fields = ["openid"]

    def get_readonly_fields(self, request, obj=None):
        return ["openid", "user"] if obj else ["openid"]


class ServiceForm(forms.ModelForm):
    def clean_checklist(self):
        values = self.cleaned_data["checklist"]
        if (not isinstance(values, list) or not 1 <= len(values) <= 30
                or any(not isinstance(item, str) or not item.strip() or len(item.strip()) > 100 for item in values)):
            raise forms.ValidationError("请输入 1–30 项服务，每项最多 100 字。")
        cleaned = [item.strip() for item in values]
        if len(cleaned) != len(set(cleaned)):
            raise forms.ValidationError("服务项不能重复。")
        return cleaned

    def clean_price(self):
        price = self.cleaned_data["price"]
        if price <= 0:
            raise forms.ValidationError("单次价格须大于零。")
        return price


@admin.register(Service)
class ServiceAdmin(admin.ModelAdmin):
    form = ServiceForm
    list_display = ["name", "price", "enabled"]


@admin.register(Slot)
class SlotAdmin(admin.ModelAdmin):
    list_display = ["service", "area", "starts", "capacity", "reserved", "enabled"]
    list_filter = ["area", "enabled", "starts"]
    readonly_fields = ["reserved"]

    def get_readonly_fields(self, request, obj=None):
        if obj and obj.reserved:
            return ["reserved", "service", "area", "starts", "ends"]
        return ["reserved"]


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ["name", "category", "enabled"]


class SKUForm(forms.ModelForm):
    stock_delta = forms.IntegerField(label="调整库存（增减数量）", required=False, initial=0)

    def clean(self):
        data = super().clean()
        if not self.instance.pk and data.get("stock_delta"):
            self.add_error("stock_delta", "新规格请填写初始库存。")
        if self.instance.pk and self.instance.stock + (data.get("stock_delta") or 0) < 0:
            self.add_error("stock_delta", "可售库存不足。")
        return data


@admin.register(SKU)
class SKUAdmin(admin.ModelAdmin):
    form = SKUForm
    list_display = ["product", "label", "price", "stock", "enabled"]

    def get_readonly_fields(self, request, obj=None):
        return ["stock"] if obj else []

    def save_model(self, request, obj, form, change):
        if not change:
            return super().save_model(request, obj, form, change)
        delta = form.cleaned_data.get("stock_delta") or 0
        fields = ["product", "label", "price", "enabled"]
        if delta:
            from django.db.models import F
            obj.stock = F("stock") + delta
            fields.append("stock")
        obj.save(update_fields=fields)
        obj.refresh_from_db()


@admin.register(Banner)
class BannerAdmin(admin.ModelAdmin):
    list_display = ["title", "placement", "priority", "enabled"]
    list_filter = ["placement", "enabled"]
