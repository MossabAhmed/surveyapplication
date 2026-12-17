"""
Django settings.

Everything that differs between machines comes from environment variables, or
from a ``.env`` file next to ``manage.py``. See ``.env.example`` for the list.
"""

import importlib.util
import os
import re
import sys
from pathlib import Path

import dj_database_url
import dotenv
from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent
TESTING = 'pytest' in sys.modules
if not TESTING:  # the tests must not depend on the local .env
    dotenv.load_dotenv(BASE_DIR / '.env')


def env_bool(name, default=False):
    value = os.environ.get(name, '').strip().lower()
    return default if not value else value in ('1', 'true', 'yes', 'on')


def env_list(name):
    return [item.strip() for item in os.environ.get(name, '').split(',') if item.strip()]


# SECURITY WARNING: never set DEBUG=True on a public site.
DEBUG = env_bool('DEBUG')

SECRET_KEY = os.environ.get('SECRET_KEY', '').strip()
if not SECRET_KEY:
    if not (DEBUG or TESTING):
        raise ImproperlyConfigured(
            "SECRET_KEY is not set. Generate one with:  python manage.py new_secret_key  "
            "and add it to the .env file or to the environment variables of your host."
        )
    SECRET_KEY = 'django-insecure-development-only-key-never-used-in-production'

# Public address of the site, without "https://". Example: myname.pythonanywhere.com
SITE_DOMAIN = (
    os.environ.get('SITE_DOMAIN') or os.environ.get('RENDER_EXTERNAL_HOSTNAME')
    or os.environ.get('VERCEL_PROJECT_PRODUCTION_URL') or ''
).strip().lower().removeprefix('https://').removeprefix('http://').rstrip('/')

# SITE_DOMAIN is allowed automatically; ALLOWED_HOSTS adds more names, comma separated.
ALLOWED_HOSTS = env_list('ALLOWED_HOSTS') + ['localhost', '127.0.0.1', '[::1]']
if SITE_DOMAIN:
    ALLOWED_HOSTS.append(SITE_DOMAIN)
if DEBUG:
    ALLOWED_HOSTS = ['*']
CSRF_TRUSTED_ORIGINS = [
    f"https://{'*' + host if host.startswith('.') else host}"
    for host in ALLOWED_HOSTS if '.' in host and host not in ('127.0.0.1',)
]

# Public sites are served over HTTPS. Set HTTPS=False only to try the production mode on http://localhost.
HTTPS = env_bool('HTTPS', default=not (DEBUG or TESTING))
SESSION_COOKIE_SECURE = HTTPS
CSRF_COOKIE_SECURE = HTTPS
SECURE_SSL_REDIRECT = env_bool('SSL_REDIRECT', default=HTTPS)
SECURE_REDIRECT_EXEMPT = [r'^healthz$']
SECURE_HSTS_SECONDS = 30 * 24 * 3600 if HTTPS else 0
if HTTPS:
    # The host ends the HTTPS connection and tells us about it with this header.
    SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
SESSION_COOKIE_AGE = 30 * 24 * 3600
X_FRAME_OPTIONS = 'DENY'
CSRF_FAILURE_VIEW = 'survey.views.csrf_failure'


# Application definition


INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'django.contrib.sites',
    'survey',
    'allauth',
    'allauth.account',
    'allauth.socialaccount',
    'allauth.socialaccount.providers.google',
]

SITE_ID = 1

# Product name shown in the pages.
SITE_NAME = os.environ.get('SITE_NAME', 'koko Survey')
# Main colour of the site as #rrggbb; empty = the colour of the design.
SITE_COLOR = os.environ.get('SITE_COLOR', '').strip().lower()
if SITE_COLOR and not re.fullmatch(r'#[0-9a-f]{6}', SITE_COLOR):
    raise ImproperlyConfigured("SITE_COLOR must look like #14787a")
# Shown on the privacy page; leave empty to hide it.
CONTACT_EMAIL = os.environ.get('CONTACT_EMAIL', '')
if CONTACT_EMAIL:
    ADMINS = [('Admin', CONTACT_EMAIL)]

SOCIALACCOUNT_PROVIDERS = {
    'google': {
        'SCOPE': [
            'profile',
            'email',
        ],
        'AUTH_PARAMS': {
            'access_type': 'online',
        }
    }
}

AUTHENTICATION_BACKENDS = [
    'django.contrib.auth.backends.ModelBackend',
    'allauth.account.auth_backends.AuthenticationBackend',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.locale.LocaleMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'survey.middleware.HtmxMessagesMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
    # Add the account middleware:
    "allauth.account.middleware.AccountMiddleware",

]

# Development-only tooling: set DEBUG_TOOLBAR=True to show it.
DEBUG_TOOLBAR = DEBUG and env_bool('DEBUG_TOOLBAR') and importlib.util.find_spec('debug_toolbar') is not None
DEBUG_TOOLBAR_CONFIG = {'SHOW_COLLAPSED': True}
if DEBUG_TOOLBAR:
    INSTALLED_APPS.insert(0, "debug_toolbar")
    MIDDLEWARE.insert(0, "debug_toolbar.middleware.DebugToolbarMiddleware")

ROOT_URLCONF = 'project.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS':  [BASE_DIR / "templates"],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'survey.context_processors.site',
            ],
        },
    },
]

WSGI_APPLICATION = 'project.wsgi.application'


# Database
# https://docs.djangoproject.com/en/5.2/ref/settings/#databases

# SQLite by default, which suits one machine with a permanent disk. On hosts whose disk is
# wiped (Render, Vercel...) set DATABASE_URL to a PostgreSQL database.
DATABASE_URL = os.environ.get('DATABASE_URL', '').strip()
if DATABASE_URL:
    DATABASES = {'default': dj_database_url.parse(DATABASE_URL, conn_max_age=60, conn_health_checks=True)}
    # Needed behind a transaction pooler (Neon "-pooler" addresses, PgBouncer).
    DATABASES['default']['DISABLE_SERVER_SIDE_CURSORS'] = True
else:
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.sqlite3',
            'NAME': os.environ.get('SQLITE_PATH') or BASE_DIR / 'db.sqlite3',
            # Writers wait for each other instead of failing with "database is locked".
            'OPTIONS': {'timeout': 20, 'transaction_mode': 'IMMEDIATE'},
        }
    }

# Shared by every server process, so that the submission limit really holds.
if not (DEBUG or TESTING):
    CACHES = {'default': {'BACKEND': 'django.core.cache.backends.db.DatabaseCache', 'LOCATION': 'django_cache'}}

# Password validation
# https://docs.djangoproject.com/en/5.2/ref/settings/#auth-password-validators

AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]


# Internationalization
# https://docs.djangoproject.com/en/5.2/topics/i18n/
from django.utils.translation import gettext_lazy as _

LANGUAGE_CODE = 'en-us'

# Dates are stored in UTC and shown in this time zone.
TIME_ZONE = os.environ.get('TIME_ZONE') or 'Africa/Tripoli'

USE_I18N = True

USE_TZ = True

LANGUAGES = [
    ('en', _('English')),
    ('ar', _('Arabic')),
]

LOCALE_PATHS = [
    BASE_DIR / 'locale',
]


# Static files (CSS, JavaScript, Images)
# https://docs.djangoproject.com/en/5.2/howto/static-files/

STATIC_URL = '/static/'
STATIC_ROOT = os.path.join(BASE_DIR, 'staticfiles')
# In production file names carry a hash of their content: browsers cache them for good and
# still fetch the new version after every update.
STORAGES = {
    'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
    'staticfiles': {'BACKEND': (
        'django.contrib.staticfiles.storage.StaticFilesStorage' if DEBUG or TESTING
        else 'survey.storage.HashedStaticFilesStorage')},
}

LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'formatters': {'line': {'format': '{asctime} {levelname} {name}: {message}', 'style': '{'}},
    'handlers': {
        'console': {
            'class': 'logging.StreamHandler',
            'formatter': 'line',
        },
    },
    'root': {
        'handlers': ['console'],
        'level': 'INFO',
    },
}


# Default primary key field type
# https://docs.djangoproject.com/en/5.2/ref/settings/#default-auto-field

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

INTERNAL_IPS = ['127.0.0.1']
AUTH_USER_MODEL = 'survey.CustomUser'

# 'none' keeps the current behaviour (no SMTP needed). Once real e-mail is configured
# (see EMAIL_HOST below) set ACCOUNT_EMAIL_VERIFICATION=optional or mandatory.
ACCOUNT_EMAIL_VERIFICATION = os.environ.get('ACCOUNT_EMAIL_VERIFICATION', 'none')
LOGIN_REDIRECT_URL = 'Dashboard'
LOGOUT_REDIRECT_URL = 'account_login'

# to skip confirmation page (all-Auth) for social login
SOCIALACCOUNT_LOGIN_ON_GET = True

# Email: SMTP when EMAIL_HOST is provided, otherwise prints emails to the console (development)
if os.environ.get('EMAIL_HOST'):
    EMAIL_BACKEND = 'django.core.mail.backends.smtp.EmailBackend'
    EMAIL_HOST = os.environ['EMAIL_HOST']
    EMAIL_PORT = int(os.environ.get('EMAIL_PORT', '587'))
    EMAIL_HOST_USER = os.environ.get('EMAIL_HOST_USER', '')
    EMAIL_HOST_PASSWORD = os.environ.get('EMAIL_HOST_PASSWORD', '')
    EMAIL_TIMEOUT = 10
    EMAIL_USE_TLS = os.environ.get('EMAIL_USE_TLS', 'True') == 'True'
    DEFAULT_FROM_EMAIL = os.environ.get('DEFAULT_FROM_EMAIL', EMAIL_HOST_USER)
else:
    EMAIL_BACKEND = 'django.core.mail.backends.console.EmailBackend'

# Max survey submissions per IP per survey: (attempts, seconds)
SURVEY_SUBMIT_RATE_LIMIT = (30, 60)


SOCIALACCOUNT_EMAIL_AUTHENTICATION = True
SOCIALACCOUNT_AUTO_SIGNUP = True
SOCIALACCOUNT_EMAIL_VERIFICATION = "none"
ACCOUNT_LOGIN_METHODS = {'username', 'email'}
ACCOUNT_SIGNUP_FIELDS = ['email*', 'username*', 'password1*', 'password2*']
ACCOUNT_UNIQUE_EMAIL = True
ACCOUNT_EMAIL_SUBJECT_PREFIX = f'[{SITE_NAME}] '
ACCOUNT_DEFAULT_HTTP_PROTOCOL = 'https' if HTTPS else 'http'

