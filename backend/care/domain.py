import hashlib
import json
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import F, Sum
from django.utils import timezone
from rest_framework.exceptions import APIException, NotFound, ValidationError

from .models import Address, Audit, Order, Pet, Profile, Refund, Review, SKU, Slot, Visit, VisitLog


class Conflict(APIException):
    status_code = 409
    default_code = "conflict"


def audit(order, event, actor=None, **data):
    Audit.objects.create(order=order, event=event, actor=actor, data=data)


def locked_order(pk):
    return Order.objects.select_for_update().get(pk=pk)


def owned(model, pk, user):
    obj = model.objects.filter(pk=pk, owner=user).first()
    if obj is None:
        raise NotFound("找不到该记录。")
    return obj


def selection(user, data, *, locking=False):
    address = owned(Address, data["address"], user)
    if data["kind"] == Order.Kind.SHOP:
        skus = SKU.objects.filter(enabled=True, product__enabled=True)
        if locking:
            skus = skus.select_for_update(of=("self",))
        sku = skus.select_related("product").filter(pk=data["sku"]).first()
        quantity = data["quantity"]
        if sku is None or sku.stock < quantity or sku.price <= 0:
            raise Conflict("规格不可购买或库存不足。")
        return address, sku, sku.price * quantity

    pet = owned(Pet, data["pet"], user)
    slots = Slot.objects.filter(pk__in=data["slots"]).order_by("pk")
    if locking:
        slots = slots.select_for_update(of=("self",))
    slots = list(slots.select_related("service"))
    if len(slots) != len(data["slots"]) or len({slot.service_id for slot in slots}) != 1:
        raise ValidationError("请选择同一服务的不同预约时段。")
    for slot in slots:
        if (not slot.enabled or not slot.service.enabled or slot.area != address.area
                or slot.starts <= timezone.now() + timedelta(minutes=20)
                or slot.reserved >= slot.capacity or slot.service.price <= 0):
            raise Conflict("预约时段已满、即将开始或地址超出服务范围。")
    slots.sort(key=lambda slot: slot.starts)
    if any(left.ends > right.starts for left, right in zip(slots, slots[1:])):
        raise Conflict("同一订单的预约时间不能重叠。")
    return address, (pet, slots), sum(slot.service.price for slot in slots)


@transaction.atomic
def checkout(user, data):
    get_user_model().objects.select_for_update().get(pk=user.pk)
    key = data["request_key"]
    payload = {name: value for name, value in data.items() if name != "request_key"}
    if "slots" in payload:
        payload["slots"] = sorted(payload["slots"])
    fingerprint = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
    existing = Order.objects.filter(owner=user, request_key=key).first()
    if existing:
        if existing.request_fingerprint != fingerprint:
            raise Conflict("该请求编号已用于另一笔订单。")
        return existing
    address, item, total = selection(user, data, locking=True)
    if total != data["expected_total"]:
        raise Conflict("价格发生变化，请重新确认报价。")
    values = {
        "owner": user, "kind": data["kind"], "total": total, "address": address.snapshot(),
        "expires": timezone.now() + timedelta(minutes=15),
        "request_key": key, "request_fingerprint": fingerprint,
    }
    if data["kind"] == Order.Kind.SHOP:
        quantity = data["quantity"]
        order = Order.objects.create(**values, title=str(item)[:160], sku=item, quantity=quantity)
        SKU.objects.filter(pk=item.pk).update(stock=F("stock") - quantity)
    else:
        pet, slots = item
        order = Order.objects.create(
            **values, title=slots[0].service.name,
            pet={"name": pet.name, "species": pet.species, "notes": pet.notes},
        )
        for slot in sorted(slots, key=lambda entry: entry.pk):
            Slot.objects.filter(pk=slot.pk).update(reserved=F("reserved") + 1)
            Visit.objects.create(
                order=order, slot=slot, starts=slot.starts, ends=slot.ends,
                cost=slot.service.price, checklist=slot.service.checklist,
            )
    audit(order, "order_created", user)
    return order


@transaction.atomic
def mark_paid(number, total, provider_id, paid_at=None):
    order = Order.objects.select_for_update().get(number=number)
    if order.total != total or not provider_id:
        raise Conflict("支付信息与订单不一致。")
    if order.paid_at:
        if order.provider_id != provider_id:
            raise Conflict("支付流水不一致。")
        return order
    if order.status != Order.Status.PENDING:
        raise Conflict("订单已关闭，请核对支付流水。")
    order.status = Order.Status.PAID
    order.provider_id = provider_id
    order.paid_at = paid_at or timezone.now()
    order.save(update_fields=["status", "provider_id", "paid_at"])
    audit(order, "payment_confirmed")
    return order


def close_pending(order, actor=None):
    if order.status != Order.Status.PENDING:
        return
    if order.sku_id:
        SKU.objects.filter(pk=order.sku_id).update(stock=F("stock") + order.quantity)
    else:
        for visit in order.visits.order_by("slot_id"):
            cancel_visit(visit, actor)
    order.status = Order.Status.CLOSED
    order.save(update_fields=["status"])
    audit(order, "order_closed", actor)


def cancel_visit(visit, actor=None):
    if visit.status != Visit.Status.CANCELLED:
        visit.status = Visit.Status.CANCELLED
        visit.save(update_fields=["status"])
        Slot.objects.filter(pk=visit.slot_id).update(reserved=F("reserved") - 1)
        VisitLog.objects.create(visit=visit, actor=actor, event="cancelled")


def update_completion(order):
    if order.kind != Order.Kind.CARE or order.status != Order.Status.PAID:
        return
    if not order.visits.exclude(status__in=[Visit.Status.DONE, Visit.Status.CANCELLED]).exists():
        order.status = Order.Status.COMPLETE
        order.save(update_fields=["status"])


def locked_visit(visit_id):
    reference = Visit.objects.filter(pk=visit_id).values("order_id").first()
    if reference is None:
        raise NotFound("找不到上门任务。")
    order = locked_order(reference["order_id"])
    visit = Visit.objects.select_for_update().get(pk=visit_id)
    return order, visit


@transaction.atomic
def assign(visit_id, sitter_id, actor):
    order, visit = locked_visit(visit_id)
    if order.status != Order.Status.PAID or visit.status not in {
        Visit.Status.WAITING, Visit.Status.OFFERED, Visit.Status.ACCEPTED, Visit.Status.ISSUE,
    } or visit.ends <= timezone.now() or refund_pending(order, visit):
        raise Conflict("任务当前不可派单。")
    profile = Profile.objects.select_for_update(of=("self",)).filter(
        user_id=sitter_id, sitter=True, user__is_active=True,
    ).first()
    if not profile:
        raise ValidationError("请选择已启用的喂养师。")
    overlap = Visit.objects.filter(
        sitter_id=sitter_id, starts__lt=visit.ends, ends__gt=visit.starts,
        status__in=[Visit.Status.OFFERED, Visit.Status.ACCEPTED, Visit.Status.STARTED],
    ).exclude(pk=visit_id)
    if overlap.exists():
        raise Conflict("该喂养师在所选时段有其他任务。")
    visit.sitter_id = sitter_id
    visit.status = Visit.Status.OFFERED
    visit.offer_until = min(timezone.now() + timedelta(minutes=30), visit.ends)
    visit.arrived_at = None
    visit.save(update_fields=["sitter", "status", "offer_until", "arrived_at"])
    VisitLog.objects.create(visit=visit, actor=actor, event="assigned")
    audit(order, "visit_assigned", actor, visit=visit.pk, sitter=sitter_id)


def refund_pending(order, visit=None):
    pending = order.refunds.filter(status__in=[Refund.Status.REQUESTED, Refund.Status.SUBMITTED])
    return (pending.filter(visit=visit) if visit else pending).exists()


@transaction.atomic
def transition_visit(visit_id, user, action, *, note="", checklist=None, photo_key=""):
    order, visit = locked_visit(visit_id)
    if visit.sitter_id != user.pk or not Profile.objects.filter(user=user, sitter=True).exists():
        raise NotFound("找不到上门任务。")
    if order.status != Order.Status.PAID or refund_pending(order, visit):
        raise Conflict("任务当前不可操作。")
    now = timezone.now()
    if action in {"accept", "reject"}:
        if visit.status != Visit.Status.OFFERED or visit.offer_until <= now:
            raise Conflict("接单已处理或已超时。")
        visit.status = Visit.Status.ACCEPTED if action == "accept" else Visit.Status.WAITING
        visit.offer_until = None
        if action == "reject":
            visit.sitter = None
    elif action == "arrive" and visit.status == Visit.Status.ACCEPTED:
        if now < visit.starts - timedelta(minutes=30):
            raise Conflict("最早可提前 30 分钟签到。")
        visit.status = Visit.Status.STARTED
        visit.arrived_at = now
    elif action == "finish" and visit.status == Visit.Status.STARTED:
        if set(checklist or []) != set(visit.checklist) or not photo_key:
            raise ValidationError("请完成全部服务项并上传一张照片。")
        visit.status = Visit.Status.DONE
        visit.finished_at = now
    elif action == "issue" and visit.status in {Visit.Status.ACCEPTED, Visit.Status.STARTED}:
        if not note.strip():
            raise ValidationError("请填写异常说明。")
        visit.status = Visit.Status.ISSUE
    else:
        raise Conflict("任务状态已变化，请刷新。")
    visit.save(update_fields=["status", "offer_until", "sitter", "arrived_at", "finished_at"])
    VisitLog.objects.create(
        visit=visit, actor=user, event=action, note=note, checklist=checklist or [], photo_key=photo_key,
    )
    update_completion(order)
    return visit


@transaction.atomic
def request_refund(order_id, user, reason, visit_id=None):
    order = locked_order(order_id)
    if order.owner_id != user.pk:
        raise NotFound("找不到订单。")
    if order.status not in {Order.Status.PAID, Order.Status.SHIPPED, Order.Status.COMPLETE}:
        raise Conflict("订单当前不可申请退款。")
    visit = None
    if order.kind == Order.Kind.CARE:
        visit = order.visits.filter(pk=visit_id).first()
        if not visit or visit.status not in {
            Visit.Status.WAITING, Visit.Status.OFFERED, Visit.Status.ACCEPTED, Visit.Status.ISSUE,
        }:
            raise Conflict("请选择一条尚未完成且可以取消的上门任务。")
    elif visit_id:
        raise ValidationError("商品退款不需要上门任务。")
    existing = order.refunds.filter(visit=visit, status__in=[
        Refund.Status.REQUESTED, Refund.Status.SUBMITTED, Refund.Status.SUCCESS,
    ]).first()
    if existing:
        return existing
    refund = Refund.objects.create(order=order, visit=visit, amount=visit.cost if visit else order.total, reason=reason)
    audit(order, "refund_requested", user, refund=refund.number)
    return refund


@transaction.atomic
def prepare_refund(refund_id, actor, *, approve, restock=False, note=""):
    ref = Refund.objects.get(pk=refund_id)
    order = locked_order(ref.order_id)
    refund = Refund.objects.select_for_update().get(pk=refund_id)
    if refund.status != Refund.Status.REQUESTED:
        raise Conflict("该退款已审核。")
    if restock and (refund.visit_id or order.status != Order.Status.PAID):
        raise Conflict("仅未发货商品可在此自动恢复库存。")
    if approve and refund.visit_id:
        visit = order.visits.get(pk=refund.visit_id)
        if visit.status not in {Visit.Status.WAITING, Visit.Status.OFFERED, Visit.Status.ACCEPTED, Visit.Status.ISSUE}:
            raise Conflict("上门任务状态已经变化。")
    refund.status = Refund.Status.SUBMITTED if approve else Refund.Status.REJECTED
    refund.restock = restock
    refund.decision_note = note
    refund.save(update_fields=["status", "restock", "decision_note"])
    audit(order, "refund_approved" if approve else "refund_rejected", actor, refund=refund.number)
    return refund


@transaction.atomic
def settle_refund(number, status, *, trade_number, amount, total):
    initial = Refund.objects.get(number=number)
    order = locked_order(initial.order_id)
    refund = Refund.objects.select_for_update().get(pk=initial.pk)
    if (order.number != trade_number or order.total != total or refund.amount != amount):
        raise Conflict("退款金额或关联交易不一致。")
    if refund.status != Refund.Status.SUBMITTED:
        return
    if status in {"CLOSED", "ABNORMAL"}:
        if status == "CLOSED":
            refund.status = Refund.Status.FAILED
            refund.save(update_fields=["status"])
        if not order.audits.filter(event=f"refund_{status.lower()}", data__refund=refund.number).exists():
            audit(order, f"refund_{status.lower()}", refund=refund.number)
        return
    if status != "SUCCESS":
        return
    refund.status = Refund.Status.SUCCESS
    refund.save(update_fields=["status"])
    if refund.visit_id:
        cancel_visit(order.visits.get(pk=refund.visit_id))
    elif refund.restock:
        SKU.objects.filter(pk=order.sku_id).update(stock=F("stock") + order.quantity)
    refunded = order.refunds.filter(status=Refund.Status.SUCCESS).aggregate(amount=Sum("amount"))["amount"]
    if refunded == order.total:
        order.status = Order.Status.REFUNDED
        order.save(update_fields=["status"])
    else:
        update_completion(order)
    audit(order, "refund_completed", refund=refund.number)


@transaction.atomic
def ship(order_id, actor, carrier, tracking):
    order = locked_order(order_id)
    if order.kind != Order.Kind.SHOP or order.status != Order.Status.PAID or refund_pending(order):
        raise Conflict("订单当前不可发货。")
    order.status, order.carrier, order.tracking = Order.Status.SHIPPED, carrier, tracking
    order.save(update_fields=["status", "carrier", "tracking"])
    audit(order, "order_shipped", actor, carrier=carrier, tracking=tracking)


@transaction.atomic
def receive(order_id, user):
    order = locked_order(order_id)
    if order.owner_id != user.pk:
        raise NotFound()
    if order.kind != Order.Kind.SHOP or order.status != Order.Status.SHIPPED or refund_pending(order):
        raise Conflict("订单当前不可确认收货。")
    order.status = Order.Status.COMPLETE
    order.save(update_fields=["status"])
    audit(order, "order_received", user)


@transaction.atomic
def review(order_id, user, rating, comment):
    order = locked_order(order_id)
    if order.owner_id != user.pk:
        raise NotFound()
    if order.kind != Order.Kind.CARE or order.status != Order.Status.COMPLETE:
        raise Conflict("喂养订单完成后才可评价。")
    result, created = Review.objects.get_or_create(order=order, defaults={"rating": rating, "comment": comment})
    if not created:
        raise Conflict("该订单已评价。")
    return result
