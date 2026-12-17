"""
Regression tests for authorization, submission validation, the language-independent
question registry and the shared helpers.

They use Django's TestCase so they run both with ``python manage.py test`` and pytest.
"""
import csv
import io
import zipfile

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from django.utils import translation

from survey.models import (
    Answer, CustomUser, LikertQuestion, MatrixQuestion, MultiChoiceQuestion,
    RankQuestion, RatingQuestion, Response, SectionHeader, Survey, TextQuestion,
)
from survey.question_registry import QUESTION_TYPES, resolve_question_type
from survey.services.builder import check_survey_structure, count_orphaned_answers
from survey.services.export import csv_safe


def make_user(name):
    return CustomUser.objects.create_user(username=name, password="pass12345!", email=f"{name}@example.com")


class BaseCase(TestCase):
    def setUp(self):
        cache.clear()
        self.owner = make_user("owner")
        self.other = make_user("mallory")
        self.survey = Survey.objects.create(
            title="Owner survey", description="d", created_by=self.owner, state="published",
            anonymous_responses=True,
        )
        self.likert = LikertQuestion.objects.create(
            survey=self.survey, label="Satisfaction", options=["Good", "Bad"], position=1, required=True)
        self.rating = RatingQuestion.objects.create(
            survey=self.survey, label="Rate", range_min=1, range_max=5, position=2)


class AuthorizationTests(BaseCase):
    def test_other_user_cannot_edit_preview_or_copy(self):
        self.client.force_login(self.other)
        uuid = self.survey.uuid
        self.assertEqual(self.client.get(reverse("EditSurvey", args=[uuid])).status_code, 404)
        self.assertEqual(self.client.post(reverse("EditSurvey", args=[uuid]), {}).status_code, 404)
        self.assertEqual(self.client.get(reverse("SurveyPreview", args=[uuid])).status_code, 404)
        self.assertEqual(self.client.post(reverse("Copy", args=[uuid])).status_code, 404)
        self.assertEqual(Survey.objects.filter(created_by=self.other).count(), 0)

    def test_other_user_cannot_read_owner_data_pages(self):
        self.client.force_login(self.other)
        uuid = self.survey.uuid
        response = Response.objects.create(survey=self.survey)
        urls = [
            reverse("SurveyResponseDetail", args=[uuid]),
            reverse("SurveyAnalytics", args=[uuid]),
            reverse("SurveyDataGrid", args=[uuid]),
            reverse("export_survey_data", args=[uuid]),
            reverse("correlation_table", args=[uuid]),
            reverse("GetResponseDetail", args=[response.id]),
            reverse("DeleteSurveyConfirmModal", args=[uuid]),
        ]
        for url in urls:
            self.assertEqual(self.client.get(url).status_code, 404, url)
        self.assertEqual(self.client.post(reverse("ToggleSurveyStatus", args=[uuid])).status_code, 404)
        self.assertEqual(self.client.post(reverse("DeleteSurvey", args=[uuid])).status_code, 404)

    def test_chart_data_rejects_question_of_another_survey(self):
        mine = Survey.objects.create(title="Mine", description="d", created_by=self.other)
        self.client.force_login(self.other)
        url = reverse("GetChartData", args=[mine.uuid, self.likert.id])
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_export_requires_login(self):
        response = self.client.get(reverse("export_survey_data", args=[self.survey.uuid]))
        self.assertEqual(response.status_code, 302)
        self.assertIn("login", response["Location"])

    def test_owner_can_use_their_own_pages(self):
        self.client.force_login(self.owner)
        uuid = self.survey.uuid
        self.assertEqual(self.client.get(reverse("EditSurvey", args=[uuid])).status_code, 200)
        self.assertEqual(self.client.get(reverse("SurveyPreview", args=[uuid])).status_code, 200)
        self.assertEqual(self.client.get(reverse("SurveyAnalytics", args=[uuid])).status_code, 200)
        self.assertEqual(self.client.get(reverse("Dashboard")).status_code, 200)
        self.assertEqual(self.client.get(reverse("Responses")).status_code, 200)

    def test_preview_back_url_must_be_local(self):
        self.client.force_login(self.owner)
        url = reverse("SurveyPreview", args=[self.survey.uuid])
        for evil in ("javascript:alert(1)", "//evil.example/x", "https://evil.example/"):
            response = self.client.get(url, {"back_url": evil})
            self.assertEqual(response.context["back_url"], "/Dashboard", evil)
        ok = self.client.get(url, {"back_url": "/CreateSurvey/abc/"})
        self.assertEqual(ok.context["back_url"], "/CreateSurvey/abc/")


class CopySurveyTests(BaseCase):
    def test_copy_requires_post(self):
        self.client.force_login(self.owner)
        self.assertEqual(self.client.get(reverse("Copy", args=[self.survey.uuid])).status_code, 405)

    def test_copy_creates_draft_with_questions_and_settings(self):
        self.survey.shuffle_questions = True
        self.survey.limit_one_response = True
        self.survey.save()
        self.client.force_login(self.owner)

        response = self.client.post(reverse("Copy", args=[self.survey.uuid]))
        copy = Survey.objects.exclude(pk=self.survey.pk).get()

        self.assertRedirects(response, reverse("EditSurvey", args=[copy.uuid]))
        self.assertEqual(copy.state, "draft")
        self.assertEqual(copy.title, "Copy of Owner survey")
        self.assertTrue(copy.shuffle_questions and copy.anonymous_responses and copy.limit_one_response)
        self.assertEqual(copy.questions.count(), 2)
        self.assertEqual(self.survey.questions.count(), 2)  # original untouched
        copied_likert = copy.questions.instance_of(LikertQuestion).get()
        self.assertEqual(copied_likert.options, ["Good", "Bad"])

    def test_copy_titles_stay_unique(self):
        self.client.force_login(self.owner)
        for _ in range(3):
            self.client.post(reverse("Copy", args=[self.survey.uuid]))
        titles = sorted(Survey.objects.exclude(pk=self.survey.pk).values_list("title", flat=True))
        self.assertEqual(titles, ["Copy of Owner survey", "Copy of Owner survey (2)", "Copy of Owner survey (3)"])


class SubmissionTests(BaseCase):
    def submit(self, data, survey=None, client=None):
        """``question_1`` / ``question_2`` in ``data`` stand for the two questions of BaseCase."""
        client = client or self.client
        names = {"question_1": self.likert.field_name, "question_2": self.rating.field_name}
        data = {names[key]: value for key, value in data.items()}
        return client.post(reverse("survey_submit", args=[(survey or self.survey).uuid]), data)

    def test_valid_submission_is_stored(self):
        response = self.submit({"question_1": "Good", "question_2": "4"})
        self.assertEqual(response.status_code, 200)
        stored = Response.objects.get(survey=self.survey)
        answers = {a.question_id: a.answer_data for a in stored.answers.all()}
        self.assertEqual(answers, {self.likert.id: "Good", self.rating.id: "4"})

    def test_missing_required_answer_stores_nothing(self):
        response = self.submit({"question_2": "4"})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Response.objects.count(), 0)
        self.assertEqual(Answer.objects.count(), 0)

    def test_invalid_values_are_rejected(self):
        bad_payloads = [
            {"question_1": "<script>x</script>", "question_2": "3"},
            {"question_1": "Good", "question_2": "9999"},
            {"question_1": "Good", "question_2": "abc"},
            {"question_1": "Good", "question_2": "0"},
        ]
        for payload in bad_payloads:
            self.assertEqual(self.submit(payload).status_code, 302, payload)
        self.assertEqual(Response.objects.count(), 0)

    def test_optional_questions_may_be_skipped(self):
        self.assertEqual(self.submit({"question_1": "Bad"}).status_code, 200)
        answer = Answer.objects.get(question=self.rating)
        self.assertEqual(answer.answer_data, "")

    def test_get_does_not_crash(self):
        response = self.client.get(reverse("survey_submit", args=[self.survey.uuid]))
        self.assertEqual(response.status_code, 302)

    def test_draft_and_archived_surveys_do_not_accept_responses(self):
        for state in ("draft", "archived"):
            self.survey.state = state
            self.survey.save()
            self.assertEqual(self.submit({"question_1": "Good"}).status_code, 404)
        self.assertEqual(Response.objects.count(), 0)

    def test_login_required_when_not_anonymous(self):
        self.survey.anonymous_responses = False
        self.survey.save()
        response = self.submit({"question_1": "Good"})
        self.assertEqual(response.status_code, 302)
        self.assertIn("login", response["Location"])
        self.assertEqual(Response.objects.count(), 0)

    def test_owner_stays_logged_in_but_respondents_are_logged_out(self):
        self.survey.anonymous_responses = False
        self.survey.save()

        self.client.force_login(self.owner)
        self.assertEqual(self.submit({"question_1": "Good"}).status_code, 200)
        self.assertIn("_auth_user_id", self.client.session)

        self.client.force_login(self.other)
        self.assertEqual(self.submit({"question_1": "Good"}).status_code, 200)
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertEqual(Response.objects.filter(respondent=self.other).count(), 1)

    def test_visiting_does_not_touch_last_updated(self):
        before = Survey.objects.get(pk=self.survey.pk).last_updated
        self.client.get(reverse("survey_start", args=[self.survey.uuid]))
        self.client.get(reverse("survey_start", args=[self.survey.uuid]))
        after = Survey.objects.get(pk=self.survey.pk)
        self.assertEqual(after.view_count, 1)  # a reload is not a new visitor
        self.assertEqual(after.last_updated, before)

    def test_completion_time_is_recorded(self):
        self.client.get(reverse("survey_start", args=[self.survey.uuid]))
        self.submit({"question_1": "Good"})
        stored = Response.objects.get()
        self.assertIsNotNone(stored.duration_seconds)
        self.assertNotEqual(self.survey.get_avg_response_time(), "N/A")

    def test_limit_one_response_for_anonymous_session(self):
        self.survey.limit_one_response = True
        self.survey.save()
        self.submit({"question_1": "Good"})
        self.submit({"question_1": "Bad"})
        self.assertEqual(Response.objects.count(), 1)

    def test_limit_one_response_for_logged_in_respondent(self):
        self.survey.limit_one_response = True
        self.survey.anonymous_responses = False
        self.survey.save()
        for _ in range(2):
            self.client.force_login(self.other)
            self.submit({"question_1": "Good"})
        self.assertEqual(Response.objects.filter(respondent=self.other).count(), 1)

    def test_without_limit_multiple_responses_are_allowed(self):
        self.submit({"question_1": "Good"})
        self.submit({"question_1": "Good"})
        self.assertEqual(Response.objects.count(), 2)

    def test_submission_rate_limit(self):
        from django.test import override_settings
        with override_settings(SURVEY_SUBMIT_RATE_LIMIT=(2, 60)):
            codes = [self.submit({"question_1": "Good"}).status_code for _ in range(3)]
        self.assertEqual(codes, [200, 200, 429])


class QuestionTypeValidationTests(BaseCase):
    def setUp(self):
        super().setUp()
        self.survey = Survey.objects.create(
            title="All types", description="d", created_by=self.owner, state="published",
            anonymous_responses=True,
        )
        self.multi = MultiChoiceQuestion.objects.create(
            survey=self.survey, label="Pick", options=["A", "B", "C"], allow_multiple=True,
            the_minimum_number_of_options_to_be_selected=2, position=1)
        self.single = MultiChoiceQuestion.objects.create(
            survey=self.survey, label="Pick one", options=["X", "Y"], allow_multiple=False, position=2)
        self.matrix = MatrixQuestion.objects.create(
            survey=self.survey, label="Grid", rows=["R1", "R2"], columns=["Low", "High"],
            required=True, position=3)
        self.rank = RankQuestion.objects.create(
            survey=self.survey, label="Rank", options=["A", "B", "C"], position=4)
        self.text = TextQuestion.objects.create(
            survey=self.survey, label="Why", min_length=3, max_length=10, position=5)

    def ok_payload(self, **overrides):
        data = {
            "question_1": ["A", "B"], "question_2": "X",
            "R1_row1": "Low", "R2_row2": "High",
            "question_4": ["C", "A", "B"], "question_5": "fine",
        }
        data.update(overrides)
        return data

    def post(self, data):
        names = {
            "question_1": self.multi.field_name, "question_2": self.single.field_name,
            "R1_row1": f"{self.matrix.field_name}_row1", "R2_row2": f"{self.matrix.field_name}_row2",
            "question_4": self.rank.field_name, "question_5": self.text.field_name,
        }
        data = {names[key]: value for key, value in data.items()}
        return self.client.post(reverse("survey_submit", args=[self.survey.uuid]), data)

    def test_valid_payload(self):
        self.assertEqual(self.post(self.ok_payload()).status_code, 200)
        answers = {a.question_id: a.answer_data for a in Answer.objects.all()}
        self.assertEqual(answers[self.multi.id], ["A", "B"])
        self.assertEqual(answers[self.single.id], "X")
        self.assertEqual(answers[self.matrix.id], {"R1": "Low", "R2": "High"})
        # Highest score goes to the top-ranked option (unchanged convention)
        self.assertEqual(answers[self.rank.id], {"B": "1", "A": "2", "C": "3"})

    def test_rejections(self):
        cases = {
            "unknown option": self.ok_payload(question_1=["A", "Z"]),
            "below minimum selections": self.ok_payload(question_1=["A"]),
            "single choice with two values": self.ok_payload(question_2=["X", "Y"]),
            "matrix row missing (required)": self.ok_payload(R2_row2=""),
            "matrix bad column": self.ok_payload(R1_row1="Medium"),
            "rank with duplicates": self.ok_payload(question_4=["A", "A", "B"]),
            "rank incomplete": self.ok_payload(question_4=["A", "B"]),
            "text too short": self.ok_payload(question_5="ab"),
            "text too long": self.ok_payload(question_5="x" * 11),
        }
        for name, payload in cases.items():
            self.assertEqual(self.post(payload).status_code, 302, name)
        self.assertEqual(Response.objects.count(), 0)


class QuestionRegistryTests(TestCase):
    def test_every_type_resolves_by_key_english_and_every_language(self):
        from django.conf import settings
        for spec in QUESTION_TYPES:
            self.assertIs(resolve_question_type(spec.type_key), spec)
            self.assertIs(resolve_question_type(spec.english_name), spec)
            for code, _label in settings.LANGUAGES:
                with translation.override(code):
                    translated = str(spec.model.NAME)
                self.assertIs(resolve_question_type(translated), spec, (spec.type_key, code, translated))

    def test_unknown_or_empty_values(self):
        self.assertIsNone(resolve_question_type(""))
        self.assertIsNone(resolve_question_type(None))
        self.assertIsNone(resolve_question_type("Nonsense Question"))

    def test_add_question_endpoint_accepts_translated_names(self):
        user = make_user("builder")
        self.client.force_login(user)
        for lang in ("en", "ar"):
            for spec in QUESTION_TYPES:
                with translation.override(lang):
                    name = str(spec.model.NAME)
                response = self.client.post(
                    reverse("add_question"), {"question_type": name, "index": 0})
                self.assertEqual(response.status_code, 200, (lang, name))
        bad = self.client.post(reverse("add_question"), {"question_type": "???", "index": 0})
        self.assertEqual(bad.status_code, 400)


class HelperTests(BaseCase):
    def test_check_survey_structure(self):
        self.assertEqual(check_survey_structure([]), "no_questions")
        self.assertEqual(check_survey_structure([(True, "S1")]), "no_questions")
        self.assertEqual(check_survey_structure([(True, "S1"), (False, "Q1"), (True, "S2")]), "empty_section")
        self.assertEqual(check_survey_structure([(True, "S1"), (True, "S2"), (False, "Q1")]), "empty_section")
        self.assertEqual(check_survey_structure([(False, "Q"), (False, " q ")]), "duplicates")
        self.assertIsNone(check_survey_structure([(True, "S1"), (False, "Q1"), (True, "S2"), (False, "Q2")]))

    def test_csv_safe(self):
        self.assertEqual(csv_safe("=SUM(A1)"), "'=SUM(A1)")
        self.assertEqual(csv_safe("+cmd"), "'+cmd")
        self.assertEqual(csv_safe("@x"), "'@x")
        self.assertEqual(csv_safe("-5"), "-5")
        self.assertEqual(csv_safe("hello"), "hello")
        self.assertEqual(csv_safe(3), 3)

    def test_count_orphaned_answers(self):
        r = Response.objects.create(survey=self.survey)
        Answer.objects.create(response=r, question=self.likert, answer_data="Good")
        self.assertEqual(count_orphaned_answers(self.survey), 0)
        self.likert.options = ["Great", "Bad"]
        self.likert.save()
        self.assertEqual(count_orphaned_answers(self.survey), 1)

    def test_unique_answer_per_response_and_question(self):
        from django.db import IntegrityError, transaction
        r = Response.objects.create(survey=self.survey)
        Answer.objects.create(response=r, question=self.likert, answer_data="Good")
        with self.assertRaises(IntegrityError), transaction.atomic():
            Answer.objects.create(response=r, question=self.likert, answer_data="Bad")


class ExportTests(BaseCase):
    def test_csv_formula_injection_is_neutralised_and_filename_is_safe(self):
        self.survey.title = "استبيان رضا"
        self.survey.save()
        text = TextQuestion.objects.create(survey=self.survey, label="Comment", position=3)
        r = Response.objects.create(survey=self.survey)
        Answer.objects.create(response=r, question=self.likert, answer_data="Good")
        Answer.objects.create(response=r, question=text, answer_data='=HYPERLINK("http://evil")')

        self.client.force_login(self.owner)
        response = self.client.get(reverse("export_survey_data", args=[self.survey.uuid]), {"format": "raw"})
        self.assertEqual(response.status_code, 200)
        self.assertIn("attachment", response["Content-Disposition"])
        rows = list(csv.reader(io.StringIO(response.content.decode("utf-8"))))
        flat = [cell for row in rows for cell in row]
        self.assertIn("'=HYPERLINK(\"http://evil\")", flat)
        self.assertNotIn('=HYPERLINK("http://evil")', flat)

    def test_sections_zip_has_unique_names(self):
        survey = Survey.objects.create(title="Sections", description="d", created_by=self.owner, state="published")
        for pos, title in enumerate(["Same", "Same"], start=1):
            SectionHeader.objects.create(survey=survey, label=title, position=pos * 10)
            TextQuestion.objects.create(survey=survey, label=f"Q{pos}", position=pos * 10 + 1)
        self.client.force_login(self.owner)
        response = self.client.post(reverse("export_survey_data", args=[survey.uuid]),
                                    {"format": "raw", "view": "sections"})
        self.assertEqual(response.status_code, 200)
        names = zipfile.ZipFile(io.BytesIO(response.content)).namelist()
        self.assertEqual(len(names), len(set(names)))


class _FormCollector:
    """Collects the fields a browser would submit from a rendered HTML form."""

    def __init__(self, html_text):
        import html
        from html.parser import HTMLParser
        outer = self
        self.data = {}

        class Parser(HTMLParser):
            textarea = None
            select = None
            buffer = ""

            def handle_starttag(self, tag, attrs):
                a = dict(attrs)
                name = a.get("name")
                if tag == "input" and name:
                    kind = a.get("type", "text")
                    if kind in ("checkbox", "radio"):
                        if "checked" in a:
                            outer.data.setdefault(name, []).append(a.get("value", "on"))
                    elif kind != "submit":
                        outer.data.setdefault(name, []).append(a.get("value", ""))
                elif tag == "textarea" and name:
                    self.textarea, self.buffer = name, ""
                elif tag == "select" and name:
                    self.select = name
                elif tag == "option" and self.select and "selected" in a:
                    outer.data.setdefault(self.select, []).append(a.get("value", ""))

            def handle_data(self, data):
                if self.textarea:
                    self.buffer += data

            def handle_endtag(self, tag):
                if tag == "textarea" and self.textarea:
                    outer.data[self.textarea] = [html.unescape(self.buffer).strip("\n")]
                    self.textarea = None
                if tag == "select":
                    self.select = None

        Parser().feed(html_text)

    def as_post(self):
        return {k: (v[-1] if len(v) == 1 else v) for k, v in self.data.items()}


class BuilderRoundTripTests(TestCase):
    """Saving / publishing through the real rendered form (what the browser submits)."""

    def setUp(self):
        self.owner = make_user("builder")
        self.client.force_login(self.owner)
        self.survey = Survey.objects.create(title="RT", description="d", created_by=self.owner, state="draft")
        SectionHeader.objects.create(survey=self.survey, label="Sec", position=0)
        LikertQuestion.objects.create(survey=self.survey, label="Q one", options=["a", "b"], position=1)
        RatingQuestion.objects.create(survey=self.survey, label="Q two", range_min=1, range_max=5, position=2)
        self.url = reverse("EditSurvey", args=[self.survey.uuid])

    def post_form(self, action, mutate=None):
        form = _FormCollector(self.client.get(self.url).content.decode()).as_post()
        form["action"] = action
        if mutate:
            mutate(form)
        return self.client.post(self.url, form)

    def test_save_draft_then_publish(self):
        self.assertEqual(self.post_form("save_draft").status_code, 302)
        self.survey.refresh_from_db()
        self.assertEqual(self.survey.state, "draft")

        self.post_form("publish")
        self.survey.refresh_from_db()
        self.assertEqual(self.survey.state, "published")
        self.assertEqual(self.survey.questions.count(), 3)
        self.assertEqual(self.survey.question_count, 2)

    def test_duplicate_questions_block_publishing(self):
        def make_duplicate(form):
            for key, value in form.items():
                if key.endswith("-label") and value == "Q one":
                    form[key] = "q TWO"
        self.post_form("publish", make_duplicate)
        self.survey.refresh_from_db()
        self.assertEqual(self.survey.state, "draft")

    def test_limit_one_response_toggle_is_saved(self):
        self.post_form("save_draft", lambda form: form.update(limit_one_response="on"))
        self.survey.refresh_from_db()
        self.assertTrue(self.survey.limit_one_response)

    def test_edit_page_renders_in_arabic(self):
        response = self.client.get(self.url, HTTP_ACCEPT_LANGUAGE="ar")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'name="limit_one_response"')
