"""Which end of a written scale is the good one, and the colours that follow from it."""
import re

NEGATIVE = re.compile(
    r"\b(غير|ليس|لا|أبدا|أبداً|ابدا|نادرا|نادراً|سيئ|سيئة|ضعيف|ضعيفة|رديء|رديئة|منخفض|معدوم|معدومة|إطلاقا|إطلاقاً"
    r"|not|no|never|rarely|dis\w+|un\w+|bad|poor|very poor|worst|terrible|low|hard|hate)\b", re.I)


def scale_direction(options):
    """
    1 when the options go from bad to good, -1 from good to bad, 0 when the wording
    does not tell. Nothing is coloured or ranked as good or bad in that last case.
    """
    if len(options) < 2:
        return 0
    first, last = bool(NEGATIVE.search(str(options[0]))), bool(NEGATIVE.search(str(options[-1])))
    return 0 if first == last else 1 if first else -1


def scale_color(index, count, direction=1):
    """CSS colour of a step: coral (bad) - grey - teal (good), or light to dark violet."""
    position = index / (count - 1) if count > 1 else 1
    if direction == 0:
        return f"color-mix(in oklab, var(--violet) {round(30 + 70 * position)}%, var(--color-base-100))"
    if direction < 0:
        position = 1 - position
    if abs(position - 0.5) < 0.01:
        return "var(--scale-middle)"
    pole, distance = ("var(--teal)", position - 0.5) if position > 0.5 else ("var(--coral)", 0.5 - position)
    return f"color-mix(in oklab, {pole} {round(30 + 140 * distance)}%, var(--scale-middle))"


FACES = ["fa-face-angry", "fa-face-frown", "fa-face-meh", "fa-face-smile", "fa-face-laugh-beam"]


def scale_steps(options):
    """The options with their colour, and a face when the good end is known."""
    direction, count = scale_direction(options), len(options)
    steps = []
    for index, option in enumerate(options):
        face = ""
        if direction and count <= 5:
            position = index / (count - 1)
            face = FACES[round((position if direction > 0 else 1 - position) * 4)]
        steps.append({"text": option, "color": scale_color(index, count, direction), "face": face})
    return steps
