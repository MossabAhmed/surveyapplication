"""Realistic sample surveys and answers, in an account of their own."""
import random
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from survey.models import (
    Answer, LikertQuestion, MatrixQuestion, MultiChoiceQuestion, RankQuestion, RatingQuestion, Response,
    SectionHeader, Survey, TextQuestion,
)

USERNAME, PASSWORD, EMAIL = "demo", "demo12345", "demo@sample.invalid"
RESPONDENT_PREFIX = "demo_"

AGREE = ["غير موافق بشدة", "غير موافق", "محايد", "موافق", "موافق بشدة"]
SATISFIED = ["غير راضٍ بشدة", "غير راضٍ", "محايد", "راضٍ", "راضٍ بشدة"]
OFTEN = ["أبداً", "نادراً", "أحياناً", "غالباً", "دائماً"]

GOOD = ["خدمة ممتازة وتعامل راقٍ، شكراً لكم.", "تجربة جميلة وسأعود مرة أخرى.", "كل شيء كان منظماً وسريعاً.",
        "الموظفون متعاونون جداً.", "استمروا على هذا المستوى 👏", "أفضل من توقعاتي بكثير."]
MIXED = ["جيد عموماً، لكن وقت الانتظار طويل.", "أتمنى زيادة ساعات العمل.", "الأسعار مناسبة والتنظيم يحتاج تحسيناً.",
         "لا توجد ملاحظات.", "أقترح إضافة تطبيق للهاتف.", "المكان جيد لكن مواقف السيارات قليلة."]
BAD = ["انتظرت أكثر من ساعة دون رد.", "لم يتم حل مشكلتي حتى الآن.", "أحتاج إلى تواصل أوضح من الإدارة.",
       "الخدمة تراجعت عن السنة الماضية."]
# Texts that break careless pages.
TRICKY = ["<b>نص</b> فيه <script>alert('x')</script> وسوم", "=SUM(A1:A9)", "كلمةطويلةجداًبدونمسافات" * 6,
          "سطر أول\nسطر ثانٍ\nسطر ثالث", "Mixed نص عربي and English 123, 45% \"quoted\"",
          "ملاحظة مفصلة: " + "أعجبني التنظيم والترتيب وسرعة الإنجاز، وأقترح توسيع الخدمة لتشمل مناطق أخرى. " * 8]

S, C, L, M, N, K, T = "section", "choice", "likert", "matrix", "number", "rank", "text"

# (title, description, state, share of the answers, options, questions)
SURVEYS = [
    ("رضا العملاء عن خدماتنا", "رأيك يساعدنا على تقديم خدمة أفضل. شكراً لوقتك.", "published", 1.0,
     {"shuffle_questions": False}, [
         (S, "عنك", "أسئلة سريعة"),
         (C, "كيف سمعت عنا؟", ["فيسبوك", "صديق", "بحث Google", "لوحة إعلانية", "أخرى"], {"allow_multiple": True}),
         (C, "كم مرة تعاملت معنا؟", ["أول مرة", "من 2 إلى 5 مرات", "أكثر من 5 مرات"], {"required": True}),
         (S, "الخدمة", ""),
         (L, "ما مدى رضاك عن الخدمة عموماً؟", SATISFIED, {"required": True}),
         (N, "قيّم سرعة الخدمة", 1, 5, "بطيئة", "سريعة"),
         (M, "قيّم الجوانب التالية", ["السعر", "الجودة", "التعامل", "النظافة"], ["ضعيف", "مقبول", "جيد", "ممتاز"], {"required": True}),
         (K, "رتّب ما يهمك أكثر", ["السعر", "السرعة", "الجودة", "قرب المكان"]),
         (S, "كلمة أخيرة", ""),
         (N, "ما احتمال أن توصي بنا لصديق؟", 0, 10, "مستحيل", "أكيد"),
         (T, "ملاحظاتك واقتراحاتك", True)]),
    ("تقييم المقرر الدراسي – الفصل الأول", "الإجابات سرية ولا تؤثر على الدرجات.", "published", 0.6,
     {"display_mode": "one_by_one", "brand_color": "#1f6fb2"}, [
         (C, "السنة الدراسية", ["الأولى", "الثانية", "الثالثة", "الرابعة"], {"required": True}),
         (L, "كانت أهداف المقرر واضحة", AGREE, {"required": True}),
         (L, "كان شرح الأستاذ مفهوماً", AGREE, {"required": True}),
         (L, "كان حجم الواجبات مناسباً", AGREE),
         (M, "قيّم مصادر التعلم", ["الكتاب", "المحاضرات المسجلة", "المعمل"], ["غير مفيد", "مفيد قليلاً", "مفيد", "مفيد جداً"]),
         (N, "التقييم العام للمقرر", 1, 10, "ضعيف", "ممتاز"),
         (T, "ما الذي تغيّره في المقرر؟", True)]),
    ("بيئة العمل والرضا الوظيفي 2026", "استبيان سنوي لموظفي الشركة.", "published", 0.35,
     {"anonymous_responses": False, "limit_one_response": True}, [
         (S, "العمل اليومي", "فكّر في آخر ثلاثة أشهر"),
         (L, "أشعر بالحماس لعملي", OFTEN), (L, "لدي الأدوات التي أحتاجها", OFTEN), (L, "حجم العمل مناسب", OFTEN),
         (S, "الفريق والإدارة", ""),
         (L, "أحصل على ملاحظات مفيدة من مديري", OFTEN), (L, "أشعر بالتقدير", OFTEN),
         (K, "رتّب ما تريد تحسينه أولاً", ["الراتب", "المرونة", "التدريب", "المكاتب", "التواصل"]),
         (C, "هل تفكر في ترك العمل خلال سنة؟", ["لا", "ربما", "نعم"], {"required": True}),
         (T, "اقتراح واحد لتحسين العمل", False)]),
    ("تجربة المرضى في العيادة", "يستغرق أقل من دقيقتين.", "published", 0.45, {"brand_color": "#b4436c"}, [
        (C, "نوع الزيارة", ["موعد مسبق", "بدون موعد", "متابعة", "طوارئ"], {"required": True}),
        (N, "قيّم وقت الانتظار", 1, 5, "طويل جداً", "قصير"),
        (L, "ما مدى رضاك عن شرح الطبيب؟", SATISFIED, {"required": True}),
        (M, "قيّم الأقسام التي زرتها", ["الاستقبال", "المختبر", "الأشعة", "الصيدلية"], ["سيئ", "جيد", "ممتاز"]),
        (T, "هل تريد إضافة شيء؟", True)]),
    ("اختيار موعد الرحلة الجماعية", "", "published", 0.08, {}, [
        (C, "أي الأيام تناسبك؟", ["الخميس", "الجمعة", "السبت"], {"allow_multiple": True, "minimum": 1, "required": True}),
        (C, "الوجهة المفضلة", ["لبدة الكبرى", "الجبل الأخضر", "غدامس", "صبراتة", "شاطئ جنزور"], {"randomize_options": True}),
        (K, "رتّب الأنشطة", ["السباحة", "الشواء", "التصوير"])]),
    ("استطلاع عادات القراءة", "دراسة عن القراءة الورقية والإلكترونية.", "archived", 0.5, {}, [
        (C, "كم كتاباً قرأت هذه السنة؟", ["لا شيء", "1-3", "4-10", "أكثر من 10"], {"required": True}),
        (C, "أنواع الكتب التي تفضلها",
         ["رواية", "تاريخ", "علوم", "دين", "سيرة ذاتية", "تطوير الذات", "شعر", "فلسفة", "اقتصاد", "سياسة", "طبخ", "تقنية", "أطفال", "سفر", "فنون"],
         {"allow_multiple": True}),
        (C, "أين تقرأ غالباً؟", ["كتاب ورقي", "هاتف", "قارئ إلكتروني", "حاسوب"]),
        (L, "أفضّل الكتاب الورقي", AGREE),
        (N, "كم ساعة تقرأ في الأسبوع؟", 0, 20, "", "")]),
    ("Website feedback", "An English survey, to check left-to-right content.", "published", 0.25, {}, [
        (N, "How easy was it to find what you needed?", 1, 7, "Very hard", "Very easy"),
        (L, "The website is fast", ["Strongly disagree", "Disagree", "Neutral", "Agree", "Strongly agree"]),
        (C, "What did you come here to do?", ["Buy", "Compare prices", "Get support", "Just browsing"], {"required": True}),
        (T, "What should we improve?", True)]),
    ("استبيان بعنوان طويل جداً لاختبار ظهور العناوين الطويلة في البطاقات والجداول وشاشة المشارك دون أن يفسد", 
     "وصف طويل كذلك. " * 25, "published", 0.12, {}, [
         (C, "سؤال بنص طويل: عند التفكير في كل تعاملاتك معنا خلال السنة الماضية، بما فيها الزيارات والمكالمات والرسائل، ما العبارة الأقرب إلى رأيك؟",
          ["كانت تجربة ممتازة في كل المرات دون استثناء، ولم أواجه أي مشكلة تستحق الذكر", "كانت جيدة غالباً مع بعض الملاحظات البسيطة التي حُلّت بسرعة", "متوسطة", "سيئة"], {"required": True}),
         (M, "قيّم مرونة المواعيد في كل فرع", ["فرع طرابلس – شارع عمر المختار", "فرع بنغازي – شارع جمال عبد الناصر", "فرع مصراتة"],
          ["غير مرن إطلاقاً", "غير مرن", "مقبول", "مرن", "مرن جداً"]),
         (T, "ملاحظات", True)]),
    ("فعالية الشركة السنوية", "سجّل رأيك بعد الفعالية.", "published", 0.0, {}, [
        (N, "قيّم الفعالية", 1, 5, "", ""), (T, "ما أفضل لحظة؟", False)]),
    ("استبيان مشتريات رمضان", "مسودة لم تُنشر بعد.", "draft", 0.0, {}, [
        (C, "أين تتسوق عادة؟", ["سوق محلي", "مركز تجاري", "الإنترنت"]), (T, "أهم ما تشتريه", False)]),
    ("فكرة استبيان فارغة", "", "draft", 0.0, {}, []),
]
TOPICS = ["المواصلات في المدينة", "خدمة الإنترنت المنزلي", "المطاعم المفضلة", "النادي الرياضي", "الحديقة العامة",
          "المكتبة الجامعية", "تطبيق الهاتف", "ورشة التصميم", "دورة اللغة الإنجليزية", "توصيل الطلبات",
          "مركز الشباب", "حفل التخرج", "السكن الجامعي", "ملتقى المبرمجين"]


class Command(BaseCommand):
    help = (f'Create the account "{USERNAME}" (password "{PASSWORD}") with many sample surveys and answers. '
            "Running it again starts over; --clear removes everything it created.")

    def add_arguments(self, parser):
        parser.add_argument("--responses", type=int, default=800, help="Answers of the largest survey (default 800).")
        parser.add_argument("--clear", action="store_true", help="Only delete the sample data.")
        parser.add_argument("--seed", type=int, default=7, help="Another number gives other answers.")
        parser.add_argument("--force", action="store_true", help="Allow it on a public site.")

    def handle(self, *args, **options):
        if not (settings.DEBUG or settings.TESTING or options["force"] or options["clear"]):
            raise CommandError("This creates an account with a known password. Add --force to do it on a public site.")
        random.seed(options["seed"])
        User = get_user_model()
        with transaction.atomic():
            # Only accounts made by this command: a real "demo" or "demo_ali" is never touched.
            ours = User.objects.filter(username=USERNAME, email=EMAIL) | User.objects.filter(
                username__regex=rf"^{RESPONDENT_PREFIX}\d{{3}}$", password="!")
            for user in ours:
                user.delete()
            if options["clear"]:
                self.stdout.write(self.style.SUCCESS("The sample data is deleted."))
                return
            if User.objects.filter(username=USERNAME).exists():
                raise CommandError(f'An account named "{USERNAME}" already exists and is not a sample. Nothing was changed.')
            owner = User.objects.create_user(USERNAME, EMAIL, PASSWORD, first_name="سالم")
            members = User.objects.bulk_create([
                User(username=f"{RESPONDENT_PREFIX}{i:03}", first_name=first, last_name=last, password="!")
                for i, (first, last) in enumerate((f, l) for f in ("محمد", "فاطمة", "أحمد", "مريم", "علي", "سارة", "خالد", "هدى", "يوسف", "نور")
                                                  for l in ("الورفلي", "المصراتي", "الزاوي", "بن عمر", "الفيتوري", "الترهوني", "القماطي", "الشريف"))])
            total = 0
            for title, description, state, share, extra, questions in self.surveys():
                survey = self.make_survey(owner, title, description, state, extra, questions)
                count = round(options["responses"] * share)
                if survey.limit_one_response:
                    count = min(count, len(members))
                total += self.answer(survey, count, members)
        self.stdout.write(self.style.SUCCESS(
            f"{owner.surveys.count()} surveys and {total} responses are ready. Log in with: {USERNAME} / {PASSWORD}"))

    def surveys(self):
        """The detailed surveys, after a page or two of small ones."""
        for i, topic in enumerate(TOPICS):
            yield (f"رأيك في {topic}", "استبيان قصير من ثلاثة أسئلة.", ["published", "archived", "draft"][i % 3 if i % 5 else 0],
                   0 if i % 3 == 2 and i % 5 else random.uniform(0.005, 0.07), {}, [
                       (L, f"ما مدى رضاك عن {topic}؟", SATISFIED, {"required": True}),
                       (N, "قيّم من 1 إلى 5", 1, 5, "سيئ", "ممتاز"), (T, "ملاحظات", False)])
        yield self.long_survey()
        yield from reversed(SURVEYS)

    def long_survey(self):
        questions = []
        for part in range(1, 7):
            questions.append((S, f"الجزء {part}", "خمس عبارات وسؤالان"))
            questions += [(L, f"العبارة {part}-{n}: أتفق مع ما ورد في هذا البند", AGREE) for n in range(1, 6)]
            questions += [(N, f"قيّم الجزء {part}", 1, 5, "", ""), (T, f"تعليق على الجزء {part}", False)]
        return ("دراسة ميدانية طويلة (42 سؤالاً)", "لاختبار الاستبيانات الكبيرة.", "published", 0.2, {}, questions)

    def make_survey(self, owner, title, description, state, extra, questions):
        survey = Survey.objects.create(
            title=title[:100], description=description.strip(), state=state, created_by=owner,
            **{"anonymous_responses": True, **extra})
        for position, spec in enumerate(questions, start=1):
            kind, label, *rest = spec
            options = rest.pop() if rest and isinstance(rest[-1], dict) else {}
            common = {"survey": survey, "label": label, "position": position, "required": options.pop("required", False)}
            if kind == S:
                SectionHeader.objects.create(**common, helper_text=rest[0])
            elif kind == C:
                minimum = options.pop("minimum", 1)
                MultiChoiceQuestion.objects.create(
                    **common, options=rest[0], the_minimum_number_of_options_to_be_selected=minimum,
                    **{"allow_multiple": False, **options})
            elif kind == L:
                LikertQuestion.objects.create(**common, options=rest[0])
            elif kind == M:
                MatrixQuestion.objects.create(**common, rows=rest[0], columns=rest[1])
            elif kind == N:
                low, high, low_label, high_label = rest
                RatingQuestion.objects.create(
                    **common, range_min=low, range_max=high, min_label=low_label, max_label=high_label)
            elif kind == K:
                RankQuestion.objects.create(**common, options=rest[0])
            elif kind == T:
                TextQuestion.objects.create(**common, is_long_answer=rest[0])
        # update() also sets the date, which save() would replace by now.
        Survey.objects.filter(pk=survey.pk).update(
            question_count=survey.real_question_count,
            last_updated=timezone.now() - timedelta(days=random.randint(3, 60), hours=random.randint(0, 20)))
        return survey

    def answer(self, survey, count, members):
        if not count:
            return 0
        questions = [q for q in survey.questions.all() if not isinstance(q, SectionHeader)]
        # Each question leans its own way, so the charts do not all look alike.
        leaning = {q.pk: random.uniform(-0.18, 0.18) for q in questions}
        now, seconds = timezone.now(), sum(q.estimated_seconds for q in questions)
        people = random.sample(members, count) if survey.limit_one_response else [None] * count
        # More answers lately, and more in the evening than at night.
        dates = sorted(
            now - timedelta(days=int(89 * random.random() ** 1.3), hours=min(23, abs(random.gauss(4, 4))), minutes=random.randrange(60))
            for _i in range(count))
        responses = [
            Response(survey=survey, respondent=person, duration_seconds=max(8, int(random.gauss(seconds, seconds * 0.35))))
            for person in people]
        Response.objects.bulk_create(responses, batch_size=500)
        answers = []
        for response, date in zip(responses, dates):
            response.created_at = date
            mood = min(1, max(0, random.betavariate(4, 2.2)))  # one person, one mood: the answers correlate
            answers += [
                Answer(response=response, question=q, answer_data=self.value(q, min(1, max(0, mood + leaning[q.pk]))))
                for q in questions]
        # created_at is set automatically on creation, hence the second step.
        Response.objects.bulk_update(responses, ["created_at"], batch_size=500)
        Answer.objects.bulk_create(answers, batch_size=1000)
        views = int(count / random.uniform(0.55, 0.92))
        Survey.objects.filter(pk=survey.pk).update(view_count=views, last_updated=dates[-1])
        return count

    @staticmethod
    def value(question, mood):
        """One answer, in the shape stored by survey/submission.py."""
        if not question.required and random.random() < 0.09:
            return ""
        near = lambda size: min(size - 1, max(0, round(random.gauss(mood * (size - 1), 0.75))))
        if isinstance(question, MultiChoiceQuestion):
            weights = [1 / (i + 1.5) for i in range(len(question.options))]
            first = random.choices(question.options, weights)[0]
            if not question.allow_multiple or random.random() < 0.45:
                return first
            chosen = {first, *random.choices(question.options, weights, k=random.randint(1, 3))}
            chosen = [o for o in question.options if o in chosen]
            return chosen if len(chosen) > 1 else chosen[0]
        if isinstance(question, LikertQuestion):
            return question.options[near(len(question.options))]
        if isinstance(question, RatingQuestion):
            return str(question.range_min + near(question.range_max - question.range_min + 1))
        if isinstance(question, MatrixQuestion):
            return {row: question.columns[near(len(question.columns))] for row in question.rows}
        if isinstance(question, RankQuestion):
            keys = {o: i + random.gauss(0, 1.3) for i, o in enumerate(question.options)}
            return {o: str(rank) for rank, o in enumerate(sorted(question.options, key=keys.get, reverse=True), start=1)}
        if random.random() < 0.5:
            return ""
        if question.is_long_answer and random.random() < 0.06:
            return random.choice(TRICKY)
        return random.choice(GOOD if mood > 0.68 else MIXED if mood > 0.42 else BAD)
