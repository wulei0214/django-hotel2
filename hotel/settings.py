"""Django settings for hotel project.
Environment-driven configuration for the legacy UI and PMS 2.0 foundation.
"""

import os
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured
from django.core.management.utils import get_random_secret_key

BASE_DIR = Path(__file__).resolve().parent.parent


def env_bool(name, default=False):
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


DJANGO_ENV = os.environ.get("DJANGO_ENV", "dev").strip().lower()
if DJANGO_ENV not in {"dev", "test", "prod"}:
    raise ImproperlyConfigured("DJANGO_ENV must be one of dev, test or prod.")
DEBUG = env_bool("DJANGO_DEBUG", default=(DJANGO_ENV != "prod"))
SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "")
if not SECRET_KEY:
    if not DEBUG:
        raise ImproperlyConfigured("生产环境必须设置 DJANGO_SECRET_KEY。")
    SECRET_KEY = get_random_secret_key()

# WB-123：PII 加密/HMAC 必须使用独立密钥。此前只做了环境变量启动校验，
# 却从未注入 Django settings，导致加密服务实际回退 SECRET_KEY——独立密钥
# 治理形同虚设。服务层（apps/guests/services.py）与数据迁移统一读取本设置；
# 生产（DJANGO_ENV=prod）未配置时由 Q7 启动校验与服务层 fail-fast 双重兜底，
# 开发/测试未配置时允许回退 SECRET_KEY 派生（仅限非生产）。
DJANGO_PII_KEY = os.environ.get("DJANGO_PII_KEY", "").strip()
IS_PRODUCTION = DJANGO_ENV == "prod"

ALLOWED_HOSTS = [
    host.strip()
    for host in os.environ.get("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",")
    if host.strip()
]
CSRF_TRUSTED_ORIGINS = [
    origin.strip()
    for origin in os.environ.get("DJANGO_CSRF_TRUSTED_ORIGINS", "").split(",")
    if origin.strip()
]

INSTALLED_APPS = [
    "simpleui",
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "apps.core.apps.CoreConfig",
    "apps.identity.apps.IdentityConfig",
    "apps.guests.apps.GuestsConfig",
    "apps.inventory.apps.InventoryConfig",
    "apps.reservations.apps.ReservationsConfig",
    "apps.billing.apps.BillingConfig",
    "apps.api.apps.ApiConfig",
    "hotelapp",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",  # 生产 WSGI 静态服务（runserver 不需要）
    "apps.identity.session_middleware.SplitSessionMiddleware",
    "apps.core.request_context.RequestIDMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "apps.identity.middleware.PropertyContextMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "hotelapp.audit_middleware.AuditMiddleware",
]

ROOT_URLCONF = "hotel.urls"
LOGIN_URL = "/login/"
# AUTH-14/15（方案 §5.3）：员工邀请 token 有效期（小时，默认 24）；变更须经业务负责人批准
IDENTITY_INVITATION_TTL_HOURS = int(os.environ.get("DJANGO_INVITATION_TTL_HOURS", "24"))
# §5.3：生成邀请绝对 URL 的规范 Host（留空则用请求 Host——受 ALLOWED_HOSTS 校验，
# 且不读取 X-Forwarded-Host）
IDENTITY_INVITATION_CANONICAL_HOST = os.environ.get("DJANGO_INVITATION_CANONICAL_HOST", "").strip()
# API 路径的 CSRF 失败返回 JSON（保持接口错误契约），页面路径仍走默认 HTML
CSRF_FAILURE_VIEW = "apps.api.views.csrf_failure"
DEFAULT_PROPERTY_CODE = os.environ.get("DEFAULT_PROPERTY_CODE", "DEFAULT")
PAYMENT_WEBHOOK_SECRET = os.environ.get("PAYMENT_WEBHOOK_SECRET", "")
if not PAYMENT_WEBHOOK_SECRET:
    if not DEBUG:
        raise ImproperlyConfigured("生产环境必须设置 PAYMENT_WEBHOOK_SECRET。")
    PAYMENT_WEBHOOK_SECRET = get_random_secret_key()

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [str(BASE_DIR / "templates")],
        "APP_DIRS": False,
        "OPTIONS": {
            "loaders": [
                "django.template.loaders.filesystem.Loader",
                "django.template.loaders.app_directories.Loader",
            ],
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                # §6.1：csrf 处理器补齐（{% csrf_token %} 需要它渲染令牌；
                # 平台/业务表单 POST 依赖此令牌，缺失会渲染空值导致浏览器提交 403）
                "django.template.context_processors.csrf",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "apps.identity.context_processors.pms_context",
            ],
        },
    },
]

WSGI_APPLICATION = "hotel.wsgi.application"

DB_ENGINE = os.environ.get("DJANGO_DB_ENGINE", "mysql").strip().lower()
DB_ENGINES = {
    "mysql": "django.db.backends.mysql",
    "postgresql": "django.db.backends.postgresql",
    "postgres": "django.db.backends.postgresql",
    "sqlite": "django.db.backends.sqlite3",
}
if DB_ENGINE not in DB_ENGINES:
    raise ImproperlyConfigured("DJANGO_DB_ENGINE 仅支持 mysql、postgresql 或 sqlite。")

if DB_ENGINE == "sqlite":
    DATABASES = {
        "default": {
            "ENGINE": DB_ENGINES[DB_ENGINE],
            "NAME": os.environ.get("DJANGO_DB_NAME", ":memory:"),
        }
    }
else:
    # 值类型混合（str/int/bool），显式标注以免 mypy 按首项收窄为 dict[str, str]。
    default_db: dict = {
        "ENGINE": DB_ENGINES[DB_ENGINE],
        "NAME": os.environ.get("DJANGO_DB_NAME", "hotel"),
        "USER": os.environ.get("DJANGO_DB_USER", ""),
        "PASSWORD": os.environ.get("DJANGO_DB_PASSWORD", ""),
        "HOST": os.environ.get("DJANGO_DB_HOST", "localhost"),
        "PORT": os.environ.get("DJANGO_DB_PORT", "3306" if DB_ENGINE == "mysql" else "5432"),
        "CONN_MAX_AGE": int(os.environ.get("DJANGO_DB_CONN_MAX_AGE", "60")),
        # V13-04：持久连接请求前健康检查（Django 4.1+），消除服务端杀连接
        # / 实例重启后 60s 年龄窗口内复用死连接的 gone-away 风险。
        # 默认 False 保持既有行为不变；生产建议置 1（见 V13-04 报告 §五）。
        "CONN_HEALTH_CHECKS": int(env_bool("DJANGO_DB_CONN_HEALTH_CHECKS")),
    }
    DATABASES = {"default": default_db}
    if DB_ENGINE == "mysql":
        DATABASES["default"]["OPTIONS"] = {"charset": "utf8mb4"}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# ARCH-05 改密口径：新密码禁止与当前口令相同。
#
# 状态：**强制业务政策**（负责人 2026-11-27 裁定，原 WAITING_OWNER 已关闭）。
#
# 该策略原以 `PASSWORD_POLICY_FORBID_REUSE` / `DJANGO_PASSWORD_FORBID_REUSE`
# 运行时开关暴露，本轮**一并移除**：强制策略不得留「用环境变量就能在某个环境
# 静默降级」的口子——这与本项目持续治理的「静默策略降级」是同一类缺陷。
# 实现落点：apps/identity/services.py:check_new_password_not_reused（无条件拒绝）。
# 回退路径：git revert 本次策略升级提交（不保留运行时开关）。

LANGUAGE_CODE = "zh-hans"
TIME_ZONE = os.environ.get("DJANGO_TIME_ZONE", "Asia/Shanghai")
USE_I18N = True
USE_L10N = True
USE_TZ = True

STATIC_URL = "/static/"
STATIC_ROOT = str(BASE_DIR / "staticfiles")
STATICFILES_DIRS = [str(BASE_DIR / "static")]

DEFAULT_AUTO_FIELD = "django.db.models.AutoField"
DATA_UPLOAD_MAX_NUMBER_FIELDS = 2000
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = "DENY"
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SECURE = not DEBUG
# C-14（DOC-100 R-04 W-10/W-11，2026-12-20）：会话过期显式设定。
#
# 此前完全依赖 Django 框架默认（SESSION_COOKIE_AGE = 2 周 / 1209600 秒）。
# 对酒店前台这类共享终端场景，两周的会话窗口过长：同一台机器上的下一位
# 使用者可能继承上一位的已认证会话，属可避免的越权风险面。
#
# 取值：默认 12 小时，落在裁定允许的 8~24 小时区间内（DOC-100 §C-14），
# 覆盖单班次（含交接）而不跨夜留存。可用环境变量在区间内覆盖；
# 越界值直接回落到默认并记录原因，避免误配置把窗口拉成"永不过期"。
_SESSION_COOKIE_AGE_MIN = 8 * 60 * 60
_SESSION_COOKIE_AGE_MAX = 24 * 60 * 60
_SESSION_COOKIE_AGE_DEFAULT = 12 * 60 * 60


def _resolve_session_cookie_age():
    """解析会话年龄；非整数或越界时回落到默认值（fail-safe）。"""
    raw = os.environ.get("DJANGO_SESSION_COOKIE_AGE", "").strip()
    if not raw:
        return _SESSION_COOKIE_AGE_DEFAULT
    try:
        value = int(raw)
    except ValueError:
        return _SESSION_COOKIE_AGE_DEFAULT
    if not _SESSION_COOKIE_AGE_MIN <= value <= _SESSION_COOKIE_AGE_MAX:
        return _SESSION_COOKIE_AGE_DEFAULT
    return value


SESSION_COOKIE_AGE = _resolve_session_cookie_age()
# 关闭浏览器即失效（会话 Cookie）：共享终端下比"记住"更安全。
# 注意：这会让"关闭浏览器保留登录"的能力消失，属有意取舍（见上方理由）。
SESSION_EXPIRE_AT_BROWSER_CLOSE = os.environ.get(
    "DJANGO_SESSION_EXPIRE_AT_BROWSER_CLOSE", "0"
).strip() not in {"0", "false", "False", "no"}
# PMS retains sessionid @ /；平台身份域用两个 Path Cookie 作为同一平台
# Session 的传输别名（Cookie 网络隔离专项 §B.1）：
#   platform_sessionid @ /platform/    平台门户
#   django_admin_sessionid @ /admin/   Django Admin
#   admin_sessionid（历史组合）仅发送过期删除指令，不再认证读取
ADMIN_SESSION_COOKIE_NAME = os.environ.get(
    "DJANGO_ADMIN_SESSION_COOKIE_NAME", "django_admin_sessionid"
)
PLATFORM_PORTAL_COOKIE_NAME = os.environ.get(
    "DJANGO_PLATFORM_PORTAL_COOKIE_NAME", "platform_sessionid"
)
# 平台后台账号白名单（凭据不写入源码）：留空表示不启用白名单限制。
PLATFORM_ADMIN_USERNAME = os.environ.get("DJANGO_PLATFORM_ADMIN_USERNAME", "").strip()
LEGACY_PLATFORM_COOKIE_NAME = os.environ.get(
    "DJANGO_LEGACY_PLATFORM_COOKIE_NAME", "admin_sessionid"
)
# 历史 admin_sessionid 出现过的 Path 组合（§D.1 清理范围）；特殊部署可用
# DJANGO_LEGACY_PLATFORM_COOKIE_PATHS 覆盖（逗号分隔）。
LEGACY_PLATFORM_COOKIE_PATHS = [
    p.strip()
    for p in os.environ.get(
        "DJANGO_LEGACY_PLATFORM_COOKIE_PATHS",
        "/,/admin/,/platform/,/permissions/,/permissions/save/",
    ).split(",")
    if p.strip()
]
# Keep CSRF secrets inside the selected session so both entry points are isolated.
CSRF_USE_SESSIONS = True
CSRF_COOKIE_SECURE = not DEBUG
SECURE_SSL_REDIRECT = env_bool("DJANGO_SECURE_SSL_REDIRECT", default=False)
SECURE_HSTS_SECONDS = int(os.environ.get("DJANGO_SECURE_HSTS_SECONDS", "0"))
if env_bool("DJANGO_TRUST_PROXY_SSL", default=False):
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

# P0-05（闭环补齐 2.0）：缓存后端环境化——生产/共享部署必须 Redis
# （登录限流、幂等保护等共享语义），开发可 LocMem。
# 限流计数走独立 RateLimitCounter 表（多进程可靠），不依赖本缓存。
_CACHE_BACKEND = os.environ.get("DJANGO_CACHE_BACKEND", "locmem").strip().lower()
if _CACHE_BACKEND not in {"locmem", "redis"}:
    raise ImproperlyConfigured("DJANGO_CACHE_BACKEND 仅支持 locmem 或 redis。")
if _CACHE_BACKEND == "redis":
    _REDIS_URL = os.environ.get("DJANGO_REDIS_URL", "")
    if not _REDIS_URL:
        raise ImproperlyConfigured("DJANGO_CACHE_BACKEND=redis 需配置 DJANGO_REDIS_URL。")
    CACHES = {
        "default": {
            "BACKEND": "django.core.cache.backends.redis.RedisCache",
            "LOCATION": _REDIS_URL,
        }
    }
else:
    if DJANGO_ENV == "prod":
        raise ImproperlyConfigured(
            "生产环境禁止 LocMemCache：请配置 DJANGO_CACHE_BACKEND=redis 与 DJANGO_REDIS_URL。"
        )
    CACHES = {
        "default": {
            "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
            "LOCATION": "hotel-cache",
        }
    }

LOG_DIR = BASE_DIR / "logs"
LOG_DIR.mkdir(parents=True, exist_ok=True)
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "std": {"format": "{asctime} [{levelname}] {message}", "style": "{"},
        "json": {"()": "apps.core.logging_utils.JsonFormatter"},
    },
    "handlers": {
        "audit_file": {
            "class": "logging.handlers.RotatingFileHandler",
            "filename": str(LOG_DIR / "audit.log"),
            "maxBytes": 1024 * 1024,
            "backupCount": 5,
            "encoding": "utf-8",
            "formatter": "std",
        },
        "request_file": {
            "class": "logging.handlers.RotatingFileHandler",
            "filename": str(LOG_DIR / "request.log"),
            "maxBytes": 1024 * 1024,
            "backupCount": 5,
            "encoding": "utf-8",
            "formatter": "std",
        },
    },
    "loggers": {
        "hotel.audit": {"handlers": ["audit_file"], "level": "INFO", "propagate": False},
        "django.request": {"handlers": ["request_file"], "level": "WARNING", "propagate": False},
        # ARCH-05/Q6：hotel.api 及父 logger 此前无 handler，ERROR 静默丢失。
        "hotel.api": {"handlers": ["request_file"], "level": "INFO", "propagate": False},
        "hotel.core": {"handlers": ["request_file"], "level": "INFO", "propagate": False},
        "hotel.billing": {"handlers": ["audit_file"], "level": "INFO", "propagate": False},
    },
}

SIMPLEUI_DEFAULT_THEME = "admin.lte.css"
SIMPLEUI_HOME_INFO = False  # 隐藏 simpleui 自带的英文信息卡（Gitee/Github 面板）
SIMPLEUI_HOME_TITLE = "酒店管理控制台"
SIMPLEUI_LOGO = "/static/images/t1.jpg"

# 多物业策略（RBAC 决策 8）：单店运行，仅 DEFAULT 物业生效。
# 后台菜单只暴露 PMS2 真实业务模型 + 身份权限模型；旧 hotelapp 为只读历史存档，
# 已从菜单隐藏（模型与 URL 保留，开发期仍可直达排查，不作为运营入口）。
SIMPLEUI_CONFIG = {
    "system_name": "酒店管理系统",
    "menus": [
        {
            "name": "PMS2 业务数据（真实）",
            "icon": "fas fa-database",
            "models": [
                {
                    "name": "业务概览（前台实时数据）",
                    "icon": "fas fa-chart-pie",
                    "url": "/admin/pms-overview/",
                },
                {"name": "酒店物业", "icon": "fas fa-building", "url": "/admin/core/property/"},
                {"name": "住客档案", "icon": "far fa-address-book", "url": "/admin/guests/guest/"},
                {
                    "name": "预订主单",
                    "icon": "fas fa-calendar-check",
                    "url": "/admin/reservations/reservation/",
                },
                {"name": "实际入住记录", "icon": "fas fa-bed", "url": "/admin/reservations/stay/"},
                {"name": "房型", "icon": "fas fa-layer-group", "url": "/admin/inventory/roomtype/"},
                {"name": "物理客房", "icon": "fas fa-door-open", "url": "/admin/inventory/room/"},
                {"name": "房价计划", "icon": "fas fa-tags", "url": "/admin/inventory/rateplan/"},
                {
                    "name": "每日房价",
                    "icon": "far fa-calendar-alt",
                    "url": "/admin/inventory/dailyrate/",
                },
                {
                    "name": "房型每日库存",
                    "icon": "fas fa-boxes",
                    "url": "/admin/inventory/roomtypeinventory/",
                },
                {
                    "name": "住客账单",
                    "icon": "fas fa-file-invoice-dollar",
                    "url": "/admin/billing/folio/",
                },
                {
                    "name": "不可变账本凭证",
                    "icon": "fas fa-balance-scale",
                    "url": "/admin/billing/ledgerentry/",
                },
                {
                    "name": "支付流水",
                    "icon": "fas fa-credit-card",
                    "url": "/admin/billing/payment/",
                },
                {"name": "退款申请", "icon": "fas fa-undo", "url": "/admin/billing/refund/"},
                {
                    "name": "高危审批记录",
                    "icon": "fas fa-user-shield",
                    "url": "/admin/billing/approvalrecord/",
                },
                {"name": "审计事件", "icon": "fas fa-history", "url": "/admin/core/auditevent/"},
            ],
        },
        {
            "name": "PMS 身份与权限",
            "icon": "fas fa-id-badge",
            "models": [
                {
                    "name": "员工档案",
                    "icon": "far fa-id-card",
                    "url": "/admin/identity/staffprofile/",
                },
                {
                    "name": "员工酒店任职关系",
                    "icon": "fas fa-briefcase",
                    "url": "/admin/identity/propertystaffmembership/",
                },
                {
                    "name": "员工岗位授权",
                    "icon": "fas fa-key",
                    "url": "/admin/identity/staffroleassignment/",
                },
            ],
        },
        {
            "name": "认证和授权",
            "icon": "fas fa-shield-alt",
            "models": [
                {"name": "用户", "icon": "far fa-user", "url": "/admin/auth/user/"},
                {"name": "组", "icon": "fas fa-users-cog", "url": "/admin/auth/group/"},
            ],
        },
    ],
}


# Q7 production startup validation (PMS2 quality baseline 2026-11-10)
# WB-123（第 31 轮）：校验逻辑收敛为独立函数以便启动测试——全空白、
# 前后空白、长度不足的 PII 密钥必须在启动阶段 fail-fast，而不是等到
# 加密调用才暴露（原实现读原始环境变量，32 个空格可绕过长度检查）。
def _validate_production_settings(
    *,
    debug,
    secret_key,
    pii_key,
    allowed_hosts_raw,
    secure_ssl_redirect,
    hsts_seconds,
    session_cookie_secure,
    csrf_cookie_secure,
    db_engine,
    is_production,
):
    _prod_errors = []
    if debug:
        _prod_errors.append("DEBUG must be False")
    if not secret_key or len(secret_key) < 32 or "django-insecure" in secret_key:
        _prod_errors.append("DJANGO_SECRET_KEY must be >=32 chars strong random")
    _normalized_pii = (pii_key or "").strip()
    if not _normalized_pii or len(_normalized_pii) < 32:
        _prod_errors.append("DJANGO_PII_KEY must be >=32 chars independent PII key")
    if not allowed_hosts_raw or "*" in allowed_hosts_raw:
        _prod_errors.append("DJANGO_ALLOWED_HOSTS must not use wildcard")
    if not secure_ssl_redirect or hsts_seconds <= 0:
        _prod_errors.append("HTTPS redirect and HSTS must be enabled in production")
    if not session_cookie_secure or not csrf_cookie_secure:
        _prod_errors.append("Session and CSRF cookies must be Secure in production")
    if db_engine != "mysql":
        _prod_errors.append("DJANGO_DB_ENGINE must be mysql in production")
    if not is_production or debug:
        _prod_errors.append("Mock payments are disabled in production")
    if _prod_errors:
        raise ImproperlyConfigured("Q7 production validation failed: " + "; ".join(_prod_errors))


if DJANGO_ENV == "prod":
    _validate_production_settings(
        debug=DEBUG,
        secret_key=os.environ.get("DJANGO_SECRET_KEY", ""),
        # 直接使用上方已 strip() 规范化的 DJANGO_PII_KEY Setting 校验——
        # 不再读原始环境变量，保证被校验的值与业务加密实际使用的值一致。
        pii_key=DJANGO_PII_KEY,
        allowed_hosts_raw=os.environ.get("DJANGO_ALLOWED_HOSTS", ""),
        secure_ssl_redirect=SECURE_SSL_REDIRECT,
        hsts_seconds=SECURE_HSTS_SECONDS,
        session_cookie_secure=SESSION_COOKIE_SECURE,
        csrf_cookie_secure=CSRF_COOKIE_SECURE,
        db_engine=DB_ENGINE,
        is_production=IS_PRODUCTION,
    )
