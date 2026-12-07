import csv
from datetime import date
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from care.models import Order, Refund

COLUMNS = {
    "公众账号ID", "商户号", "商户订单号", "微信订单号", "交易状态",
    "货币种类", "订单金额", "商户退款单号", "申请退款金额", "退款状态",
}


def as_cents(value):
    cents = Decimal(value) * 100
    if not cents.is_finite() or cents < 0 or cents != cents.to_integral_value():
        raise ValueError
    return int(cents)


def records(filename):
    with open(filename, encoding="utf-8-sig", newline="") as source:
        reader = csv.reader(source)
        headers = [part.strip().lstrip("`") for part in next(reader, [])]
        if not COLUMNS.issubset(headers):
            raise CommandError("需要标准微信交易账单 ALL 类型 CSV。")
        for row in reader:
            if not row:
                continue
            if row[0].strip().lstrip("`") == "总交易单数":
                break
            if len(row) != len(headers):
                raise CommandError(f"账单第 {reader.line_num} 行列数不匹配。")
            yield reader.line_num, dict(zip(headers, (part.strip().lstrip("`") for part in row)))


class Command(BaseCommand):
    help = "Compare a downloaded WeChat ALL trade bill with local records without changing orders."

    def add_arguments(self, parser):
        parser.add_argument("filename")
        parser.add_argument("--date", type=date.fromisoformat, required=True, help="Bill date (YYYY-MM-DD)")

    def handle(self, *args, **options):
        if not settings.WX_APP_ID or not settings.WX_MCH_ID:
            raise CommandError("请先配置 WX_APP_ID 和 WX_MCH_ID。")
        errors = []
        paid = set()
        refunds = set()
        checked = 0
        try:
            for line, info in records(options["filename"]):
                if info["公众账号ID"] != settings.WX_APP_ID or info["商户号"] != settings.WX_MCH_ID:
                    continue
                checked += 1
                if info["货币种类"] != "CNY":
                    errors.append(f"第 {line} 行币种异常")
                    continue
                trade = info["商户订单号"]
                if info["交易状态"] == "SUCCESS":
                    total = as_cents(info["订单金额"])
                    matching = Order.objects.filter(
                        number=trade, paid_at__isnull=False, total=total, provider_id=info["微信订单号"],
                    ).exists()
                    if trade in paid or not matching:
                        errors.append(f"第 {line} 行收款差异 · {trade}")
                    paid.add(trade)
                elif info["交易状态"] == "REFUND":
                    number = info["商户退款单号"]
                    amount = as_cents(info["申请退款金额"])
                    record = Refund.objects.filter(number=number, order__number=trade, amount=amount).first()
                    if (number in refunds or record is None
                            or (info["退款状态"] == "SUCCESS" and record.status != Refund.Status.SUCCESS)):
                        errors.append(f"第 {line} 行退款差异 · {number}")
                    refunds.add(number)
                else:
                    errors.append(f"第 {line} 行交易类型需要人工复核")
        except (OSError, UnicodeError, csv.Error, InvalidOperation, ValueError) as exc:
            raise CommandError("无法读取账单或账单金额格式无效。") from exc
        local = Order.objects.filter(paid_at__date=options["date"]).exclude(provider_id__startswith="demo_")
        for missing in set(local.values_list("number", flat=True)) - paid:
            errors.append(f"账单缺少本地付款 · {missing}")
        for error in errors:
            self.stderr.write(error)
        if errors:
            raise CommandError(f"发现 {len(errors)} 项差异，未修改订单。")
        self.stdout.write(self.style.SUCCESS(f"已核对 {checked} 条本小程序账单明细。"))
