"""Question rules, sharing, preview, export encoding, site colour and the sample data."""
from io import StringIO

from django.core.management import CommandError, call_command
from django.test import TestCase, override_settings
from django.urls import reverse

from survey.context_processors import _site_style
from survey.forms import MatrixQuestionForm, MultiChoiceQuestionForm, RatingQuestionForm
from survey.models import (
    Answer, CustomUser, LikertQuestion, Question, Response, SectionHeader, Survey, TextQuestion,
)
from survey.services.scales import scale_direction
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


class ResultPagesTests(TestCase):
    """Deleting in place, the side panel, the data grid and the report."""

    def setUp(self):
        self.user = make_user("owner")
        self.client.force_login(self.user)
        self.survey = Survey.objects.create(title="S", created_by=self.user, state="published", view_count=4)
        self.scale = LikertQuestion.objects.create(survey=self.survey, label="Scale", options=["سيئ", "عادي", "ممتاز"], position=1)
        self.text = TextQuestion.objects.create(survey=self.survey, label="Text", position=2)
        self.responses = []
        for value in ("سيئ", "ممتاز", "ممتاز"):
            response = Response.objects.create(survey=self.survey)
            Answer.objects.create(response=response, question=self.scale, answer_data=value)
            Answer.objects.create(response=response, question=self.text, answer_data="")
            self.responses.append(response)

    def get(self, name, query="", **kwargs):
        return self.client.get(reverse(name, args=[self.survey.uuid]) + query, **kwargs)

    def test_delete_redraws_the_dashboard_without_leaving_it(self):
        Survey.objects.create(title="Other", created_by=self.user)
        response = self.client.post(reverse("DeleteSurvey", args=[self.survey.uuid]), headers={"HX-Request": "true"})
        self.assertEqual(response["HX-Retarget"], "#dashboard")
        self.assertIn(str(self.survey.uuid), response["HX-Trigger"])
        self.assertIn("notify", response["HX-Trigger"])
        self.assertContains(response, "Other")
        self.assertNotIn(str(self.survey.uuid), response.content.decode())
        self.assertFalse(Response.objects.exists())

    def test_delete_works_without_htmx(self):
        self.assertRedirects(self.client.post(reverse("DeleteSurvey", args=[self.survey.uuid])), "/Dashboard")

    def test_pager_keeps_the_filters(self):
        for i in range(12):
            Survey.objects.create(title=f"رأيك {i}", created_by=self.user)
        html = self.client.get(reverse("Responses"), {"search": "رأيك", "state_filter": "draft"}).content.decode()
        self.assertRegex(html, r'href="/responses/2\?search=[^"]+&amp;state_filter=draft"')

    def test_panel_steps_between_responses(self):
        first, middle, last = self.responses
        response = self.client.get(reverse("GetResponseDetail", args=[middle.pk]))
        self.assertEqual((response.context["newer"], response.context["older"]), (last, first))
        self.assertEqual((response.context["number"], response.context["answered"]), (2, 1))

    def test_grid_rows_open_their_own_response(self):
        for query in ("", "?format=numeric", "?view=sections&size=bad"):
            table = self.get("SurveyDataGrid", query).context["tables"][0]
            self.assertEqual([row["id"] for row in table["rows"]], [r.pk for r in reversed(self.responses)])
            self.assertEqual({len(row["cells"]) for row in table["rows"]}, {len(table["columns"])})

    def test_report_figures(self):
        context = self.get("SurveyAnalytics").context
        data = context["analytics_data"][0]
        self.assertEqual([bar["count"] for bar in data["bars"]], [1, 0, 2])
        self.assertEqual(data["score"], 67)
        self.assertEqual(context["completion_rate"], 75)
        self.assertEqual(context["timeline"]["recent"], 3)
        self.assertEqual([d["value"] for d in context["highlights"]], [67, 100])  # best scale, most skipped

    def test_report_of_one_section(self):
        SectionHeader.objects.create(survey=self.survey, label="Part", position=0)
        response = self.get("SurveyAnalytics", "?section=all", headers={"HX-Request": "true"})
        self.assertNotContains(response, "<html")

    def test_scale_direction(self):
        self.assertEqual(scale_direction(["غير راضٍ", "محايد", "راضٍ"]), 1)
        self.assertEqual(scale_direction(["Strongly agree", "Neutral", "Strongly disagree"]), -1)
        self.assertEqual(scale_direction(["A", "B"]), 0)
        self.assertEqual(scale_direction(["أبداً", "أحياناً", "دائماً"]), 1)

    def test_thanks_invites_to_sign_up(self):
        self.client.logout()
        Survey.objects.update(anonymous_responses=True)
        response = self.client.post(reverse("survey_submit", args=[self.survey.uuid]), {self.scale.field_name: "ممتاز"})
        self.assertContains(response, reverse("account_signup"))

    def test_live_version_changes_with_the_responses(self):
        url = reverse("live") + f"?survey={self.survey.uuid}"
        before = self.client.get(url).json()["version"]
        self.assertContains(self.get("SurveyResponseDetail"), f'data-version="{before}"')
        self.assertContains(self.client.get(reverse("Dashboard")), "data-live=")
        self.assertEqual(self.client.get(url).json()["version"], before)
        Response.objects.create(survey=self.survey)
        self.assertNotEqual(self.client.get(url).json()["version"], before)
        self.client.force_login(make_user("other"))
        self.assertEqual(self.client.get(url).json()["version"], "0-0")
        self.client.logout()
        self.assertEqual(self.client.get(url).status_code, 401)

    def test_correlation_for_print_is_cut_in_pages(self):
        for i in range(8):
            q = LikertQuestion.objects.create(survey=self.survey, label=f"L{i}", options=["a", "b", "c"], position=5 + i)
            for n, response in enumerate(self.responses):
                Answer.objects.create(response=response, question=q, answer_data="abc"[(n + i) % 3])
        pks = [q.pk for q in self.survey.questions.all() if isinstance(q, LikertQuestion)]
        query = "?" + "&".join(f"correlation_question={pk}" for pk in pks)
        screen = self.get("correlation_table", query).context["charts"]
        printed = self.get("correlation_table", query + "&print=1").context["charts"]
        self.assertEqual((len(screen), len(printed)), (1, 3))
        self.assertTrue(all(len(block["columns"]) <= 10 and len(block["rows"]) == 27 for block in printed))
        flat = [cell for block in printed for cell in block["rows"][0]["cells"]]
        self.assertEqual(flat, screen[0]["rows"][0]["cells"])
        page = self.get("SurveyAnalytics")
        self.assertContains(page, 'name="correlation"', count=len(pks))
        self.assertContains(page, 'name="part"', count=len(pks) + 1 + 5)


class OneResponseTests(TestCase):
    def setUp(self):
        self.owner = make_user("owner")
        self.survey = Survey.objects.create(
            title="S", created_by=self.owner, state="published", limit_one_response=True, anonymous_responses=True)
        self.question = TextQuestion.objects.create(survey=self.survey, label="Q", position=1)

    def answer(self, client=None):
        return (client or self.client).post(reverse("survey_submit", args=[self.survey.uuid]), {self.question.field_name: "x"})

    def assertOne(self):
        self.assertEqual(Response.objects.count(), 1)

    def test_the_owner_answers_once_too(self):
        for anonymous in (True, False):
            Response.objects.all().delete()
            Survey.objects.update(anonymous_responses=anonymous)
            client = self.client_class()
            client.force_login(self.owner)
            self.answer(client)
            self.assertContains(client.get(reverse("survey_start", args=[self.survey.uuid])), "fa-clipboard-check")
            self.answer(client)
            self.assertOne()

    def test_signing_out_after_the_answer_does_not_allow_another(self):
        self.client.force_login(make_user("guest"))
        self.answer()
        self.assertNotIn("_auth_user_id", self.client.session)
        self.answer()
        self.assertOne()

    def test_browser_is_remembered_without_its_session(self):
        self.answer()
        del self.client.cookies["sessionid"]
        self.answer()
        self.assertOne()

    def test_limit_set_after_the_first_answer(self):
        Survey.objects.update(limit_one_response=False)
        self.answer()
        Survey.objects.update(limit_one_response=True)
        self.answer()
        self.assertOne()

    def test_two_accounts_on_one_computer(self):
        Survey.objects.update(anonymous_responses=False)
        for name in ("a", "b"):
            self.client.force_login(make_user(name))
            self.answer()
        self.assertEqual(Response.objects.count(), 2)

    def test_other_visitors_are_not_affected(self):
        self.answer()
        self.answer(self.client_class())
        self.assertEqual(Response.objects.count(), 2)
