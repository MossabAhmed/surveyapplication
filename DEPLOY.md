# نشر الموقع

قبل أي نشر، على جهازك: `npm run build` إذا غيّرت التصميم، ثم `python -m pytest`.

| | PythonAnywhere | Render مع Neon |
|---|---|---|
| قاعدة البيانات | SQLite على قرص دائم | PostgreSQL من Neon |
| يحتاج GitHub | لا | نعم |
| سرعة أول زيارة | فورية | نحو دقيقة بعد 15 دقيقة خمول |
| الصيانة | تمديد الموقع كل شهر | لا شيء |

## أ) PythonAnywhere

في كل ما يلي ضع اسم المستخدم الخاص بك مكان `USER`.

1. أنشئ حساباً مجانياً (Beginner) في pythonanywhere.com.
2. من تبويب **Files** ارفع `survey-application.zip`.
3. من تبويب **Consoles** افتح **Bash**، وتأكد من الإصدار المتاح بالأمر `python3 --version` (المطلوب 3.10 أو أحدث)، ثم نفّذ:

   ```bash
   unzip survey-application.zip && rm survey-application.zip
   cd survey-application
   python3 -m venv venv
   source venv/bin/activate
   pip install --no-cache-dir -r requirements.txt
   echo "SECRET_KEY=$(DEBUG=True python manage.py new_secret_key)" > .env
   echo "SITE_DOMAIN=USER.pythonanywhere.com" >> .env
   python manage.py deploy
   python manage.py createsuperuser
   ```

4. من تبويب **Web**: ‏Add a new web app ← **Manual configuration** (وليس Django) ← إصدار Python نفسه الذي ظهر في الخطوة 3.
5. في الصفحة نفسها:
   - Source code: `/home/USER/survey-application`
   - Virtualenv: `/home/USER/survey-application/venv`
   - فعّل **Force HTTPS**.
6. افتح رابط **WSGI configuration file**، واحذف كل محتواه، وضع مكانه:

   ```python
   import os
   import sys

   sys.path.insert(0, "/home/USER/survey-application")
   os.environ["DJANGO_SETTINGS_MODULE"] = "project.settings"

   from django.core.wsgi import get_wsgi_application
   application = get_wsgi_application()
   ```

7. اضغط **Reload** ثم افتح `https://USER.pythonanywhere.com`.

كل شهر: ادخل إلى تبويب Web واضغط زر التمديد، وإلا توقف الموقع.

## ب) Render مع Neon

1. في neon.com أنشئ مشروعاً مجانياً، وانسخ رابط الاتصال (يبدأ بـ `postgresql://`).
2. أنشئ مستودعاً خاصاً (Private) وفارغاً في GitHub، ثم من مجلد المشروع:

   ```bash
   git add -A
   git commit -m "Ready for production"
   git push
   ```

   إذا لم يكن المشروع مرتبطاً بالمستودع بعد: `git init`، ثم `git remote add origin رابط-المستودع`، ثم `git push -u origin HEAD`.
3. في render.com: ‏New ← **Blueprint** ← اختر المستودع. سيقرأ Render ملف `render.yaml` ويطلب `DATABASE_URL`: ضع رابط Neon. اترك حقول Google فارغة إن لم تستخدمها.
4. لإنشاء حساب المدير أضف في **Environment**: ‏`DJANGO_SUPERUSER_USERNAME` و`DJANGO_SUPERUSER_EMAIL` و`DJANGO_SUPERUSER_PASSWORD`، ثم أعد النشر، ثم احذف كلمة المرور من هناك.

## استضافة أخرى

- **تدعم Docker:** ملف `Dockerfile` جاهز. اضبط `SECRET_KEY` و`SITE_DOMAIN` و`DATABASE_URL`.
- **تنشر من Git:** أمر البناء `./build.sh`، وأمر التشغيل `gunicorn project.wsgi`.
- إذا ظهر "too many redirects" فأضف `SSL_REDIRECT=False`.
- رابط فحص الحالة: `/healthz`.

## إعدادات اختيارية

كلها في `.env` أو في متغيرات البيئة، وقائمتها الكاملة في `.env.example`.

- **الدخول بحساب Google:** في Google Cloud أضف إلى Authorized redirect URIs العنوان
  `https://عنوان-موقعك/accounts/google/login/callback/`، ثم ضع المفتاحين ونفّذ `python manage.py deploy`.
- **استعادة كلمة المرور:** تحتاج `EMAIL_HOST` وبقية حقول البريد. خطة Render المجانية تحظر المنافذ 25 و465 و587، فاستخدم مزوداً يوفر منفذاً آخر مثل 2525.

- `SITE_COLOR`: لون الموقع مثل `#14787a`.
- `TIME_ZONE`: المنطقة الزمنية للتواريخ، والافتراضي `Africa/Tripoli`.

## بعد النشر

| المهمة | الأمر |
|---|---|
| تركيب نسخة جديدة | ارفع الملفات، ثم `python manage.py deploy`، ثم Reload |
| نسخة احتياطية | `python manage.py backup` (تُحفظ في مجلد `backups`) |
| استعادتها في قاعدة فارغة | `python manage.py migrate` ثم `python manage.py loaddata backups/اسم-الملف` |

نقل بياناتك من جهازك إلى الموقع: نفّذ `backup` على جهازك، وارفع الملف الناتج، ثم نفّذ `loaddata` هناك قبل إنشاء أي حساب.
