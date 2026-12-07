import json
import secrets
from datetime import timedelta
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import urlopen

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone
from rest_framework.authentication import TokenAuthentication
from rest_framework.authtoken.models import Token
from rest_framework.exceptions import AuthenticationFailed

from .models import Profile

SESSION_AGE = timedelta(days=14)


class SessionTokenAuthentication(TokenAuthentication):
    def authenticate_credentials(self, key):
        user, token = super().authenticate_credentials(key)
        if token.created <= timezone.now() - SESSION_AGE:
            raise AuthenticationFailed("登录已过期，请重新登录。")
        return user, token


def issue_token(user):
    with transaction.atomic():
        locked = get_user_model().objects.select_for_update().get(pk=user.pk)
        if not locked.is_active:
            raise AuthenticationFailed("账号停用。")
        Token.objects.filter(user=locked, created__lte=timezone.now() - SESSION_AGE).delete()
        return Token.objects.get_or_create(user=locked)[0]


def wechat_user(code):
    query = urlencode({
        "appid": settings.WX_APP_ID, "secret": settings.WX_APP_SECRET,
        "js_code": code, "grant_type": "authorization_code",
    })
    try:
        with urlopen("https://api.weixin.qq.com/sns/jscode2session?" + query, timeout=8) as response:
            result = json.load(response)
    except (URLError, TimeoutError, ValueError) as exc:
        raise AuthenticationFailed("微信登录服务暂不可用。") from exc
    openid = result.get("openid")
    if not openid or result.get("errcode"):
        raise AuthenticationFailed("微信授权已失效，请重试。")

    with transaction.atomic():
        profile = Profile.objects.select_related("user").filter(openid=openid).first()
        if profile:
            return profile.user
        user = get_user_model()(username="wx_" + secrets.token_hex(16))
        user.set_unusable_password()
        user.save()
        profile, created = Profile.objects.get_or_create(openid=openid, defaults={"user": user})
        if not created:
            user.delete()
        return profile.user
