# 宠物到家 · 首期源码

`backend/` 是 Django + Django REST Framework 服务端，`miniapp/` 是 uni-app + Vue 3 + TypeScript 小程序，支持编译到微信和浏览器。浏览器版本便于本地联调。管理后台由 Django 提供。

## 本地启动

需要 Python 3.12 或 3.13、Node.js 和 npm。以下命令使用 PowerShell，在解压后的项目根目录运行。

### 启动后端

```powershell
Set-Location backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
$env:DJANGO_DEBUG = "1"
$env:PETCARE_DB = "sqlite"
$env:PAYMENT_MODE = "demo"
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py seed_demo
.\.venv\Scripts\python.exe manage.py createsuperuser
.\.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000
```

后台打开 `http://127.0.0.1:8000/admin/`，使用刚创建的管理员账号。演示模式支持模拟付款和退款。演示登录入口仅在调试和模拟支付同时开启时可用。

本地体验默认使用 SQLite。需要验证并发或连接 PostgreSQL 时，在项目根目录运行 `docker compose up -d postgres`，然后在后端终端执行 `Remove-Item Env:PETCARE_DB` 并设置 `$env:POSTGRES_PASSWORD = "petcare-local-only"`，再执行迁移和演示数据命令。默认 PostgreSQL 数据库名和用户都是 `petcare`。

### 启动小程序页面

另开一个终端，在项目根目录运行以下命令。

```powershell
Set-Location miniapp
Copy-Item .env.example .env.local
npm ci
npm run dev:h5
```

浏览器打开构建工具输出的地址，通常为 `http://localhost:5173`。在「我的」里选择演示宠主或喂养师。切换角色前先退出当前账号。

微信端执行 `npm run build:mp-weixin`，然后在微信开发者工具导入 `miniapp/dist/build/mp-weixin`。在 `miniapp/src/manifest.json` 设置微信小程序 AppID。本地用 `127.0.0.1` 调试接口时，可在微信开发者工具里临时关闭域名校验。真机和提审使用已配置的 HTTPS 域名，并在 `.env.local` 中调整服务地址。

## 验收步骤

1. **喂养单**。演示宠主在首页选择上门喂猫、布丁和示范区地址，选择三个时段并付款。后台在 Visit 中按订单号找到任务，给演示喂养师派单。喂养师在工作台接单，签到，勾全服务清单，上传图片并完工。签到最早可提前 30 分钟。演示数据包含一个即将开始的时段，过期后可再次运行 `seed_demo` 增加近期开工时段。
2. **部分退款和改派**。给另一条任务改派到不同账号。宠主取消其中一条未开始的任务，后台在 Refund 审核，查看退款后该任务状态及剩余任务的履约状态。所有任务终结且存在已履约任务时，用户可评价。
3. **商品单**。从商城选规格和数量，支付后在后台 Order 录入快递公司与运单号，返回小程序确认收货。商品页面有退款申请入口，发货后退货实物验收由客服人工处理。
4. **客服与配置**。在订单详情提交关联工单，后台在 Ticket 填写处理结果。可在 Banner 配置轮播和广告位，图片需要可访问的 HTTPS 地址，跳转目标可选服务或商品。管理角色通过 Django 的组和模型权限分配。
5. **定时任务**。运行 `python manage.py tick`，检查超时关单、资源释放、待接任务回收和退款补偿。部署后每分钟运行一次。

客服以订单工单形式收发处理结果。签到记录提交时间，绩效默认按上门预约日期统计近 30 天，准时定义为签到不晚于预约开始后 5 分钟。商品首期配置按直接购买、单仓、手工录入运单号，物流页展示运单信息。商城和服务分单结算。

## 测试与接口文档

后端终端运行 `python manage.py test`。SQLite 用于本地流程测试。PostgreSQL 环境会额外跑并发库存测试，需要测试账号拥有创建测试数据库的权限。迁移一致性可运行 `python manage.py makemigrations --check --dry-run`。

`python manage.py spectacular --file openapi.yaml --validate` 可导出 OpenAPI。前端可执行 `npm run typecheck`、`npm run build:h5` 和 `npm run build:mp-weixin`。

财务可从商户平台下载标准 ALL 交易账单 CSV，再执行 `python manage.py reconcile_csv 账单.csv --date YYYY-MM-DD`。命令比较本小程序的收款、退款金额与支付流水并输出差异。结果仅供核查，补偿仍通过微信查单或退款查询执行。账单内容包含交易信息，请保存在受控位置。 [微信交易账单字段说明](https://pay.wechatpay.cn/doc/v3/merchant/4013071246)

## 测试环境与生产配置

在 Linux 上部署 Django WSGI 服务，启动前执行 `python manage.py migrate` 与 `python manage.py collectstatic --noinput`。可用 `gunicorn project.wsgi:application` 启动，由 HTTPS 反向代理提供静态文件和转发。反向代理应覆盖外部传入的 `X-Forwarded-Proto`，并为图片上传预留至少 6 MB 请求体。正式环境关闭调试，配置以下环境变量。小程序前端设置 `VITE_API_BASE=https://你的接口域名/api` 和 `VITE_DEMO_MODE=0` 后重新编译。

| 用途 | 环境变量 |
|---|---|
| Django | `DJANGO_DEBUG=0`、`DJANGO_SECRET_KEY`、`DJANGO_ALLOWED_HOSTS`（逗号分隔）、`DJANGO_CSRF_TRUSTED_ORIGINS` 和可选的 `DJANGO_CORS_ALLOWED_ORIGINS`（空格分隔） |
| PostgreSQL | `POSTGRES_DB`、`POSTGRES_USER`、`POSTGRES_PASSWORD`、`POSTGRES_HOST`、`POSTGRES_PORT` |
| 微信登录 | `WX_APP_ID`、`WX_APP_SECRET` |
| 微信支付直连 | `PAYMENT_MODE=wechat`、`WX_MCH_ID`、`WX_MCH_SERIAL`、`WX_MCH_KEY_PATH`（商户私钥 PEM）、`WX_PAY_KEY_ID`、`WX_PAY_KEY_PATH`（微信支付公钥 PEM）、`WX_PAY_API_V3_KEY` |
| 微信回调 | `WX_PAY_NOTIFY_URL=https://你的域名/api/payments/wechat/notify/`、`WX_REFUND_NOTIFY_URL=https://你的域名/api/payments/wechat/refund-notify/` |
| 图片存储 | `S3_BUCKET`、`S3_REGION`、可选的 `S3_ENDPOINT`。通过 AWS SDK 环境变量或运行角色提供凭据，存储桶保持私有。若使用微信下载或预览短效签名 URL，需配置相应域名。 |

支付按微信支付直连商户和微信支付公钥模式实现，服务端使用签名通知和主动查单确认订单。测试环境可用受控金额验证真实登录、支付、退款、通知和查单补偿。真实商户、对象存储、微信真机和正式环境均需配置后单独验收。私钥、App Secret 和数据库密码保留在环境变量或密钥存储中。

[微信支付小程序开发指引](https://pay.wechatpay.cn/doc/v3/merchant/4012791911)
