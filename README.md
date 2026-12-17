# koko Survey

منصة استبيانات مبنية على Django وHTMX وAlpine وTailwind.

## التشغيل المحلي

يحتاج Python 3.10 أو أحدث. ملف التنسيق جاهز داخل المشروع، فلا يلزم Node للتشغيل.

```bash
python3 -m venv venv
source venv/bin/activate            # في Windows: venv\Scripts\activate
pip install -r requirements-dev.txt
cp .env.example .env                # عند عدم وجود ملف .env
python manage.py migrate
python manage.py runserver
```

ثم افتح http://127.0.0.1:8000

## تعديل التصميم

بعد تعديل القوالب أو `survey/static/survey/input.css` أعد بناء ملف التنسيق:

```bash
npm ci
npm run build      # أو npm run watch أثناء العمل
```

## الاختبارات

```bash
python -m pytest
```

## أين أجد ماذا؟

| المكان | المحتوى |
|---|---|
| `survey/views/` | الصفحات: `builder` المحرر، `respondent` المستجيب، `dashboard`، `responses`، `analytics`، `export` |
| `survey/services/` | الحسابات وتجهيز البيانات، بالتقسيم نفسه |
| `survey/question_registry.py` | تعريف أنواع الأسئلة (النموذج والفورم والأيقونة) |
| `survey/static/survey/builder.js` | المحرر: السحب والإفلات والحفظ التلقائي |
| `survey/static/vendor/` | المكتبات والخطوط بإصدارات ثابتة |

## النشر على Render

أمر البناء `./build.sh` وأمر التشغيل `gunicorn project.wsgi`.
متغيرات البيئة: `SECRET_KEY` (إلزامي)، `DATABASE_URL`، و`GOOGLE_CLIENT_ID` و`GOOGLE_CLIENT_SECRET` لتسجيل الدخول بحساب Google.
