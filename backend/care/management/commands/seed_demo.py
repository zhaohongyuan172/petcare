import os
from datetime import datetime, time, timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from care.models import Address, Pet, Product, Profile, Service, SKU, Slot


class Command(BaseCommand):
    help = "Create demo catalog, customer and sitter in debug mode."

    def handle(self, *args, **options):
        if not settings.DEBUG or settings.PAYMENT_MODE != "demo":
            raise CommandError("Demo data requires debug mode and demo payments.")
        user_model = get_user_model()
        customer, _ = user_model.objects.get_or_create(username="demo_customer", defaults={"first_name": "演示宠主"})
        sitter, _ = user_model.objects.get_or_create(username="demo_sitter", defaults={"first_name": "演示喂养师"})
        Profile.objects.get_or_create(user=customer)
        Profile.objects.update_or_create(user=sitter, defaults={"sitter": True})
        Pet.objects.get_or_create(owner=customer, name="布丁", defaults={"species": "猫"})
        Address.objects.get_or_create(
            owner=customer, area="示范区", detail="梧桐路 12 号", defaults={"contact": "陈女士", "phone": "13800000000"},
        )
        service, _ = Service.objects.get_or_create(name="上门喂猫", defaults={
            "description": "添粮换水、清理猫砂并提交图文记录。每次服务约 30 分钟。",
            "price": 5900, "checklist": ["添粮", "换水", "清理猫砂"],
        })
        upcoming = timezone.now() + timedelta(minutes=25)
        Slot.objects.get_or_create(
            service=service, area="示范区", starts=upcoming.replace(second=0, microsecond=0),
            ends=upcoming.replace(second=0, microsecond=0) + timedelta(minutes=30), defaults={"capacity": 4},
        )
        for offset in range(1, 15):
            day = timezone.localdate() + timedelta(days=offset)
            for hour in [10, 15, 19]:
                starts = timezone.make_aware(datetime.combine(day, time(hour)))
                Slot.objects.get_or_create(
                    service=service, area="示范区", starts=starts, ends=starts + timedelta(minutes=30),
                    defaults={"capacity": 4},
                )
        product, _ = Product.objects.get_or_create(name="猫咪冻干零食", defaults={
            "description": "独立密封包装，适合作为猫咪日常奖励。", "category": "零食",
        })
        SKU.objects.get_or_create(product=product, label="鸡肉 · 50 g", defaults={"price": 2590, "stock": 30})
        password = os.getenv("DEMO_ADMIN_PASSWORD")
        if password and not user_model.objects.filter(username="demo_admin").exists():
            user_model.objects.create_superuser("demo_admin", password=password)
        self.stdout.write(self.style.SUCCESS("演示数据已准备。"))
