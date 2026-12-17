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

## بيانات تجريبية

```
python manage.py demo_data
```

ينشئ حساباً منفصلاً باسم `demo` وكلمة المرور `demo12345`، فيه 26 استبياناً وآلاف الردود. لا يمس حساباتك.

- `python manage.py demo_data --responses 3000` لعدد أكبر من الردود.
- `python manage.py demo_data --clear` لحذف كل ما أنشأه الأمر.
- الأمر مرفوض على الموقع المنشور لأن كلمة المرور معروفة، إلا مع `--force`.

## تغيير لون الموقع

ضع اللون في ملف `.env` ثم أعد تشغيل الموقع، دون `npm run build`:

```
SITE_COLOR=#1f6fb2
```

## تعديل التصميم

ملف التصميم هو `frontend/input.css`، والناتج `survey/static/survey/output.css`. بعد تعديل القوالب أو ملف التصميم:

```bash
npm run build      # أو npm run watch أثناء العمل
```

يحتاج Node 18 أو أحدث، ويثبّت حزمه بنفسه في أول مرة.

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

## النشر

انظر [DEPLOY.md](DEPLOY.md).
