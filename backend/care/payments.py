import base64
import json
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from uuid import uuid4

from cryptography.exceptions import InvalidSignature, InvalidTag
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from django.conf import settings
from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from rest_framework.exceptions import APIException, PermissionDenied, ValidationError

from . import domain
from .models import Order, Refund


class ProviderError(APIException):
    status_code = 502

    def __init__(self, code=""):
        self.provider_code = code
        super().__init__("微信支付暂未确认操作结果，请稍后重试。")


class VerificationError(ValidationError):
    default_detail = "微信支付通知验签失败。"


class WeChatPay:
    host = "https://api.mch.weixin.qq.com"

    def sign(self, message):
        key = serialization.load_pem_private_key(Path(settings.WX_MCH_KEY_PATH).read_bytes(), password=None)
        signature = key.sign(message, padding.PKCS1v15(), hashes.SHA256())
        return base64.b64encode(signature).decode()

    def verify(self, headers, raw):
        try:
            stamp = headers["Wechatpay-Timestamp"]
            nonce = headers["Wechatpay-Nonce"]
            if (not settings.WX_PAY_KEY_ID or headers["Wechatpay-Serial"] != settings.WX_PAY_KEY_ID
                    or abs(int(stamp) - int(time.time())) > 300):
                raise ValueError
            signed = f"{stamp}\n{nonce}\n".encode() + raw + b"\n"
            key = serialization.load_pem_public_key(Path(settings.WX_PAY_KEY_PATH).read_bytes())
            signature = base64.b64decode(headers["Wechatpay-Signature"], validate=True)
            key.verify(signature, signed, padding.PKCS1v15(), hashes.SHA256())
        except (KeyError, OSError, ValueError, InvalidSignature, TypeError) as exc:
            raise VerificationError() from exc

    def request(self, method, path, payload=None):
        raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode() if payload is not None else b""
        stamp, nonce = str(int(time.time())), uuid4().hex
        message = f"{method}\n{path}\n{stamp}\n{nonce}\n".encode() + raw + b"\n"
        signature = self.sign(message)
        auth = (
            f'WECHATPAY2-SHA256-RSA2048 mchid="{settings.WX_MCH_ID}",nonce_str="{nonce}",'
            f'timestamp="{stamp}",serial_no="{settings.WX_MCH_SERIAL}",signature="{signature}"'
        )
        request = Request(self.host + path, data=raw if payload is not None else None, method=method, headers={
            "Accept": "application/json", "Content-Type": "application/json", "Authorization": auth,
            "Wechatpay-Serial": settings.WX_PAY_KEY_ID, "User-Agent": "PetCare/1.0",
        })
        try:
            with urlopen(request, timeout=8) as response:
                result = response.read()
                if response.status == 204:
                    return {}
                self.verify(response.headers, result)
                return json.loads(result)
        except HTTPError as exc:
            raw_error = exc.read()
            try:
                error_code = json.loads(raw_error).get("code", "")
                if error_code in {"ORDER_NOT_EXIST", "RESOURCE_NOT_EXISTS", "ORDER_CLOSED"}:
                    self.verify(exc.headers, raw_error)
            except (ValueError, VerificationError, AttributeError):
                error_code = ""
            raise ProviderError(error_code) from exc
        except (URLError, TimeoutError, OSError, ValueError, VerificationError) as exc:
            raise ProviderError() from exc

    def prepay(self, order, openid):
        if not openid:
            raise ValidationError("请通过微信登录后支付。")
        result = self.request("POST", "/v3/pay/transactions/jsapi", {
            "appid": settings.WX_APP_ID, "mchid": settings.WX_MCH_ID, "description": order.title[:40],
            "out_trade_no": order.number, "time_expire": order.expires.isoformat(timespec="seconds"),
            "notify_url": settings.WX_PAY_NOTIFY_URL, "amount": {"total": order.total, "currency": "CNY"},
            "payer": {"openid": openid},
        })
        prepay_id = result.get("prepay_id")
        if not prepay_id:
            raise ProviderError()
        stamp, nonce = str(int(time.time())), uuid4().hex
        package = "prepay_id=" + prepay_id
        signature = self.sign(f"{settings.WX_APP_ID}\n{stamp}\n{nonce}\n{package}\n".encode())
        return {"timeStamp": stamp, "nonceStr": nonce, "package": package, "signType": "RSA", "paySign": signature}

    def query(self, order):
        query = urlencode({"mchid": settings.WX_MCH_ID})
        try:
            return self.request("GET", f"/v3/pay/transactions/out-trade-no/{order.number}?{query}")
        except ProviderError as exc:
            if exc.provider_code == "ORDER_NOT_EXIST":
                return {"trade_state": "NOT_CREATED"}
            raise

    def close(self, order):
        try:
            self.request("POST", f"/v3/pay/transactions/out-trade-no/{order.number}/close", {
                "mchid": settings.WX_MCH_ID,
            })
        except ProviderError as exc:
            if exc.provider_code != "ORDER_CLOSED":
                raise

    def decode_notification(self, headers, raw):
        self.verify(headers, raw)
        try:
            message = json.loads(raw)
            resource = message["resource"]
            if resource["algorithm"] != "AEAD_AES_256_GCM":
                raise ValueError
            plain = AESGCM(settings.WX_PAY_API_V3_KEY.encode()).decrypt(
                resource["nonce"].encode(), base64.b64decode(resource["ciphertext"], validate=True),
                resource.get("associated_data", "").encode(),
            )
            return message["event_type"], json.loads(plain)
        except (KeyError, InvalidTag, ValueError, TypeError) as exc:
            raise VerificationError() from exc

    def refund(self, refund):
        return self.request("POST", "/v3/refund/domestic/refunds", {
            "out_trade_no": refund.order.number, "out_refund_no": refund.number,
            "reason": refund.reason, "notify_url": settings.WX_REFUND_NOTIFY_URL,
            "amount": {"refund": refund.amount, "total": refund.order.total, "currency": "CNY"},
        })

    def refund_status(self, refund):
        return self.request("GET", f"/v3/refund/domestic/refunds/{refund.number}")


def apply_payment(message):
    if (message.get("mchid") != settings.WX_MCH_ID or message.get("appid") != settings.WX_APP_ID
            or message.get("trade_state") != "SUCCESS" or message.get("amount", {}).get("currency") != "CNY"):
        raise VerificationError()
    try:
        paid_at = parse_datetime(message["success_time"])
        if not paid_at or timezone.is_naive(paid_at):
            raise VerificationError()
        return domain.mark_paid(message["out_trade_no"], message["amount"]["total"], message["transaction_id"], paid_at)
    except (KeyError, ValueError, TypeError, Order.DoesNotExist) as exc:
        raise VerificationError() from exc


def apply_refund(message):
    try:
        amounts = message["amount"]
        domain.settle_refund(
            message["out_refund_no"], message.get("refund_status") or message["status"],
            trade_number=message["out_trade_no"], amount=amounts["refund"], total=amounts["total"],
        )
    except (KeyError, Refund.DoesNotExist) as exc:
        raise VerificationError() from exc


@transaction.atomic
def begin(order_id, user):
    order = domain.locked_order(order_id)
    if order.owner_id != user.pk:
        raise PermissionDenied()
    if order.status != Order.Status.PENDING or order.expires <= timezone.now():
        raise domain.Conflict("订单已支付、关闭或超时。")
    if settings.PAYMENT_MODE == "demo":
        domain.mark_paid(order.number, order.total, "demo_" + order.number)
        return {"mode": "demo"}
    profile = getattr(user, "care_profile", None)
    parameters = WeChatPay().prepay(order, profile.openid if profile else None)
    return {"mode": "wechat", "parameters": parameters}


@transaction.atomic
def sync_order(order_id, *, close=False, actor=None, expired_only=False):
    order = domain.locked_order(order_id)
    if actor is not None and order.owner_id != actor.pk:
        raise PermissionDenied()
    if order.status != Order.Status.PENDING or (expired_only and order.expires > timezone.now()):
        return
    if settings.PAYMENT_MODE == "demo":
        if close:
            domain.close_pending(order, actor)
        return
    gateway = WeChatPay()
    message = gateway.query(order)
    state = message.get("trade_state")
    if state == "SUCCESS":
        apply_payment(message)
    elif close:
        if state in {"NOTPAY", "USERPAYING"}:
            gateway.close(order)
        elif state not in {"NOT_CREATED", "CLOSED"}:
            raise domain.Conflict("微信支付状态尚未确认。")
        domain.close_pending(order, actor)


def send_refund(refund):
    if settings.PAYMENT_MODE == "demo":
        domain.settle_refund(
            refund.number, "SUCCESS", trade_number=refund.order.number,
            amount=refund.amount, total=refund.order.total,
        )
        return
    apply_refund(WeChatPay().refund(refund))


def sync_refund(refund):
    if settings.PAYMENT_MODE == "demo":
        send_refund(refund)
        return
    try:
        apply_refund(WeChatPay().refund_status(refund))
    except ProviderError as exc:
        if exc.provider_code != "RESOURCE_NOT_EXISTS":
            raise
        send_refund(refund)
