import base64
import csv
import io
import json
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
from unittest import skipUnless
from uuid import uuid4

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import close_old_connections, connection
from django.test import TransactionTestCase, override_settings
from django.utils import timezone
from PIL import Image
from rest_framework.test import APITestCase, APIClient

from . import domain, payments
from .models import Address, Order, Pet, Product, Profile, Refund, Service, SKU, Slot, Visit


def catalog():
    user = get_user_model().objects.create_user("customer")
    sitter = get_user_model().objects.create_user("sitter")
    Profile.objects.create(user=sitter, sitter=True)
    address = Address.objects.create(owner=user, contact="赵女士", phone="13800000000", area="东区", detail="12 号")
    pet = Pet.objects.create(owner=user, name="咪咪", species="猫")
    service = Service.objects.create(name="喂猫", price=6000, checklist=["添粮", "换水"])
    start = timezone.now() + timedelta(minutes=25)
    slots = [
        Slot.objects.create(service=service, area="东区", starts=start + timedelta(days=offset),
                            ends=start + timedelta(days=offset, minutes=30), capacity=1)
        for offset in range(3)
    ]
    product = Product.objects.create(name="猫零食")
    sku = SKU.objects.create(product=product, label="50克", price=1800, stock=2)
    return user, sitter, address, pet, slots, sku


@override_settings(PAYMENT_MODE="demo", S3_BUCKET="")
class Flows(APITestCase):
    def setUp(self):
        self.user, self.sitter, self.address, self.pet, self.slots, self.sku = catalog()
        self.client.force_authenticate(user=self.user)

    def checked(self, result, expected=200):
        self.assertEqual(result.status_code, expected, getattr(result, "data", None))
        return result.data

    def shop_payload(self, quantity=1):
        return {
            "kind": "shop", "address": self.address.id, "sku": self.sku.id, "quantity": quantity,
            "expected_total": self.sku.price * quantity, "request_key": str(uuid4()),
        }

    def place(self, payload):
        return self.checked(self.client.post("/api/orders/", payload, format="json"), 201)

    def test_care_multivisit_partial_refund_and_performance(self):
        payload = {"kind": "care", "address": self.address.id, "pet": self.pet.id, "slots": [entry.id for entry in self.slots]}
        self.assertEqual(self.checked(self.client.post("/api/quote/", payload, format="json"))["total"], 18000)
        created = self.place({**payload, "expected_total": 18000, "request_key": str(uuid4())})
        order_no = created["number"]
        path = f"/api/orders/{order_no}/"
        self.checked(self.client.post(path + "pay/"))
        order = Order.objects.get(number=order_no)
        first, second, third = order.visits.order_by("starts")
        domain.assign(first.id, self.sitter.id, self.sitter)
        domain.assign(second.id, self.sitter.id, self.sitter)
        task = f"/api/sitter/tasks/{first.id}/"
        self.assertEqual(self.client.get(task).status_code, 403)
        sitter_client = APIClient()
        sitter_client.force_authenticate(user=self.sitter)
        self.assertNotIn("phone", self.checked(sitter_client.get(task))["address"])
        self.checked(sitter_client.post(task, {"action": "accept"}, format="json"))
        self.assertEqual(self.checked(sitter_client.get(task))["address"]["phone"], self.address.phone)
        self.checked(sitter_client.post(task, {"action": "arrive"}, format="json"))
        jpeg = io.BytesIO()
        Image.new("RGB", (32, 32), "green").save(jpeg, "JPEG")
        jpeg.seek(0)
        jpeg.name = "service.jpg"
        with TemporaryDirectory() as temp_dir, override_settings(MEDIA_ROOT=Path(temp_dir), DEBUG=True):
            finished = self.checked(sitter_client.post(task, {
                "action": "finish", "photo": jpeg, "checklist": json.dumps(["添粮", "换水"]),
            }, format="multipart"))
            self.assertEqual(finished["status"], "done")
            self.assertIn("/api/photo/", finished["logs"][-1]["photo"])
            self.assertEqual(len(list(Path(temp_dir).rglob("*.jpg"))), 1)

        substitute = get_user_model().objects.create_user("substitute")
        Profile.objects.create(user=substitute, sitter=True)
        domain.assign(second.id, substitute.id, self.sitter)
        self.assertEqual(sitter_client.get(f"/api/sitter/tasks/{second.id}/").status_code, 404)

        for visit in (second, third):
            result = self.checked(self.client.post(path + "refunds/", {"visit": visit.pk, "reason": "行程调整"}, format="json"), 201)
            ref = Refund.objects.get(number=result["number"])
            payments.send_refund(domain.prepare_refund(ref.pk, self.sitter, approve=True))
        order.refresh_from_db()
        self.assertEqual(order.status, "complete")
        self.assertEqual(order.refunds.filter(status="success").count(), 2)
        self.checked(self.client.post(path + "review/", {"rating": 5, "comment": "按时完成"}, format="json"), 201)
        ticket = self.checked(self.client.post(path + "tickets/", {"subject": "核对记录", "description": "请核实第二次上门退款"}, format="json"), 201)
        self.assertEqual(ticket["order"], order_no)
        self.assertEqual(self.checked(sitter_client.get("/api/sitter/metrics/"))["completed"], 1)

    def test_shop_repeated_checkout_stock_payment_and_delivery(self):
        payload = self.shop_payload(2)
        first = self.place(payload)
        self.assertEqual(first["number"], self.place(payload)["number"])
        self.sku.refresh_from_db()
        self.assertEqual(self.sku.stock, 0)
        self.assertEqual(self.client.post("/api/orders/", self.shop_payload(), format="json").status_code, 409)
        self.assertEqual(self.client.post("/api/orders/", {**payload, "quantity": 1}, format="json").status_code, 409)
        path = f"/api/orders/{first['number']}/"
        self.checked(self.client.post(path + "pay/"))
        order = Order.objects.get(number=first["number"])
        domain.mark_paid(order.number, order.total, order.provider_id)
        self.assertEqual(order.audits.filter(event="payment_confirmed").count(), 1)
        domain.ship(order.pk, self.sitter, "测试快递", "TRACK001")
        self.assertEqual(self.checked(self.client.post(path + "receive/"))["status"], "complete")

    def test_shop_refund_returns_stock_once(self):
        data = self.place(self.shop_payload())
        path = f"/api/orders/{data['number']}/"
        self.checked(self.client.post(path + "pay/"))
        entry = self.checked(self.client.post(path + "refunds/", {"reason": "不需要了"}, format="json"), 201)
        refund = Refund.objects.get(number=entry["number"])
        refund = domain.prepare_refund(refund.pk, self.sitter, approve=True, restock=True)
        payments.send_refund(refund)
        payments.send_refund(refund)
        self.assertEqual(self.checked(self.client.get(path))["status"], "refunded")
        self.sku.refresh_from_db()
        self.assertEqual(self.sku.stock, 2)

    def test_expiry_releases_stock_and_recycles_offers(self):
        order = self.place(self.shop_payload())
        Order.objects.filter(number=order["number"]).update(expires=timezone.now() - timedelta(seconds=1))
        care = self.place({
            "kind": "care", "address": self.address.id, "pet": self.pet.id, "slots": [self.slots[0].pk],
            "expected_total": 6000, "request_key": str(uuid4()),
        })
        self.checked(self.client.post(f"/api/orders/{care['number']}/pay/"))
        visit = Visit.objects.get(order__number=care["number"])
        domain.assign(visit.pk, self.sitter.pk, self.sitter)
        Visit.objects.filter(pk=visit.pk).update(offer_until=timezone.now() - timedelta(seconds=1))
        call_command("tick")
        call_command("tick")
        self.sku.refresh_from_db()
        visit.refresh_from_db()
        self.assertEqual(self.sku.stock, 2)
        self.assertEqual(visit.status, "waiting")
        self.assertIsNone(visit.sitter_id)
        self.assertEqual(Order.objects.get(number=order["number"]).status, "closed")

    def test_order_and_address_permissions(self):
        order = self.place(self.shop_payload())
        self.client.force_authenticate(user=self.sitter)
        self.assertEqual(self.client.get(f"/api/orders/{order['number']}/").status_code, 404)
        self.assertEqual(self.client.patch(f"/api/addresses/{self.address.pk}/", {"detail": "New"}, format="json").status_code, 404)
        self.assertEqual(self.client.post("/api/orders/", self.shop_payload(), format="json").status_code, 404)

    @override_settings(DEBUG=False)
    def test_demo_login_unavailable_in_production(self):
        self.client.force_authenticate(user=None)
        self.assertEqual(self.client.post("/api/auth/login/", {"demo_role": "user"}, format="json").status_code, 403)

    @override_settings(PAYMENT_MODE="wechat", WX_APP_ID="wx_test", WX_MCH_ID="1234567890", WX_PAY_KEY_ID="PUB_KEY_ID_TEST")
    def test_signed_payment_notification_rejects_tampering_and_is_repeatable(self):
        order = self.place(self.shop_payload())
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        cipher_key = "1" * 32
        timestamp = str(int(time.time()))
        nonce = "012345678901"
        raw = json.dumps({
            "mchid": "1234567890", "appid": "wx_test", "out_trade_no": order["number"],
            "trade_state": "SUCCESS", "amount": {"currency": "CNY", "total": order["total"]},
            "transaction_id": "4200-test-payment", "success_time": timezone.now().isoformat(),
        }).encode()
        encrypted = AESGCM(cipher_key.encode()).encrypt(nonce.encode(), raw, b"transaction")
        notification = json.dumps({"event_type": "TRANSACTION.SUCCESS", "resource": {
            "algorithm": "AEAD_AES_256_GCM", "nonce": nonce, "associated_data": "transaction",
            "ciphertext": base64.b64encode(encrypted).decode(),
        }}).encode()
        signed = f"{timestamp}\nrequest_nonce\n".encode() + notification + b"\n"
        signature = key.sign(signed, padding.PKCS1v15(), hashes.SHA256())
        headers = {
            "HTTP_WECHATPAY_TIMESTAMP": timestamp, "HTTP_WECHATPAY_NONCE": "request_nonce",
            "HTTP_WECHATPAY_SERIAL": "PUB_KEY_ID_TEST", "HTTP_WECHATPAY_SIGNATURE": base64.b64encode(signature).decode(),
        }
        with TemporaryDirectory() as directory:
            public_key = Path(directory) / "public.pem"
            public_key.write_bytes(key.public_key().public_bytes(
                serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo,
            ))
            with override_settings(WX_PAY_KEY_PATH=str(public_key), WX_PAY_API_V3_KEY=cipher_key):
                route = "/api/payments/wechat/notify/"
                invalid = self.client.post(route, notification + b" ", content_type="application/json", **headers)
                self.assertEqual(invalid.status_code, 400)
                for _ in range(2):
                    response = self.client.post(route, notification, content_type="application/json", **headers)
                    self.assertEqual(response.status_code, 204, getattr(response, "data", None))
        from_db = Order.objects.get(number=order["number"])
        self.assertEqual(from_db.status, "paid")
        self.assertEqual(from_db.audits.filter(event="payment_confirmed").count(), 1)

    @override_settings(WX_APP_ID="wx_test", WX_MCH_ID="test_merchant")
    def test_trade_bill_matches_gross_amount_and_reports_difference(self):
        order = self.place(self.shop_payload())
        domain.mark_paid(order["number"], order["total"], "trade_test")
        columns = [
            "公众账号ID", "商户号", "商户订单号", "微信订单号", "交易状态", "货币种类",
            "订单金额", "商户退款单号", "申请退款金额", "退款状态",
        ]
        with TemporaryDirectory() as directory:
            filename = Path(directory) / "trade.csv"
            def write_bill(amount):
                with filename.open("w", newline="", encoding="utf-8") as stream:
                    writer = csv.writer(stream)
                    writer.writerow(columns)
                    writer.writerow(["wx_test", "test_merchant", order["number"], "trade_test", "SUCCESS", "CNY", amount, "0", "0.00", ""])
                    writer.writerow(["总交易单数"])
            write_bill("18.00")
            report = io.StringIO()
            call_command("reconcile_csv", str(filename), date=timezone.localdate(), stdout=report)
            self.assertIn("1 条", report.getvalue())
            write_bill("17.99")
            with self.assertRaisesMessage(CommandError, "1 项差异"):
                call_command("reconcile_csv", str(filename), date=timezone.localdate(), stderr=io.StringIO())


@skipUnless(connection.vendor == "postgresql", "PostgreSQL row locking is required for this test.")
class PostgreSQLConcurrency(TransactionTestCase):
    def test_parallel_checkout_cannot_oversell(self):
        user, sitter, address, _, _, sku = catalog()
        second_address = Address.objects.create(owner=sitter, contact="林先生", phone="13800000001", area="东区", detail="11 号")
        barrier = Barrier(2)

        def buy(account, delivery):
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                domain.checkout(account, {
                    "kind": "shop", "address": delivery.pk, "sku": sku.pk, "quantity": 2,
                    "expected_total": 3600, "request_key": uuid4(),
                })
                return "success"
            except domain.Conflict:
                return "conflict"
            finally:
                close_old_connections()

        with ThreadPoolExecutor(2) as workers:
            left, right = workers.submit(buy, user, address), workers.submit(buy, sitter, second_address)
            self.assertCountEqual([left.result(timeout=15), right.result(timeout=15)], ["success", "conflict"])
        sku.refresh_from_db()
        self.assertEqual(sku.stock, 0)
        self.assertEqual(Order.objects.count(), 1)
