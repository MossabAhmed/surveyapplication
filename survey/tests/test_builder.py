"""The survey editor (saving, autosave, ordering) and what respondents see."""
import base64
import io

from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse
from PIL import Image

from survey.models import (
    Answer, LikertQuestion, MatrixQuestion, MultiChoiceQuestion, Question, RankQuestion, RatingQuestion, Response,
    SectionHeader, Survey, TextQuestion,
)
from survey.services.respondent import build_pages
from .test_security_and_submission import _FormCollector, make_user


class EditorCase(TestCase):
    def setUp(self):
        self.user = make_user("editor")
        self.client.force_login(self.user)

    def make_survey(self, state="draft", count=3):
        survey = Survey.objects.create(title=f"S {state}", created_by=self.user, state=state, anonymous_responses=True)
        for i in range(1, count + 1):
            LikertQuestion.objects.create(survey=survey, label=f"Q{i}", options=["a", "b"], position=i)
        return survey

    def form_of(self, survey):
        html = self.client.get(reverse("EditSurvey", args=[survey.uuid])).content.decode()
        return _FormCollector(html)

    @staticmethod
    def card(index, label, **fields):
        data = {"question_type": "likert", "label": label, "options": '["x", "y"]', "position": index + 1, "id": ""}
        data.update(fields)
        return {f"questions-{index}-{key}": value for key, value in data.items()}

    def labels(self, survey):
        return list(survey.questions.order_by("position").values_list("label", flat=True))


class OrderingTests(EditorCase):
    def test_every_field_is_rendered_once(self):
        """A second copy of "position" outside the card used to cancel the new order."""
        collected = self.form_of(self.make_survey()).data
        repeated = [name for name, values in collected.items() if name.startswith("questions-") and len(values) > 1]
        self.assertEqual(repeated, [])

    def test_new_order_is_saved(self):
        survey = self.make_survey()
        data = self.form_of(survey).as_post()
        data.update({"questions-0-position": 3, "questions-1-position": 1, "questions-2-position": 2, "action": "save"})
        self.client.post(reverse("EditSurvey", args=[survey.uuid]), data)
        self.assertEqual(self.labels(survey), ["Q2", "Q3", "Q1"])


class SaveTests(EditorCase):
    def save(self, survey, action="save", **changes):
        data = self.form_of(survey).as_post()
        data.update(changes, action=action)
        return self.client.post(reverse("EditSurvey", args=[survey.uuid]), data)

    def test_saving_a_published_survey_keeps_it_online(self):
        survey = self.make_survey("published")
        self.assertEqual(self.save(survey, **{"questions-0-label": "Edited"}).status_code, 302)
        survey.refresh_from_db()
        self.assertEqual(survey.state, "published")
        self.assertIn("Edited", self.labels(survey))

    def test_a_published_survey_cannot_be_saved_in_a_broken_state(self):
        survey = self.make_survey("published")
        response = self.save(survey, **{"questions-0-label": "Q2"})  # duplicate question
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.labels(survey), ["Q1", "Q2", "Q3"])

    def test_invalid_question_is_returned_with_its_error(self):
        survey = self.make_survey()
        response = self.save(survey, **{"questions-0-options": "[]", "questions-1-label": "Kept text"})
        self.assertContains(response, "has-errors")
        self.assertContains(response, "Kept text")
        self.assertEqual(self.labels(survey), ["Q1", "Q2", "Q3"])

    def test_create_from_scratch_and_publish(self):
        page = self.client.get(reverse("CreateSurvey")).content.decode()
        data = _FormCollector(page).as_post()
        data.update(self.card(0, "One"), **self.card(4, "Two"), title="New", action="publish")
        response = self.client.post(reverse("CreateSurvey"), data)
        survey = Survey.objects.get(title="New")
        self.assertRedirects(response, reverse("EditSurvey", args=[survey.uuid]) + "#share", fetch_redirect_response=False)
        self.assertEqual((survey.state, survey.question_count, self.labels(survey)), ("published", 2, ["One", "Two"]))

    def test_logo_is_shrunk_and_bad_files_are_refused(self):
        survey = self.make_survey()
        picture = io.BytesIO()
        Image.new("RGB", (2000, 1000), "red").save(picture, "JPEG")
        self.save(survey, logo_file=SimpleUploadedFile("logo.jpg", picture.getvalue()), brand_color="#0D9488")
        survey.refresh_from_db()
        stored = Image.open(io.BytesIO(base64.b64decode(survey.logo.split(",")[1])))
        self.assertEqual((stored.format, stored.size), ("PNG", (320, 160)))
        self.assertEqual(survey.brand_color, "#0d9488")

        response = self.save(survey, logo_file=SimpleUploadedFile("logo.svg", b"<svg onload='alert(1)'/>"))
        self.assertEqual(response.status_code, 200)
        response = self.save(survey, brand_color="red;}</style>")
        self.assertEqual(response.status_code, 200)
        survey.refresh_from_db()
        self.assertEqual(survey.brand_color, "#0d9488")


class AutosaveTests(EditorCase):
    def post(self, url, **data):
        return self.client.post(url, data)

    def test_new_survey_is_created_once(self):
        url = reverse("autosave_new_survey")
        data = {"draft_key": "k1", "title": "Auto", **self.card(0, "One", client_key="c0")}
        first = self.post(url, **data).json()
        self.assertEqual(first["status"], "saved")
        # The reply was lost: the same request is sent again.
        second = self.post(url, **data).json()
        self.assertEqual(first, second)
        self.assertEqual((Survey.objects.count(), Question.objects.count()), (1, 1))

    def test_repeated_autosaves_update_instead_of_duplicating(self):
        survey = self.make_survey(count=1)
        data = self.form_of(survey).as_post()
        data.update(self.card(1, "New"))
        url = reverse("autosave_survey", args=[survey.uuid])
        ids = self.post(url, **data).json()["ids"]
        data.update({"questions-1-id": ids["1"], "questions-1-label": "Renamed"})
        self.post(url, **data)
        self.assertEqual(self.labels(survey), ["Q1", "Renamed"])

    def test_unfinished_question_does_not_block_the_others(self):
        survey = self.make_survey(count=2)
        data = self.form_of(survey).as_post()
        data.update({"questions-0-options": '["only one"]', "questions-0-position": 2,
                     "questions-1-label": "Changed", "questions-1-position": 1, **self.card(2, "")})
        reply = self.post(reverse("autosave_survey", args=[survey.uuid]), **data).json()
        self.assertEqual(reply["status"], "incomplete")
        self.assertEqual(sorted(reply["question_errors"]), ["0", "2"])
        self.assertEqual(self.labels(survey), ["Changed", "Q1"])
        self.assertEqual(survey.questions.get(label="Q1").options, ["a", "b"])

    def test_untitled_and_duplicate_titles(self):
        self.make_survey()  # "S draft"
        url = reverse("autosave_new_survey")
        self.assertEqual(self.post(url, title="", draft_key="a").json()["status"], "saved")
        reply = self.post(url, title="s DRAFT", draft_key="b").json()
        self.assertIn("title", reply["survey_errors"])
        self.assertEqual(Survey.objects.count(), 3)

    def test_published_and_archived_surveys_are_refused(self):
        for state in ("published", "archived"):
            survey = self.make_survey(state)
            data = self.form_of(survey).as_post()
            data["questions-0-label"] = "Sneaky"
            self.assertEqual(self.post(reverse("autosave_survey", args=[survey.uuid]), **data).status_code, 409)
            self.assertNotIn("Sneaky", self.labels(survey))

    def test_other_users_are_refused(self):
        survey = self.make_survey()
        self.client.force_login(make_user("intruder"))
        self.assertEqual(self.post(reverse("autosave_survey", args=[survey.uuid]), title="x").status_code, 404)

    def test_deletion(self):
        survey = self.make_survey(count=2)
        answered = survey.questions.get(label="Q1")
        Answer.objects.create(response=Response.objects.create(survey=survey), question=answered, answer_data="a")
        data = self.form_of(survey).as_post()
        data.update({"questions-0-DELETE": "on", "questions-1-DELETE": "on"})
        self.post(reverse("autosave_survey", args=[survey.uuid]), **data)
        self.assertEqual(self.labels(survey), ["Q1"])  # answers are only deleted by an explicit save
        data["action"] = "save"
        self.client.post(reverse("EditSurvey", args=[survey.uuid]), data)
        self.assertEqual(self.labels(survey), [])

    def test_undo_after_the_deletion_was_saved(self):
        survey = self.make_survey(count=1)
        data = self.form_of(survey).as_post()
        url = reverse("autosave_survey", args=[survey.uuid])
        self.post(url, **{**data, "questions-0-DELETE": "on"})
        self.assertEqual(self.labels(survey), [])
        self.post(url, **data)
        self.assertEqual(self.labels(survey), ["Q1"])


class RespondentTests(EditorCase):
    def test_two_matrices_with_the_same_rows_do_not_share_fields(self):
        survey = Survey.objects.create(title="M", created_by=self.user, state="published", anonymous_responses=True)
        first, second = (MatrixQuestion.objects.create(
            survey=survey, label=f"M{i}", rows=["Price", "Quality"], columns=["Good", "Bad"], position=i) for i in (1, 2))
        self.client.post(reverse("survey_submit", args=[survey.uuid]), {
            f"{first.field_name}_row1": "Good", f"{first.field_name}_row2": "Good",
            f"{second.field_name}_row1": "Bad", f"{second.field_name}_row2": "Bad"})
        self.assertEqual(first.answers.get().answer_data, {"Price": "Good", "Quality": "Good"})
        self.assertEqual(second.answers.get().answer_data, {"Price": "Bad", "Quality": "Bad"})

    def test_pages_for_both_display_modes(self):
        survey = self.make_survey("published", count=2)
        SectionHeader.objects.create(survey=survey, label="Part 2", position=3)
        TextQuestion.objects.create(survey=survey, label="Q3", position=4)
        questions = lambda: list(survey.questions.order_by("position"))
        self.assertEqual([len(p["questions"]) for p in build_pages(survey, questions())], [2, 1])
        survey.display_mode = "one_by_one"
        pages = build_pages(survey, questions())
        self.assertEqual([p["questions"][0].label for p in pages], ["Q1", "Q2", "Q3"])
        self.assertEqual([p["title"] for p in pages], ["", "", "Part 2"])
        survey.save()
        self.assertContains(self.client.get(reverse("survey_start", args=[survey.uuid])), "data-screen", count=3)

    def test_pages_render_in_arabic(self):
        """Types used to be compared through their translated names."""
        survey = Survey.objects.create(title="A", created_by=self.user, state="published", anonymous_responses=True)
        rating = RatingQuestion.objects.create(survey=survey, label="R", position=1)
        rank = RankQuestion.objects.create(survey=survey, label="K", options=["a", "b"], position=2)
        html = self.client.get(reverse("survey_start", args=[survey.uuid]), HTTP_ACCEPT_LANGUAGE="ar").content.decode()
        self.assertIn('dir="rtl"', html)
        self.assertIn(f'name="{rating.field_name}"', html)
        self.assertIn(f'name="{rank.field_name}"', html)


class DataTests(EditorCase):
    def test_delete_survey_with_every_question_type_and_answers(self):
        survey = self.make_survey(count=1)
        MultiChoiceQuestion.objects.create(survey=survey, label="m", options=["a", "b"], position=2)
        MatrixQuestion.objects.create(survey=survey, label="x", rows=["a", "b"], columns=["c", "d"], position=3)
        RatingQuestion.objects.create(survey=survey, label="r", position=4)
        RankQuestion.objects.create(survey=survey, label="k", options=["a", "b"], position=5)
        TextQuestion.objects.create(survey=survey, label="t", position=6)
        SectionHeader.objects.create(survey=survey, label="s", position=7)
        response = Response.objects.create(survey=survey)
        for question in survey.questions.all():
            Answer.objects.create(response=response, question=question, answer_data="a")
        self.client.post(reverse("DeleteSurvey", args=[survey.uuid]))
        for model in (Survey, Question, LikertQuestion, Response, Answer):
            self.assertEqual(model.objects.count(), 0, model)

    def test_titles_are_unique_per_user(self):
        self.make_survey()
        with self.assertRaises(IntegrityError), transaction.atomic():
            Survey.objects.create(title="s DRAFT", created_by=self.user)
        Survey.objects.create(title="S draft", created_by=make_user("someone"))

    def test_analytics_page_queries_do_not_grow_with_responses(self):
        survey = self.make_survey(count=2)
        url = reverse("SurveyAnalytics", args=[survey.uuid])

        def add(count):
            for _ in range(count):
                response = Response.objects.create(survey=survey)
                for question in survey.questions.all():
                    Answer.objects.create(response=response, question=question, answer_data="a")

        add(2)
        self.client.get(url)
        with self.assertNumQueries(12) as few:
            self.client.get(url)
        add(30)
        with self.assertNumQueries(len(few)):
            response = self.client.get(url)
        self.assertEqual([bar["count"] for bar in response.context["analytics_data"][0]["bars"]], [32, 0])


class BackgroundSaveTests(EditorCase):
    """Buttons of the editor save with fetch(): the answer is JSON and the page stays."""

    def send(self, survey, action="save", **changes):
        data = self.form_of(survey).as_post()
        data.update(changes, action=action)
        return self.client.post(
            reverse("EditSurvey", args=[survey.uuid]), data, headers={"Accept": "application/json"}).json()

    def test_save_and_refuse(self):
        survey = self.make_survey("published")
        reply = self.send(survey, **{"questions-0-label": "New text"})
        self.assertEqual((reply["status"], reply["autosave_url"], reply["messages"][0]["type"]), ("saved", "", "success"))
        self.assertIn("New text", self.labels(survey))
        reply = self.send(survey, **{"questions-1-options": "[]"})
        self.assertEqual((reply["status"], list(reply["question_errors"])), ("refused", ["1"]))

    def test_publish_redirects_to_the_link(self):
        survey = self.make_survey()
        reply = self.send(survey, action="publish")
        self.assertEqual((reply["status"], reply["url"][-6:]), ("redirect", "#share"))


class ProductionTests(EditorCase):
    def test_htmx_answers_carry_their_messages(self):
        survey = self.make_survey()
        url = reverse("ToggleSurveyStatus", args=[survey.uuid])
        self.assertIn('"success"', self.client.post(url, headers={"HX-Request": "true"})["HX-Trigger"])
        self.assertNotContains(self.client.get(reverse("Dashboard")), "pageMessages")

    def test_public_pages(self):
        self.client.logout()
        for name in ("healthz", "robots", "privacy", "account_login", "account_signup", "account_reset_password"):
            self.assertEqual(self.client.get(reverse(name)).status_code, 200, name)
        self.assertEqual(self.client.get("/nothing-here").status_code, 404)

    def test_account_pages(self):
        for name in ("account", "account_email", "account_change_password"):
            self.assertEqual(self.client.get(reverse(name)).status_code, 200, name)

    def test_delete_account_needs_the_password(self):
        self.user.set_password("pw-Test-123")
        self.user.save()
        self.client.force_login(self.user)
        survey = self.make_survey(count=1)
        TextQuestion.objects.create(survey=survey, label="t", position=2)
        self.client.post(reverse("delete_account"), {"confirmation": "wrong"})
        self.assertEqual(Survey.objects.count(), 1)
        self.client.post(reverse("delete_account"), {"confirmation": "pw-Test-123"})
        self.assertEqual((Survey.objects.count(), type(self.user).objects.filter(pk=self.user.pk).count()), (0, 0))

    def test_backup_can_be_restored(self):
        import tempfile
        from pathlib import Path

        from django.core.management import call_command

        survey = self.make_survey(count=1)
        RankQuestion.objects.create(survey=survey, label="k", options=["a", "b"], position=2)
        answer = Answer.objects.create(
            response=Response.objects.create(survey=survey), question=survey.questions.first(), answer_data="a")
        with tempfile.TemporaryDirectory() as folder:
            call_command("backup", dir=folder, stdout=io.StringIO())
            self.user.delete()
            call_command("loaddata", str(next(Path(folder).glob("*.json.gz"))), verbosity=0)
        self.assertEqual([type(q) for q in Question.objects.order_by("position")], [LikertQuestion, RankQuestion])
        self.assertEqual(Answer.objects.get(pk=answer.pk).question.options, ["a", "b"])
