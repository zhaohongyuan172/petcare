from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import APIException

from care import domain, payments
from care.models import Order, Refund, Visit, VisitLog


class Command(BaseCommand):
    help = "Release expired resources, recycle unaccepted tasks and reconcile refunds."

    def handle(self, *args, **options):
        now = timezone.now()
        failures = 0
        orders = Order.objects.filter(status=Order.Status.PENDING, expires__lte=now).order_by("expires")[:100]
        for order_id in orders.values_list("pk", flat=True):
            try:
                payments.sync_order(order_id, close=True, expired_only=True)
            except APIException as exc:
                failures += 1
                self.stderr.write(f"order {order_id}: {exc.detail}")
        offers = Visit.objects.filter(status=Visit.Status.OFFERED, offer_until__lte=now).order_by("offer_until")[:100]
        for visit_id in offers.values_list("pk", flat=True):
            with transaction.atomic():
                order, visit = domain.locked_visit(visit_id)
                if visit.status == Visit.Status.OFFERED and visit.offer_until <= now:
                    visit.sitter = None
                    visit.offer_until = None
                    visit.status = Visit.Status.WAITING
                    visit.save(update_fields=["sitter", "offer_until", "status"])
                    VisitLog.objects.create(visit=visit, event="offer_expired")
                    domain.audit(order, "offer_expired", visit=visit.pk)
        refunds = Refund.objects.filter(status=Refund.Status.SUBMITTED).select_related("order").order_by("created")[:100]
        for refund in refunds:
            try:
                payments.sync_refund(refund)
            except APIException as exc:
                failures += 1
                self.stderr.write(f"refund {refund.number}: {exc.detail}")
        if failures:
            raise CommandError(f"{failures} provider operations need retry.")
