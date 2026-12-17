"""Question rules, sharing, preview, export encoding, site colour and the sample data."""
from io import StringIO

from django.core.management import CommandError, call_command
from django.test import TestCase, override_settings
from django.urls import reverse

from survey.context_processors import _site_style
from survey.forms import MatrixQuestionForm, MultiChoiceQuestionForm, RatingQuestionForm
from survey.models import Answer, CustomUser, Question, Response, Survey, TextQuestion
from .test_security_and_submission import make_user


class QuestionRulesTests(TestCase):
    def errors(self, form, **data):
        errors = form({"label": "Q", "position": 1, **data}).errors
        # Filled in by the page, not by the author.
        return {k: v for k, v in errors.items() if k not in ("question_type", "polymorphic_ctype")}

    def choice(self, options='["a", "b"]', minimum="1", **data):
        return self.errors(
            MultiChoiceQuestionForm, options=options, the_minimum_number_of_options_to_be_selected=minimum, **data)

    def test_one_message_for_missing_options(self):
        self.assertEqual([len(m) for m in self.choice("[]").values()], [1])
        self.assertEqual(len(self.choice('["a"]')["options"]), 1)
        self.assertIn("rows", self.errors(MatrixQuestionForm, rows="[]", columns='["1", "2"]'))

    def test_repeated_option_is_named(self):
        self.assertIn("Yes", self.choice('["yes", "no", "Yes"]')["options"][0])

    def test_minimum_may_equal_the_number_of_options(self):
        name = "the_minimum_number_of_options_to_be_selected"
        self.assertFalse(self.choice(minimum="2", allow_multiple="on"))
        self.assertIn(name, self.choice(minimum="3", allow_multiple="on"))
        self.assertIn(name, self.choice(minimum="0", allow_multiple="on"))

    def test_hidden_minimum_never_blocks_a_single_choice(self):
        self.assertFalse(self.choice(minimum="9"))
        self.assertFalse(self.choice(minimum=""))

    def test_rating_range(self):
        self.assertFalse(self.errors(RatingQuestionForm, range_min=0, range_max=10))
        self.assertTrue(self.errors(RatingQuestionForm, range_min=5, range_max=5))


class SharingTests(TestCase):
    def setUp(self):
        self.user = make_user("owner")
        self.survey = Survey.objects.create(title="استبيان & more", created_by=self.user, state="published", anonymous_responses=True)
        self.question = TextQuestion.objects.create(survey=self.survey, label="سؤال", position=1)
        self.client.force_login(self.user)

    def url(self, name):
        return reverse(name, args=[self.survey.uuid])

    def test_share_dialog(self):
        self.assertContains(self.client.get(self.url("share_survey")), f'data-qr="http://testserver{self.url("survey_start")}"')
        Survey.objects.update(state="draft")
        self.assertNotContains(self.client.get(self.url("share_survey")), "data-qr")

    def test_only_the_owner_can_open_it(self):
        self.client.force_login(make_user("other"))
        self.assertEqual(self.client.get(self.url("share_survey")).status_code, 404)

    def test_preview_can_be_embedded_in_this_site_only(self):
        response = self.client.get(self.url("SurveyPreview") + "?embedded=1")
        self.assertEqual(response["X-Frame-Options"], "SAMEORIGIN")
        self.assertNotContains(response, "respondent-bar")
        self.assertContains(self.client.get(self.url("SurveyPreview")), "respondent-bar")

    def test_views_count_visitors_only(self):
        self.client.get(self.url("survey_start"))
        self.client.logout()
        self.client.get(self.url("survey_start"), headers={"user-agent": "WhatsApp/2.2"})
        self.assertEqual(Survey.objects.get().view_count, 0)
        self.client.get(self.url("survey_start"), headers={"user-agent": "Firefox"})
        self.assertEqual(Survey.objects.get().view_count, 0)  # same session as above
        self.client_class().get(self.url("survey_start"), headers={"user-agent": "Firefox"})
        self.assertEqual(Survey.objects.get().view_count, 1)

    def test_csv_opens_in_excel_and_report_lists_texts(self):
        Answer.objects.create(response=Response.objects.create(survey=self.survey), question=self.question, answer_data="رأي مكتوب")
        export = self.client.get(self.url("export_survey_data") + "?format=raw")
        content = b"".join(export) if export.streaming else export.content
        self.assertTrue(content.startswith(b"\xef\xbb\xbf"))
        self.assertIn("رأي مكتوب", content.decode())
        self.assertContains(self.client.get(self.url("SurveyAnalytics")), "رأي مكتوب")


class SiteColourTests(TestCase):
    def test_colour_and_readable_text(self):
        with override_settings(SITE_COLOR=""):
            self.assertEqual(_site_style(), "")
        with override_settings(SITE_COLOR="#ffee00"):
            self.assertIn("--color-primary:#ffee00;--color-primary-content:#111827", _site_style())


class DemoDataTests(TestCase):
    def test_create_again_and_clear(self):
        mine = Survey.objects.create(title="Mine", created_by=make_user("real"))
        for _i in range(2):
            call_command("demo_data", responses=12, stdout=StringIO())
        demo = CustomUser.objects.get(username="demo")
        self.assertGreater(demo.surveys.count(), 20)
        self.client.force_login(demo)
        for survey in demo.surveys.all():
            for name in ("EditSurvey", "SurveyAnalytics", "SurveyDataGrid", "SurveyResponseDetail", "SurveyPreview"):
                if name == "SurveyPreview" and not survey.questions.exists():
                    continue
                self.assertEqual(self.client.get(reverse(name, args=[survey.uuid])).status_code, 200, (name, survey.title))
        call_command("demo_data", clear=True, stdout=StringIO())
        self.assertEqual(list(Survey.objects.all()), [mine])
        self.assertEqual((CustomUser.objects.count(), Question.objects.count(), Answer.objects.count()), (1, 0, 0))

    def test_real_accounts_with_similar_names_are_kept(self):
        make_user("demo")
        make_user("demo_ali")
        with self.assertRaises(CommandError):
            call_command("demo_data", responses=5, stdout=StringIO())
        call_command("demo_data", clear=True, stdout=StringIO())
        self.assertEqual(CustomUser.objects.count(), 2)
