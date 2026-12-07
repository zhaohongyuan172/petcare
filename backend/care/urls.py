from django.urls import include, path
from rest_framework.routers import DefaultRouter

from . import storage, views

router = DefaultRouter()
router.register("pets", views.Pets, basename="pet")
router.register("addresses", views.Addresses, basename="address")
router.register("services", views.Services, basename="service")
router.register("products", views.Products, basename="product")

urlpatterns = [
    path("", include(router.urls)),
    path("auth/login/", views.Login.as_view()),
    path("auth/logout/", views.Logout.as_view()),
    path("slots/", views.Slots.as_view()),
    path("banners/", views.Banners.as_view()),
    path("quote/", views.Quote.as_view()),
    path("orders/", views.Orders.as_view()),
    path("orders/<str:number>/", views.OrderDetail.as_view()),
    path("orders/<str:number>/pay/", views.Pay.as_view()),
    path("orders/<str:number>/sync/", views.OrderStatus.as_view()),
    path("orders/<str:number>/cancel/", views.Cancel.as_view()),
    path("orders/<str:number>/receive/", views.Receive.as_view()),
    path("orders/<str:number>/refunds/", views.Refunds.as_view()),
    path("orders/<str:number>/review/", views.Reviews.as_view()),
    path("orders/<str:number>/tickets/", views.Tickets.as_view()),
    path("sitter/tasks/", views.SitterTasks.as_view()),
    path("sitter/tasks/<int:pk>/", views.SitterTask.as_view()),
    path("sitter/metrics/", views.Metrics.as_view()),
    path("payments/wechat/notify/", views.WeChatNotify.as_view()),
    path("payments/wechat/refund-notify/", views.WeChatNotify.as_view(topic="refund")),
    path("photo/<str:signature>/", storage.local_photo, name="local-photo"),
]
