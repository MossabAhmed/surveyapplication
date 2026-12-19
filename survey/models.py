from django.db import models, transaction
from django.db.models import Avg, Count
from django.db.models.functions import Lower
from django.contrib.auth.models import AbstractUser
from polymorphic.models import PolymorphicModel
import math
import statistics
from django.utils.translation import gettext_lazy as _

import uuid

def readable_on(color):
    """Dark or white, whichever is readable on top of a "#rrggbb" colour."""
    channels = [int(color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    linear = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    luminance = 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]
    # White text is preferred until it gets hard to read.
    return "#111827" if luminance > 0.3 else "#ffffff"


class CustomUser(AbstractUser):

    def delete(self, *args, **kwargs):
        with transaction.atomic():
            for survey in Survey.objects.filter(created_by=self):
                survey.delete()  # see Survey.delete
            return super().delete(*args, **kwargs)


STATE_CHOICES = [
    ("draft", _("Draft")),
    ("published", _("Published")),
    ("archived", _("Archived")),
]

DISPLAY_CHOICES = [
    ("sections", _("Whole section per screen")),
    ("one_by_one", _("One question per screen")),
]


class Survey(models.Model):
    uuid = models.UUIDField(default=uuid.uuid4, editable=False, unique=True, db_index=True)
    title = models.CharField(max_length=100, verbose_name=_("Title"))
    description = models.TextField(blank=True, verbose_name=_("Description"))
    created_at = models.DateTimeField(auto_now_add=True, verbose_name=_("Created At"))
    last_updated = models.DateTimeField(auto_now=True, verbose_name=_("Last Updated"))
    state = models.CharField(max_length=20, choices=STATE_CHOICES, default="draft", verbose_name=_("State"))
    created_by =  models.ForeignKey(CustomUser, on_delete=models.CASCADE, related_name='surveys', verbose_name=_("Created By"))
    question_count = models.IntegerField(default=0, verbose_name=_("Question Count"))
    view_count = models.IntegerField(default=0, verbose_name=_("View Count"))
    shuffle_questions = models.BooleanField(default=False, verbose_name=_("Shuffle Questions"))
    anonymous_responses = models.BooleanField(default=False, verbose_name=_("Anonymous Responses"))
    limit_one_response = models.BooleanField(default=False, verbose_name=_("Limit to One Response per Respondent"))
    display_mode = models.CharField(max_length=20, choices=DISPLAY_CHOICES, default="sections", verbose_name=_("Display mode"))
    # "#rrggbb", or empty to use the site colour.
    brand_color = models.CharField(max_length=7, blank=True, default="", verbose_name=_("Brand color"))
    # A small PNG stored as a data URI. Kept in the database on purpose: hosts such as
    # Render wipe uploaded files on every deploy.
    logo = models.TextField(blank=True, default="", verbose_name=_("Logo"))

    class Meta:
        verbose_name = _("Survey")
        verbose_name_plural = _("Surveys")
        constraints = [
            models.UniqueConstraint(Lower("title"), "created_by", name="uniq_survey_title_per_user"),
        ]

    def __str__(self):
        return self.title

    def delete(self, *args, **kwargs):
        # CASCADE alone fails when a survey mixes question types: django-polymorphic 4.1
        # collects them all as the first type. Deleting one by one uses the real type.
        with transaction.atomic():
            for question in self.questions.all():
                question.delete()
            return super().delete(*args, **kwargs)

    @property
    def brand_content_color(self):
        return readable_on(self.brand_color) if self.brand_color else ""

    @property
    def estimated_minutes(self):
        """Expected completion time, from the type and size of every question."""
        seconds = sum(q.estimated_seconds for q in self.questions.all())
        return max(1, math.ceil(seconds / 60)) if seconds else 0

    @property
    def status_badge_class(self):
        if self.state == 'published':
            return 'bg-success/15 text-success'
        elif self.state == 'draft':
            return 'bg-warning/20 text-warning'
        return 'bg-base-300 text-base-content/70'

    @property
    def real_question_count(self):
        return self.questions.exclude(polymorphic_ctype__model='sectionheader').count()
    
    @property
    def response_count(self):
        return self.responses.count()
    
    def get_response_stats(self):
        """Get statistics about responses for this survey"""
        return {
            'total_responses': self.response_count,
            'completion_rate': self.get_completion_rate(),
            'avg_response_time': self.get_avg_response_time(),
        }
    
    def get_completion_rate(self):
        """Calculate completion rate: (Responses / Views) * 100"""
        if self.view_count > 0:
            return min(100, round((self.response_count / self.view_count) * 100, 2))
        return 0
    
    def get_avg_response_time(self):
        """Average time (m:ss) respondents took to complete the survey, or "N/A"."""
        avg = self.responses.filter(duration_seconds__isnull=False).aggregate(avg=Avg('duration_seconds'))['avg']
        if avg is None:
            return "N/A"
        minutes, seconds = divmod(int(round(avg)), 60)
        return f"{minutes}:{seconds:02d}"
    
class Question(PolymorphicModel):
    survey = models.ForeignKey(Survey, on_delete=models.CASCADE, related_name='questions', verbose_name=_("Survey"))
    label = models.TextField(verbose_name=_("Label"))
    helper_text = models.TextField(null=True, blank=True, verbose_name=_("Helper Text"))
    required = models.BooleanField(default=False, verbose_name=_("Required"))
    position = models.IntegerField(verbose_name=_("Position"))

    # Language-independent identifiers. Subclasses override both. Code must rely
    # on these (or isinstance checks) and never compare translated NAME strings.
    type_key = "question"
    ENGLISH_NAME = "Question"

    @property
    def field_name(self):
        """Name of this question's input on the respondent form (stable: based on the id)."""
        return f"question_{self.pk}"

    @property
    def estimated_seconds(self):
        return 10

    def answer_counts(self):
        """
        Distinct answers of this question with how many times each was given:
        ``[(answer_data, count), ...]``. The database does the grouping, and the
        result is kept on the instance so one report runs one query per question.
        """
        if not hasattr(self, "_answer_counts"):
            self._answer_counts = list(
                Answer.objects.filter(question=self).order_by()
                .values_list("answer_data").annotate(n=Count("id"))
            )
        return self._answer_counts

    class Meta:
        ordering = ['position']
        verbose_name = _("Question")
        verbose_name_plural = _("Questions")

    @classmethod
    def get_available_type_names(cls):
        """Returns a list of NAME static attributes from all direct subclasses."""
        names = []
        for subclass in cls.__subclasses__():
            if hasattr(subclass, 'NAME'):
                names.append(subclass.NAME)
        return names

class MultiChoiceQuestion(Question):
    type_key = "multi_choice"
    ENGLISH_NAME = "Multi-Choice Question"
    options = models.JSONField(default=list, verbose_name=_("Options"))
    allow_multiple = models.BooleanField(default=True, verbose_name=_("Allow Multiple"))
    randomize_options = models.BooleanField(default=False, verbose_name=_("Randomize Options"))
    the_minimum_number_of_options_to_be_selected = models.IntegerField(default=1, verbose_name=_("Minimum Options to Select"))
    NAME = _("Multi-Choice Question")

    @property
    def estimated_seconds(self):
        return 10 + len(self.options)


    def get_answer_distribution(self):
        """Get distribution of answers for this question"""
        distribution = {option: 0 for option in self.options}

        for answer_data, count in self.answer_counts():
            for item in answer_data if isinstance(answer_data, list) else [answer_data]:
                if item in distribution:
                    distribution[item] += count
        
        return distribution

    def get_numeric_answer(self, val):
        """Convert answer text to a single numeric value using 0/1"""    
        if isinstance(val, list):
            return ['1' if option in val else "0" for option in self.options]
        else: 
            return ['1' if val == option else '0' for option in self.options]

class LikertQuestion(Question):
    type_key = "likert"
    ENGLISH_NAME = "Likert Question"
    options = models.JSONField(default=list, verbose_name=_("Options"))
    NAME = _("Likert Question")

    @property
    def estimated_seconds(self):
        return 8

    def get_all_scores(self):
        """Helper to get all numeric scores (1-based index) from answers."""
        scores = []
        for value, count in self.answer_counts():
            if str(value) in self.options:
                scores.extend([self.options.index(str(value)) + 1] * count)
        return scores

    def get_mean(self, scores=None):
        if scores is None:
            scores = self.get_all_scores()
        return round(statistics.mean(scores), 3) if scores else 0

    def get_median(self, scores=None):
        if scores is None:
            scores = self.get_all_scores()
        return round(statistics.median(scores), 3) if scores else 0

    def get_statistic(self):
        """Return mean, median and CI as a dict."""
        score = self.get_all_scores()
        return {
            'mean': self.get_mean(score),
            'median': self.get_median(score),
            'interpretation': self.get_interpretation(score),
            't_test': self.get_t_test(scores=score)
        }

    def get_t_test(self, scores=None, hypothetical_mean=3.0):
        """One-sample T-test against neutral midpoint (default 3.0 for 5-pt scale)"""
        if scores is None:
            scores = self.get_all_scores()
        n = len(scores)
        if n < 2:
            return None
            
        mean = statistics.mean(scores)
        std_dev = statistics.stdev(scores)
        
        if std_dev == 0:
            return 0 # Avoid division by zero
            
        t_stat = (mean - hypothetical_mean) / (std_dev / math.sqrt(n))
        return round(t_stat, 5)
    
    def get_rating_distribution(self):
        """Get distribution of ratings"""
        distribution = {opt: 0 for opt in self.options} # Initialize with option labels

        for value, count in self.answer_counts():
            val_str = str(value)
            if val_str in distribution:
                distribution[val_str] += count
            # If data is numeric (old format), try to map it to the label
            elif str(val_str).isdigit():
                 try:
                     # 1-based index to 0-based
                     idx = int(val_str) - 1
                     if 0 <= idx < len(self.options):
                         label = self.options[idx]
                         distribution[label] += count
                 except (ValueError, IndexError):
                     pass

        return distribution
    
    def get_numeric_answer(self, val):
        """Convert answer text to a single numeric value using 0/1"""

        return ['1' if val == option else '0' for option in self.options]

    def get_interpretation(self, score=None):
        """
        Returns text interpretation of mean score based on interval formula:
        (Max Score - Min Score) / Number of Options.
        Example: (5 - 1) / 5 = 0.80 per option.
        Range 1: 1.00 - 1.79 (Strongly Disagree)
        Range 2: 1.80 - 2.59 (Disagree)
        ...etc
        """
        if score is None:
            scores = self.get_all_scores()
        elif isinstance(score, list):
            scores = score
        else:
            scores = [score]

        if not scores:
            return "N/A"
            
        mean = self.get_mean(scores)
        
        count = len(self.options)
        if count == 0:
            return "N/A"
            
        # Formula: Interval = (Max - Min) / Count
        # Standard Likert Scale: Min=1, Max=Count
        min_score = 1
        max_score = count
        interval = (max_score - min_score) / count
        
        if interval == 0:
            return self.options[0]
            
        # Determine index based on the user's formula
        # Index = floor((Mean - Min) / Interval)
        raw_index = (mean - min_score) / interval
        index = int(raw_index)
        
        # Clamp index to handle edge case of Mean == Max Score
        if index >= count:
            index = count - 1
        if index < 0:
            index = 0
            
        return self.options[index]

class MatrixQuestion(Question):
    type_key = "matrix"
    ENGLISH_NAME = "Matrix Question"
    rows = models.JSONField(default=list, verbose_name=_("Rows"))
    columns = models.JSONField(default=list, verbose_name=_("Columns"))

    NAME = _("Matrix Question")

    @property
    def estimated_seconds(self):
        return 5 + 5 * len(self.rows)

    def get_row_statistics(self):
        """Returns statistics for each row: {'Row 1': {'mean': x, 'median': y}, ...}"""
        row_scores = {row: [] for row in self.rows}

        for data, count in self.answer_counts():
            if isinstance(data, dict):
                for key, col_val in data.items():
                    # Match key to row
                    matched_row = None
                    if key in self.rows:
                        matched_row = key
                    else:
                        # Try matching 'Row Label_rowX' format
                        for row in self.rows:
                             if key.startswith(f"{row}_row"):
                                 matched_row = row
                                 break
                    
                    if matched_row and col_val in self.columns:
                        row_scores[matched_row].extend([self.columns.index(col_val) + 1] * count)
                        
        result = {}
        for row, scores in row_scores.items():
            if scores:
                interpretation = "N/A"
                try:
                    std_dev = statistics.stdev(scores)
                    mean = statistics.mean(scores)
                    t_stat = 0
                    
                    if len(scores) > 1 and std_dev > 0:
                        midpoint = 3.0 
                        t_stat = (mean - midpoint) / (std_dev / math.sqrt(len(scores)))
                    
                    # Calculate Interpretation using (Max-Min)/Count formula
                    if self.columns:
                        count = len(self.columns)
                        min_score = 1
                        max_score = count
                        interval = (max_score - min_score) / count
                        
                        if interval > 0:
                            raw_index = (mean - min_score) / interval
                            index = int(raw_index)
                            if index >= count: index = count - 1
                            if index < 0: index = 0
                            interpretation = self.columns[index]

                except statistics.StatisticsError:
                    std_dev = 0
                    t_stat = 0
                    interpretation = "N/A"
                    
                result[row] = {
                    'mean': round(statistics.mean(scores), 2),
                    'median': round(statistics.median(scores), 2),
                    'interpretation': interpretation, # Replaces CI
                    't_stat': round(t_stat, 5)
                }
            else:
                 result[row] = {'mean': 0, 'median': 0, 'interpretation': 'N/A', 't_stat': 0}
        return result

    def get_matrix_distribution(self):
        """
        Returns a heatmap-like distribution:
        {
            'Row 1': {'Col A': 5, 'Col B': 2},
            'Row 2': {'Col A': 1, 'Col B': 6}
        }
        """
        distribution = {row: {col: 0 for col in self.columns} for row in self.rows}

        for data, count in self.answer_counts():  # Expected: {'Row 1': 'Col A', 'Row 2': 'Col B'} or {'Row 1_row1': ...}
            if isinstance(data, dict):
                for key, col_val in data.items():
                    # Match key to row
                    matched_row = None
                    if key in distribution:
                        matched_row = key
                    else:
                        for row in self.rows:
                             if key.startswith(f"{row}_row"):
                                 matched_row = row
                                 break

                    if matched_row and col_val in distribution[matched_row]:
                        distribution[matched_row][col_val] += count
                        
        return distribution

    def get_numeric_answer(self, val):
        """convert each row to a single numeric value as a Like Question"""        
        row = []
        for i, row_label in enumerate(self.rows, start=1):
            for col in self.columns:
                # Support both legacy keys ("<row>_row<i>") and the newer plain row key
                key_legacy = f'{row_label}_row{i}'
                selected_col = '0'
                if isinstance(val, dict):
                    selected_col = val.get(row_label) or val.get(key_legacy) or '0'
                row.append("1" if (selected_col == col) else "0")
        return row       

class TextQuestion(Question):
    type_key = "text"
    ENGLISH_NAME = "Text Question"
    is_long_answer = models.BooleanField(default=False, verbose_name=_("Is Long Answer"))
    min_length = models.IntegerField(null=True, blank=True, verbose_name=_("Minimum Length"))
    max_length = models.IntegerField(null=True, blank=True, verbose_name=_("Maximum Length"))
    
    NAME = _("Text Question")

    @property
    def estimated_seconds(self):
        return 60 if self.is_long_answer else 20

    def get_numeric_answer(self, answer_data):
        # 1 if answered, 0 if not (simple completion metric)
        return answer_data if answer_data else "N/A"

class SectionHeader(Question):
    """A page title / separator used to split a survey into sections."""
    type_key = "section_header"
    ENGLISH_NAME = "Section Header"

    NAME = _("Section Header")

    @property
    def estimated_seconds(self):
        return 0

    def get_numeric_answer(self, answer_data):
        # Section headers do not collect answers.
        return ""

class RatingQuestion(Question):
    type_key = "rating"
    ENGLISH_NAME = "Rating Question"
    range_min = models.IntegerField(default=1, verbose_name=_("Range Min"))
    range_max = models.IntegerField(default=5, verbose_name=_("Range Max"))
    min_label = models.CharField(max_length=50, blank=True, null=True, verbose_name=_("Min Label")) # e.g. "Poor"
    max_label = models.CharField(max_length=50, blank=True, null=True, verbose_name=_("Max Label")) # e.g. "Excellent"
    NAME = _("Rating Question")

    @property
    def estimated_seconds(self):
        return 6

    @property
    def shows_stars(self):
        """Stars for the usual 1 to 5; numbers for any other scale."""
        return self.range_min == 1 and 3 <= self.range_max <= 5

    def get_all_scores(self):
        scores = []
        for value, count in self.answer_counts():
            try:
                scores.extend([float(value)] * count)
            except (ValueError, TypeError):
                continue
        return scores

    def get_mean(self, scores=None):
        if scores is None:
            scores = self.get_all_scores()
        return round(statistics.mean(scores), 3) if scores else 0

    def get_median(self, scores=None):
        if scores is None:
            scores = self.get_all_scores()
        return round(statistics.median(scores), 3) if scores else 0

    def get_statistic(self):
        """Return mean, median and CI as a dict."""
        scores = self.get_all_scores()
        return {
            'mean': self.get_mean(scores),
            'median': self.get_median(scores),
            'interpretation': self.get_interpretation(scores),
            't_test': self.get_t_test(scores=scores)
        }

    def get_interpretation(self, scores=None):
        """
        Returns text interpretation (numeric value) based on interval formula:
        (Max - Min) / Count.
        """
        if scores is None:
            scores = self.get_all_scores()
        if not scores:
            return "N/A"
            
        mean = statistics.mean(scores)
        
        # Calculate number of options in the range (e.g. 1 to 5 is 5 options)
        num_options = self.range_max - self.range_min + 1
        if num_options == 0:
            return "N/A"

        # Formula: Interval = (Max Score - Min Score) / Number of Options
        interval = (self.range_max - self.range_min) / num_options
        
        if interval == 0:
             return str(self.range_min)

        # Determine index corresponding to the mean
        # index = floor((Mean - Min) / Interval)
        raw_index = (mean - self.range_min) / interval
        index = int(raw_index)
        
        # Clamp index
        if index >= num_options:
            index = num_options - 1
        if index < 0:
            index = 0
            
        # Map index back to the rating value
        result_value = self.range_min + index
        
        return str(result_value)

    def get_t_test(self, scores=None):
        """One-sample T-test against the range midpoint"""
        if scores is None:
            scores = self.get_all_scores()
        n = len(scores)
        if n < 2:
            return None
            
        midpoint = (self.range_min + self.range_max) / 2
        mean = statistics.mean(scores)
        std_dev = statistics.stdev(scores)
        
        if std_dev == 0:
            return 0
            
        t_stat = (mean - midpoint) / (std_dev / math.sqrt(n))
        return round(t_stat, 5)
    
    def get_numeric_answer(self, answer_data):
        """Returns the rating value directly."""
        if answer_data is None or answer_data == "":
            return "N/A"
        return str(answer_data)

    def get_average_rating(self):
        """Calculate average rating for this question"""
        scores = self.get_all_scores()
        return round(sum(scores) / len(scores), 2) if scores else 0

    def get_rating_distribution(self):
        """Get distribution of ratings"""
        distribution = {}
        
        # Initialize distribution
        for i in range(self.range_min, self.range_max + 1):
            distribution[i] = 0
        
        for value, count in self.answer_counts():
            try:
                val = int(float(value))
                if val in distribution:
                    distribution[val] += count
            except (ValueError, TypeError):
                continue
        
        return distribution

class RankQuestion(Question):
    type_key = "rank"
    ENGLISH_NAME = "Ranking Question"
    options = models.JSONField(default=list, verbose_name=_("Options"))
    NAME = _("Ranking Question")

    @property
    def estimated_seconds(self):
        return 5 + 5 * len(self.options)

    def get_numeric_answer(self, answer_data):
        """
        Returns the index (0-based) of the first choice in the options list.
        This treats the #1 ranked item as the 'selected' value.
        """
        if not answer_data or isinstance(answer_data, list) or len(answer_data) == 0:
            return ["N/A" for _ in self.options]
        
        row = []
        try:
            for op in self.options:
                option_rank = answer_data.get(op) if isinstance(answer_data, dict) else None
                row.append(option_rank if option_rank else "")
            
            return row
        except (ValueError, AttributeError):
            pass
        return ""

    def get_average_ranks(self):
        """
        Returns a dict of {option_name: average_rank_position}.
        weighted score = (number of options - rank) + 1
        Higher number = Better rank
        """
        stats = {opt: {'sum': 0, 'count': 0} for opt in self.options}
        # answer_data is expected to be a dict {'Option A': '1', 'Option B': '2'}
        for ranking_dict, count in self.answer_counts():
            if isinstance(ranking_dict, dict):
                for item, score in ranking_dict.items():
                        try:
                            if item in stats:
                                weight = int(score)
                                stats[item]['sum'] += weight * count
                                stats[item]['count'] += count
                        except (ValueError, TypeError):
                            pass
        
        results = {}
        for opt, data in stats.items():
            if data['count'] > 0:
                results[opt] = round(data['sum'] / data['count'], 2)
            else:
                results[opt] = 0
        
        # Sort by weight (highest score is best)
        return dict(sorted(results.items(), key=lambda item: item[1], reverse=True))

class Response(models.Model):
    survey = models.ForeignKey(Survey, on_delete=models.CASCADE, related_name='responses')
    respondent = models.ForeignKey(CustomUser, on_delete=models.SET_NULL, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    completed = models.BooleanField(default=True)
    duration_seconds = models.PositiveIntegerField(null=True, blank=True)
    # Fingerprint of a random cookie: recognises a browser, tells nothing about the person.
    participant = models.CharField(max_length=64, blank=True, default="", editable=False)

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['survey', 'participant'], name='response_participant_idx'),
            models.Index(fields=['survey', '-created_at'], name='response_survey_created_idx'),
        ]
    
    def __str__(self):
        return f"Response to {self.survey.title} at {self.created_at}"

class Answer(models.Model):
    response = models.ForeignKey(Response, on_delete=models.CASCADE, related_name='answers')
    question = models.ForeignKey(Question, on_delete=models.CASCADE, related_name='answers')
    answer_data = models.JSONField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['response', 'question'], name='uniq_answer_per_response_question'),
        ]

    def __str__(self):
        return f"Answer for {self.question.label[:30]}: {self.answer_data}"