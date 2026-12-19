"""How a survey is laid out for the person answering it."""
import random

from survey.models import LikertQuestion, MultiChoiceQuestion, SectionHeader
from .scales import scale_steps


def build_pages(survey, questions):
    """
    Split the questions into the screens shown to the respondent.

    One screen per section, or one per question when the survey uses the
    "one question per screen" mode. Each screen is a dict with ``title``,
    ``description``, ``section_number`` and ``questions``; every question gets
    ``visual_index`` and, for choices, ``display_options``.
    """
    sections = [{"title": "", "description": "", "questions": []}]
    for question in questions:
        if isinstance(question, SectionHeader):
            sections.append({"title": question.label, "description": question.helper_text, "questions": []})
        else:
            sections[-1]["questions"].append(question)
    sections = [section for section in sections if section["questions"]]

    pages, number = [], 0
    for section_number, section in enumerate(sections, start=1):
        if survey.shuffle_questions:
            random.shuffle(section["questions"])
        section["section_number"] = section_number
        for question in section["questions"]:
            number += 1
            question.visual_index = number
            if isinstance(question, LikertQuestion):
                question.steps = scale_steps(question.options)
            if isinstance(question, MultiChoiceQuestion):
                question.display_options = list(question.options)
                if question.randomize_options:
                    random.shuffle(question.display_options)
        if survey.display_mode == "one_by_one":
            pages += [{**section, "questions": [question]} for question in section["questions"]]
        else:
            pages.append(section)
    return pages


def page_context(survey):
    """Context shared by the real survey and its preview."""
    questions = list(survey.questions.all().order_by("position"))
    pages = build_pages(survey, questions)
    return {
        "survey": survey,
        "pages": pages,
        "section_count": pages[-1]["section_number"] if pages else 0,
        "question_total": sum(len(page["questions"]) for page in pages),
        "one_by_one": survey.display_mode == "one_by_one",
    }
