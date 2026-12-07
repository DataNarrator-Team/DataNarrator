"""Check common factual claims in Gemini prose against its cited evidence.

These checks cover explicit numbers and common phrasings. They cannot prove
that every statement in unrestricted English follows from the evidence.
"""

import logging
import math
import os
import re
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP, localcontext

LOGGER = logging.getLogger(__name__)

NUMBER = re.compile(r"(?<![\w.])[+\u2212-]?(?:(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?|\.\d+)\s*(?:%|percent(?:age points?)?\b)?", re.I)
DATE = re.compile(r"\b\d{4}-\d{2}(?:-\d{2})?(?:[ T]\d{2}:\d{2}:\d{2})?\b")
NAMED_PERIOD = re.compile(
    r"\b(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|"
    r"aug(?:ust)?|sep(?:tember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?) "
    r"(?:\d{1,2},? )?\d{4}\b", re.I
)
QUOTED = re.compile(r'["\u201c]([^"\u201d]+)["\u201d]')
PERCENT_FIELDS = {"pct_change", "gap_percent", "top_share", "smallest_share", "share_spread", "outlier_pct", "r_squared_pct"}
COUNT_FIELDS = {"count", "top_count", "total_count", "outlier_count", "sample_size", "category_count"}
RECORDED_DAY_FIELDS = {"start_recorded_days", "end_recorded_days"}
FACT_TOKEN = re.compile(r"\[\[(\d+\.\d+)\.([a-z_][a-z_0-9]*)\]\](%?)")
NEGATED_MAJORITY = re.compile(
    r"\b(?:no single (?:category|group|item)|neither (?:group|category|item)) "
    r"(?:held|holding|holds|had|has) a majority(?: share)?\b", re.I
)


def _replace_fact_tokens(text, cited, references):
    def replace(match):
        fact_id, field, suffix = match.groups()
        if fact_id not in cited:
            return match.group()
        fact = references[fact_id][2]
        if field in fact.get("periods", {}):
            return fact["periods"][field] + suffix
        key = {"change_amount": "net_change", "change_percent": "pct_change"}.get(field, field)
        value = fact["metrics"].get(key)
        if isinstance(value, (float, int)) and math.isfinite(value):
            if field in {"change_amount", "change_percent"}:
                value = abs(value)
            return format(Decimal(str(value)), "f") + ("%" if key in PERCENT_FIELDS else suffix)
        return match.group()
    return FACT_TOKEN.sub(replace, text)


def _canonical_periods(text, facts):
    """Resolve only dates and period labels actually supplied by the backend."""
    for fact in facts:
        for value in set(fact.get("periods", {}).values()):
            try:
                day = date.fromisoformat(value[:10])
            except ValueError:
                continue
            labels = [f"{day:%B} {day.day}, {day.year}", f"{day:%b} {day.day}, {day.year}"]
            if fact.get("time_interval") == "monthly":
                labels = [f"{day:%B %Y}", f"{day:%b %Y}", f"{day:%Y-%m}"]
            for label in labels:
                text = re.sub(r"(?<![\w-])" + re.escape(label) + r"(?![\w-])", value, text, flags=re.I)
    return text


def _affirmative_majority(text):
    return NEGATED_MAJORITY.sub("", text)


def display_decimal_places(values):
    """Keep nearby measured values distinct when displayed together."""
    ordered = sorted({Decimal(str(value)) for value in values
                      if isinstance(value, (int, float)) and math.isfinite(value)})
    return max((2, *(-gap.adjusted() for a, b in zip(ordered, ordered[1:]) if (gap := b - a) > 0)))


def format_display_number(value, places=2):
    number = Decimal(str(value).replace(",", "").replace("\u2212", "-"))
    if not number:
        return "0"
    if abs(number) < Decimal(1).scaleb(-places):
        places = max(places, -number.adjusted() + 1)
    with localcontext() as context:
        context.prec = max(28, number.adjusted() + places + 2)
        rounded = number.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)
    return format(rounded, f",.{places}f").rstrip("0").rstrip(".")


def format_verified_text(text, facts, columns):
    """Format verified numeric claims, leaving category and column names intact."""
    text = _canonical_periods(text, facts)
    literals = set(columns)
    for fact in facts:
        literals.update(value for value in fact.get("categories", {}).values() if isinstance(value, str))
    folded_literals = {value.casefold() for value in literals}
    monthly_periods = {
        str(period)[:10] for fact in facts if fact.get("time_interval") == "monthly"
        for period in fact.get("periods", {}).values()
    }
    yearly_periods = {
        str(period)[:10] for fact in facts if fact.get("time_interval") == "yearly"
        for period in fact.get("periods", {}).values()
    }
    protected = [r"(?<!\w)" + re.escape(value) + r"(?!\w)" for value in sorted(literals, key=len, reverse=True)
                 if value and any(character.isdigit() for character in value)]
    pattern = re.compile("|".join([QUOTED.pattern, *protected, DATE.pattern, NUMBER.pattern]), re.I)

    def display(match):
        token = match.group()
        if token.casefold() in folded_literals or QUOTED.fullmatch(token):
            return token
        if DATE.fullmatch(token):
            try:
                day = date.fromisoformat(token)
            except ValueError:
                return token
            if token in monthly_periods:
                return f"{day:%B %Y}"
            if token in yearly_periods:
                return str(day.year)
            return f"{day:%b} {day.day}, {day.year}"
        numeric = re.match(r"[+\u2212-]?[\d,.]+", token)
        if not numeric:
            return token
        places = 2
        if not re.search(r"%|percent", token[numeric.end():], re.I):
            for fact in facts:
                metrics = fact["metrics"]
                for fields in (("top_value", "bottom_value"), ("start_val", "end_val", "peak_val", "min_val"),
                               ("minimum", "q1", "median", "q3", "maximum"), ("min_outlier", "max_outlier")):
                    if any(_number_matches(numeric.group(), metrics.get(field), field) for field in fields):
                        places = max(places, display_decimal_places(metrics.get(field) for field in fields))
        return format_display_number(numeric.group(), places) + token[numeric.end():]

    return pattern.sub(display, text)
METRIC_NAMES = {
    "correlation": r"correlation(?: coefficient)?|pearson(?: r)?|\br\b",
    "mean": r"average|mean",
    "median": r"median|middle value",
    "std": r"standard deviation",
    "iqr": r"iqr|interquartile range",
    "net_change": r"net change|absolute change",
    "pct_change": r"percentage change",
    "gap_value": r"difference|gap|spread",
    "top_value": r"highest|top value",
    "bottom_value": r"lowest|bottom value",
    "peak_val": r"peak|highest",
    "min_val": r"minimum|lowest",
    "start_val": r"starting value|start value",
    "end_val": r"ending value|end value",
    "q1": r"first quartile|q1",
    "q3": r"third quartile|q3",
    "lower_bound": r"lower bound",
    "upper_bound": r"upper bound",
    "r_squared": r"r[ -]squared|r\u00b2",
}


def _number_matches(token, expected, field):
    if not isinstance(expected, (int, float)) or isinstance(expected, bool) or not math.isfinite(expected):
        return False
    try:
        actual = Decimal(re.sub(r"[, ]", "", token.replace("\u2212", "-")))
    except InvalidOperation:
        return False
    exact = Decimal(str(expected))
    if len(actual.as_tuple().digits) > 25:
        return False
    if actual == exact:
        return True
    if field in COUNT_FIELDS | RECORDED_DAY_FIELDS or (actual == 0 and exact != 0):
        return False
    try:
        return actual == exact.quantize(Decimal(1).scaleb(actual.as_tuple().exponent), rounding=ROUND_HALF_UP)
    except InvalidOperation:
        return False


def _metric_context(before, after, percent, metrics, group_terms):
    if not percent and re.match(r"\s*(?:recorded )?days?\b", after, re.I):
        endpoint = re.search(
            r"\b(first|last)\s+(?:recorded\s+)?(?:period|week|month|year)\s+(?:had|has|recorded|contains?|includes?)\s*$",
            before, re.I,
        )
        if endpoint:
            return {"start_recorded_days" if endpoint[1].lower() == "first" else "end_recorded_days"}
    if not percent and "gap_value" in metrics and re.search(
        r"\b(?:gap|difference) between the highest and lowest (?:\w+ ){0,3}(?:average|total)s? (?:was|is|of)\s*$",
        before, re.I,
    ):
        return {"gap_value"}
    if not percent and "category_count" in metrics and re.match(
        r"\s*(?:(?:recorded|distinct|item) )*(?:" + group_terms + r")\b", after, re.I
    ):
        return {"category_count"}
    if re.match(r"\s*(?:records|rows|observations|values|pairs)\b", after, re.I):
        if re.match(r"\s*(?:unusual values|outliers)\b", after, re.I):
            return {"outlier_count"}
        if "total_count" in metrics:
            if re.search(r"\b(?:out of|among|total(?: of)?|all)\s*$", before, re.I):
                return {"total_count"}
            if re.search(r"\b(?:appeared in|occurred in|accounted for|made up|represented)\s*$", before, re.I):
                return {"top_count"}
        return COUNT_FIELDS
    if re.match(r"\s*(?:outliers?|unusual values?)\b", after, re.I):
        return {"outlier_count"}
    if percent:
        if "share_spread" in metrics:
            if re.search(r"\b(?:largest|highest|top) share\b[^%]*$", before, re.I):
                return {"top_share"}
            if re.search(r"\b(?:smallest|lowest) share\b[^%]*$", before, re.I):
                return {"smallest_share"}
        return PERCENT_FIELDS
    if re.search(r"\bhighest\s+(?:(?:average|total)\s+)?(?:was\s+|of\s+|at\s+)?$", before, re.I):
        return {"top_value"} if "top_value" in metrics else {"peak_val", "maximum"}
    if re.search(r"\blowest\s+(?:(?:average|total)\s+)?(?:was\s+|of\s+|at\s+)?$", before, re.I):
        return {"bottom_value"} if "bottom_value" in metrics else {"min_val", "minimum"}
    for field, name in METRIC_NAMES.items():
        if field not in metrics and field != "mean":
            continue
        if re.search(r"(?:" + name + r")\s*(?:of |was |is |at |by |of about |about |roughly |approximately |near |equals |[:=]\s*)*$", before, re.I):
            # A comparison average is the average of a group, not a distribution mean.
            if field == "mean" and "mean" not in metrics and "top_value" in metrics:
                return {"top_value", "bottom_value"}
            return {field}
    return set(metrics) - PERCENT_FIELDS - RECORDED_DAY_FIELDS - {"category_count"}


def _numbers_supported(text, facts, columns):
    text = _canonical_periods(text, facts)
    metrics = {}
    group_terms = {"categories", "groups"}
    for fact in facts:
        for field, value in fact["metrics"].items():
            metrics.setdefault(field, []).append(value)
        if "category_count" in fact["metrics"] and fact.get("grouping"):
            name = " ".join(fact["grouping"].casefold().replace("_", " ").split())
            if name.endswith("y") and len(name) > 1 and name[-2] not in "aeiou":
                plural = name[:-1] + "ies"
            elif name.endswith(("ch", "sh", "x", "z", "ss")):
                plural = name + "es"
            else:
                plural = name if name.endswith("s") else name + "s"
            group_terms.update((name, plural))
    group_pattern = "|".join(re.escape(term) for term in sorted(group_terms, key=len, reverse=True))

    literals = list(columns)
    periods = []
    for fact in facts:
        literals.extend(value for value in fact.get("categories", {}).values() if isinstance(value, str))
        for period in fact.get("periods", {}).values():
            periods.extend([period, period.replace(" 00:00:00", "")])
    dates = DATE.findall(text)
    if any(date not in periods for date in dates):
        return False
    if len(dates) == 2 and re.search(r"\bfrom\b.*\bto\b", text, re.I):
        for fact in facts:
            if fact["kind"] == "trend":
                start = fact["periods"].get("start_period", "")
                end = fact["periods"].get("end_period", "")
                if not (start.startswith(dates[0]) and end.startswith(dates[1])):
                    return False
    # Blank out verified literal names/dates so their digits aren't counted as claims.
    for literal in sorted(set(literals + periods), key=len, reverse=True):
        if literal and any(character.isdigit() for character in literal):
            text = re.sub(r"(?<!\w)" + re.escape(literal) + r"(?!\w)", " ", text, flags=re.I)
    if NAMED_PERIOD.search(text):
        return False
    if re.search(r"\b(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|twenty|thirty|forty|fifty|hundred|thousand|million|billion)\s+(?:percent|percentage points?|records|rows|values|outliers|pairs|observations|" + group_pattern + r")\b", text, re.I):
        return False
    if re.search(r"\b(?:twice|double[ds]?|triple[ds]?|half as (?:much|many)|percentage points?)\b", text, re.I):
        return False

    endpoints = re.search(r"\bfrom\s+([+\u2212-]?[\d,]+(?:\.\d+)?)\s+to\s+([+\u2212-]?[\d,]+(?:\.\d+)?)", text, re.I)
    if endpoints and "start_val" in metrics:
        if not all(any(_number_matches(token, value, field) for value in metrics[field])
                   for token, field in zip(endpoints.groups(), ["start_val", "end_val"])):
            return False
    elif endpoints and "q1" in metrics and "q3" in metrics and re.search(r"\bmiddle\b", text, re.I):
        if not all(any(_number_matches(token, value, field) for value in metrics[field])
                   for token, field in zip(endpoints.groups(), ["q1", "q3"])):
            return False

    for match in NUMBER.finditer(text):
        token = match.group().strip()
        percent = bool(re.search(r"%|percent", token, re.I))
        number = re.sub(r"\s*(?:%|percent(?:age points?)?)$", "", token, flags=re.I)
        before = text[max(0, match.start() - 70):match.start()]
        after = text[match.end():]
        metric_words = before
        for column in columns:
            metric_words = re.sub(r"(?<!\w)" + re.escape(column) + r"(?!\w)", "", metric_words, flags=re.I)
        metric_words = " ".join(metric_words.split()) + " "
        fields = _metric_context(metric_words, after, percent, metrics, group_pattern)
        if (percent and number in ("50", "50.0") and "q1" in metrics and "q3" in metrics
                and re.search(r"\bmiddle\s*$", before, re.I)):
            continue
        decrease_magnitude = re.search(
            r"\b(?:(?:fell|declined|decreased|dropped|shrank)\s+by|(?:decrease|decline|drop|reduction)\s+of)"
            r"\s*(?:[\d,.]+,?\s+or\s+)?$", before, re.I
        )
        if decrease_magnitude:
            fields = {"pct_change" if percent else "net_change"}
        if not any((not decrease_magnitude or isinstance(value, (int, float)) and value < 0)
                   and _number_matches(number, -value if decrease_magnitude else value, field)
                   for field in fields for value in metrics.get(field, [])):
            return False

    return True


def _categories_supported(text, facts, columns):
    roles = {}
    for fact in facts:
        roles.update({role: value.casefold() for role, value in fact.get("categories", {}).items()
                      if isinstance(value, str)})
    allowed = set(roles.values()) | {column.casefold() for column in columns}
    for fact in facts:
        for period in fact.get("periods", {}).values():
            allowed.update([period.casefold(), period.casefold().replace(" 00:00:00", "")])
    quoted = [name.casefold() for name in QUOTED.findall(text)]
    if any(name not in allowed for name in quoted):
        return False

    if roles:
        named = re.findall(r"\b([A-Z][\w-]+)\s+(?:appeared|accounted for|represented|made up|led)\b", text)
        if any(name.casefold() not in allowed | {"it", "they"} for name in named):
            return False
        for fact in facts:
            share = fact["metrics"].get("top_share")
            if share is not None:
                if share > 50 and NEGATED_MAJORITY.search(text):
                    return False
                majority_claim = _affirmative_majority(text)
                if share <= 50 and re.search(r"\b(?:majority|more than half|most of the (?:rows|records))\b", majority_claim, re.I):
                    return False
                # A verified percentage can name the full dataset as its denominator.
                share_claim = re.sub(
                    r"(?<=\d)\s*(?:%|percent)\s+of all (?:rows|records|observations)\b", "", text, flags=re.I
                )
                if share < 100 and re.search(r"\b(?:all|every) (?:rows?|records?|observations?)\b", share_claim, re.I):
                    return False

    patterns = {
        "most_frequent": r"(?<!second )most (?:common|frequent)|most often|largest share|top category|led the (?:count|frequency)",
        "runner_up": r"second most (?:common|frequent)|runner-up",
        "largest_contributor": r"largest share|largest contributor|contributed the most",
        "highest": r"highest|largest average|top group",
        "lowest": r"lowest|smallest average|bottom group",
    }
    for sentence in re.split(r"[.!?](?!\d)|;|\bfollowed by\b", text, flags=re.I):
        relative = re.search(r"\b(higher|lower|larger|smaller)\b[^.;]*?\bthan\b", sentence, re.I)
        if relative and roles.get("highest") and roles.get("lowest") and roles["highest"] != roles["lowest"]:
            higher = relative.group(1).casefold() in {"higher", "larger"}
            expected = roles["highest" if higher else "lowest"]
            other = roles["lowest" if higher else "highest"]
            before = sentence[:relative.end() - len("than")].casefold()
            after = sentence[relative.end():].casefold()
            if (re.search(r"(?<!\w)" + re.escape(other) + r"(?!\w)", before)
                    and re.search(r"(?<!\w)" + re.escape(expected) + r"(?!\w)", after)):
                return False
        rank_claim = re.sub(r"\bbetween the highest and lowest (?:items|groups|categories)\b", "", sentence, flags=re.I)
        for role, pattern in patterns.items():
            if role not in roles or not re.search(pattern, rank_claim, re.I):
                continue
            named_categories = [name for name in QUOTED.findall(sentence) if name.casefold() in roles.values()]
            if len(named_categories) == 1 and named_categories[0].casefold() != roles[role]:
                if not (role == "most_frequent" and named_categories[0].casefold() == roles.get("runner_up")
                        and any(fact.get("tied_for_top") for fact in facts)):
                    return False
            # Reject an unquoted winner stated by name as well as a quoted unknown name.
            if not named_categories:
                named = re.search(r"\b([A-Z][\w-]*)\s+(?:was|had|is)\s+(?:the\s+)?(?:" + pattern + ")", sentence)
                if named and named.group(1).casefold() != roles[role]:
                    return False
    return True


def _trend_extremes_supported(text, fact):
    text = _canonical_periods(text, [fact])
    metrics = fact["metrics"]
    periods = fact.get("periods", {})
    for clause in re.split(
        r";|\b(?:while|whereas)\b|,\s+(?=(?:reaching|peaking|dropping|falling)\b)|,\s+(?:and|but)\b|\b(?:and|with)\s+(?=(?:(?:reaching|dropping to|falling to)\s+)?(?:a\s+|the\s+)?(?:minimum|lowest|low point|low|peak|highest)\b)",
        text, flags=re.I,
    ):
        role = "peak" if re.search(r"\b(?:peak(?:ed|ing)?|highest)\b", clause, re.I) else None
        if re.search(r"\b(?:minimum|lowest|low point|a low)\b", clause, re.I):
            role = "min" if role is None else None
        if not role:
            continue
        dates = DATE.findall(clause)
        period = periods.get(role + "_period", "")
        if dates and any(not period.startswith(date) for date in dates):
            return False
        amounts = NUMBER.findall(DATE.sub("", clause))
        for amount in amounts:
            if not _number_matches(amount.strip(), metrics.get(role + "_val"), role + "_val"):
                return False
    return True


def _interpretation_supported(text, facts, columns=()):
    for sentence in re.split(r"[.!?](?!\d)|;|\b(?:but|however|yet|while|whereas)\b", text.lower()):
        caution = re.search(r"\b(?:does not|did not|cannot|can't|doesn't|no proof of|not evidence of)\b", sentence)
        if caution:
            # Keep any affirmative clause before the disclaimer subject to the same checks.
            prefix = sentence[:caution.start()]
            suffix = sentence[caution.start():]
            if re.search(r"\b(?:does not|doesn't) (?:rule out|mean|prove|establish|show)\b|\bcannot (?:establish|prove|infer|conclude)\b", suffix):
                sentence = prefix
        if re.search(r"\b(?:caus(?:e[ds]?|ing|ation)|driv(?:es?|en)|affects?|leads to|due to|because of|independen\w*|significan\w*|proves?|guarantees?|will (?:increase|decrease|improve)|predicts?)\b", sentence):
            return False
        if re.search(r"\b(?:no|zero|without (?:any))\s+(?:(?:clear|real|meaningful)\s+)?(?:relationship|association|link)\b", sentence):
            return False
        if re.search(r"\b(?:package sizes?|customer preferences?|business causes?)\b", sentence):
            return False
        if (re.search(r"\b(?:average|mean)\b", sentence) and re.search(r"\bmedian\b", sentence)
                and re.search(r"\b(?:match(?:es)?|equal|the same)\b", sentence)
                and re.search(r"\b(?:balanced (?:center|distribution)|symmetr\w*)\b", sentence)):
            return False
        if re.search(r"\b(?:pull|push|rais|lower)\w* (?:the )?(?:average|mean) (?:above|below) (?:the )?median\b", sentence):
            return False
        for currency in (r"dollars?", r"euros?", r"pounds? sterling", r"riyals?"):
            if re.search(r"\b" + currency + r"\b", sentence) and not any(
                re.search(r"\b" + currency + r"\b", column, re.I) for column in columns
            ):
                return False
        unit_sentence = sentence
        if any(fact.get("grouping", "").casefold() == "product" for fact in facts if fact.get("grouping")):
            unit_sentence = re.sub(r"\bamong all products\b", "among product groups", unit_sentence)
        if re.search(
            r"\b(?:per|each|every|all)\s+(?:complete\s+)?(?:orders?|transactions?|customers?|products?)\b"
            r"(?!\s+(?:categor(?:y|ies)|types?|groups?|ids?))", unit_sentence
        ):
            return False
        concept_sentence = sentence
        if all(fact["kind"] == "frequency" for fact in facts):
            concept_sentence = re.sub(
                r"\b(?:record counts?|logging volume) rather than (?:product )?"
                r"(?:demand(?: or inventory levels)?|inventory levels)\b", "", sentence
            )
            concept_sentence = re.sub(
                r"\b(?:entry counts?|recorded entry frequency) (?:alone )?do(?:es)? not indicate "
                r"(?:total units sold|sales volume) or (?:customer|item|product) demand\b",
                "", concept_sentence,
            )
            concept_sentence = re.sub(
                r"\bit does not measure inventory levels(?: or total items purchased)?\b", "", concept_sentence
            )
        for concept in (r"inventor\w*", r"profit\w*", r"demand"):
            if re.search(r"\b" + concept + r"\b", concept_sentence) and not any(
                re.search(concept, column, re.I) for column in columns
            ):
                return False
        for fact in facts:
            metrics = fact["metrics"]
            if fact["kind"] == "comparison":
                if (re.search(r"\b(?:among|across|by) product(?: groups?)?\b", sentence)
                        and "product" not in (fact.get("grouping") or "").casefold()):
                    return False
                if (re.search(r"\baverage transaction sizes?\b", sentence)
                        and not any("transaction" in column.casefold() for column in columns)):
                    return False
                if fact.get("aggregation") == "mean" and re.search(
                    r"\bindividual (?:transaction )?(?:records|entries|observations|values)\b"
                    r".*\b(?:involve|reflect|have|had|are|were) (?:consistently )?(?:higher|lower|larger|smaller)\b"
                    r"(?! (?:average|mean)\b)",
                    sentence,
                ):
                    return False
                comparison_claim = re.sub(
                    r"\baverages alone (?:cannot (?:show|establish)|do not reveal) "
                    r"(?:(?:group totals|total amounts) or )?how individual records (?:vary|differ)\b",
                    "", sentence
                )
                if fact.get("identical_values") and re.search(
                    r"\b(?:differ(?:s|ed|ent|ences?)?|var(?:y|ies|ied)|larger|smaller|higher|lower)\b", comparison_claim
                ):
                    if not re.search(r"\b(?:no|zero) (?:difference|gap)\b", sentence):
                        return False
                if fact.get("gap_magnitude") in {"parity", "moderate"} and re.search(
                    r"\b(?:much|substantially|considerably) (?:higher|lower)|\b(?:large|substantial|wide|major) (?:gap|difference)\b", sentence
                ):
                    return False
                if fact.get("gap_magnitude") == "large" and re.search(
                    r"\b(?:similar|nearly equal|close together|(?:small|slight) (?:gap|difference))\b", sentence
                ):
                    return False
            if fact["kind"] == "proportion":
                if fact.get("share_balance") == "majority" and NEGATED_MAJORITY.search(sentence):
                    return False
                concentration_claim = re.sub(
                    r"\brather than (?:being )?concentrated in (?:one|a single) (?:category|group|item)\b",
                    "", _affirmative_majority(sentence),
                )
                concentrated = re.search(r"\b(?:dominat\w*|bulk|concentrat\w*|majority|most of the total)\b", concentration_claim)
                affirmative = re.sub(r"\brather than (?:being )?evenly distributed\b", "", sentence)
                balanced = re.search(r"\b(?:balanced|(?:almost |nearly )?evenly|nearly equal|similar shares)\b", affirmative)
                if concentrated and not re.search(r"\b(?:no|not)\s+(?:single category\s+)?(?:dominat\w*|concentrat\w*)\b", sentence):
                    if fact.get("share_balance") != "majority":
                        return False
                if balanced and fact.get("share_balance") not in (None, "balanced"):
                    return False
            if fact["kind"] == "proportion" and re.search(
                r"\b(?:most frequent|most common|most often|share of (?:rows|records|observations)|average)\b",
                sentence,
            ):
                return False
            measure = fact.get("column")
            if measure and fact.get("aggregation") in ("mean", "sum"):
                incorrect = r"(?:total|sum of)" if fact["aggregation"] == "mean" else r"(?:average|mean)"
                if re.search(r"\b" + incorrect + r"\s+" + re.escape(measure.casefold()) + r"(?!\w)", sentence):
                    return False
            if fact["kind"] == "insufficient" and re.search(
                r"\b(?:rose|fell|increased|decreased|most frequent|strong correlation|highest|lowest)\b", sentence
            ):
                return False
            if fact["kind"] in ("distribution", "outlier"):
                no_flags = re.search(
                    r"\b(?:no|zero|0|absence of|without)\s+(?:[\w-]+\s+){0,4}"
                    r"(?:outliers?|extreme values|unusual values|values (?:were )?flagged)\b",
                    sentence,
                )
                quality = re.search(
                    r"\b(?:consisten\w*|stabl\w*|stability|(?:low|little|small|limited) (?:variability|variation|variance|spread)|tight(?:ly)? (?:grouped|clustered|spread)|"
                    r"uniform\w*|evenly (?:distributed|spread|spaced)|normal(?:ity|ly distributed| distribution)|"
                    r"high(?:-quality| quality| data quality)|reliab\w*)\b",
                    sentence,
                )
                qualified = re.search(r"\b(?:does not|do not|cannot) (?:show|mean|establish|imply|prove|demonstrate)\b", sentence)
                if not qualified and no_flags and quality and re.search(r"\b(?:show\w*|mean\w*|indicat\w*|suggest\w*|demonstrat\w*|therefore|so|because|since|given)\b", sentence):
                    return False
                if quality and not qualified:
                    word = quality.group()
                    constant = (metrics.get("count", 0) >= 2 and metrics.get("minimum") is not None
                                and metrics["minimum"] == metrics.get("maximum"))
                    bounds = re.search(r"\bconsistently (?:fell |stayed |lay )?between\s+([+-]?[\d,.]+)\s+and\s+([+-]?[\d,.]+)", sentence)
                    verified_bounds = bounds and all(
                        _number_matches(token, metrics.get(field), field)
                        for token, field in zip(bounds.groups(), ("minimum", "maximum"))
                    )
                    if word.startswith(("uniform", "evenly")):
                        if fact.get("shape") != "uniform":
                            return False
                    elif word.startswith(("normal", "high", "reliab")) or not (
                        constant or word.startswith("consisten") and verified_bounds
                    ):
                        return False
                shape = re.search(r"\b(symmetric|right-skewed|left-skewed|positively skewed|negatively skewed)\b", sentence)
                if shape and not qualified:
                    stated = {"positively skewed": "right-skewed", "negatively skewed": "left-skewed"}.get(shape.group(), shape.group())
                    allowed_shapes = ("symmetric", "uniform") if stated == "symmetric" else (stated,)
                    if fact.get("shape") not in allowed_shapes:
                        return False
            if fact["kind"] == "distribution":
                central_range_claim = re.sub(r"\bnot all (?:the )?(?:values|records|observations)\b", "", sentence)
                central_range_claim = re.sub(r"\b((?:middle|central) half of) all\b", r"\1", central_range_claim)
                central_range_claim = re.sub(
                    r"\b(?:across|among|of|in) all (?:valid |recorded )?(?:entries|values|records|observations)\b",
                    "", central_range_claim,
                )
                if re.search(r"\b(?:all|every)\b.*\b(?:middle half|main range|central range)\b", central_range_claim):
                    return False
                if re.search(r"\bexpected boundaries\b", sentence):
                    return False
                if re.search(r"\b(?:most|majority)\b.*\b(?:middle half|central half)\b", sentence):
                    return False
            if fact["kind"] == "frequency" and fact.get("tied_for_top") and re.search(
                r"\b(?:single|sole|only|unique)\s+(?:most frequent|most common|leader)"
                r"|\bmore often than any other\b", sentence
            ):
                return False
            if fact["kind"] == "frequency" and (metrics.get("top_share") or 0) <= 50 and re.search(
                r"\b(?:dominates?|dominated)\b", sentence
            ):
                return False
            if fact["kind"] in ("comparison", "proportion"):
                for key, rank in (("top_ties", "highest|largest|top"), ("bottom_ties", "lowest|smallest|bottom")):
                    if fact.get(key, 0) > 1 and re.search(r"\b(?:sole|only|unique|single)\s+(?:" + rank + r")\b", sentence):
                        return False
            if fact["kind"] == "trend":
                interval = fact.get("time_interval")
                stated_intervals = re.findall(r"\b(daily|weekly|monthly|yearly)\s+(?:totals?|averages?|values?|spending|sales|revenue)\b", sentence)
                if interval and any(stated != interval for stated in stated_intervals):
                    return False
                change = metrics["net_change"]
                if (metrics.get("start_val") is not None and metrics.get("end_val") is not None
                        and metrics["start_val"] != metrics["end_val"] and re.search(
                            r"\b(?:matching|identical|equal) (?:start and end|first and last)\b"
                            r"|\b(?:first and last|start and end) (?:totals|values|amounts) (?:matched|were (?:identical|equal|the same))\b",
                            sentence,
                        )):
                    return False
                variation = re.search(r"\b(?:fluctuat\w*|varied|moved in both directions)\b", sentence)
                continuous = re.search(r"\b(?:steadily|consistently|continuously|every period|each period|throughout)\b", sentence)
                if variation:
                    if variation.group() != "varied" and not fact.get("moves_both_ways"):
                        return False
                    if variation.group() == "varied" and metrics.get("peak_val") == metrics.get("min_val") and not fact.get("moves_both_ways"):
                        return False
                if re.search(r"\b(?:constant|unchanged (?:across|over)|no variation)\b", sentence) and (
                    metrics.get("peak_val") is None or metrics["peak_val"] != metrics.get("min_val")
                ):
                    return False
                if continuous and (not variation or re.search(
                    r"\b(?:rose|ris\w*|fell|fall\w*|increas\w*|decreas\w*|declin\w*|grew|growth|"
                    r"climb\w*|drop\w*|upward|downward|stable|steady|constant|unchanged)\b", sentence
                )):
                    return False
                if re.search(r"\b(?:(?:consistent|stable|steady) baseline|return(?:ed|ing|s)? to (?:a |the )?baseline)\b", sentence):
                    return False
                if re.search(r"\b(?:stable over time|remained stable|stayed stable)\b", sentence):
                    if not re.search(r"\b(?:from start to finish|between the start and end|from the first period to the last)\b", sentence):
                        return False
                if fact.get("change_magnitude") == "stable" and re.search(
                    r"\b(?:large|sharp|major|substantial|dramatic) (?:increase|decrease|rise|fall|growth|change|drop)\b"
                    r"|\b(?:rose|fell|increased|decreased|grew|dropped) (?:sharply|substantially|dramatically)\b",
                    sentence,
                ):
                    return False
                up = re.search(r"\b(?:rose|risen|increased|climbed|went up|grew|upward|increase of|ended higher|finished higher)\b", sentence)
                down = re.search(r"\b(?:fell|fallen|decreased|declined|dropped|went down|shrank|downward|(?:decrease|decline|drop|reduction) of|ended lower|finished lower)\b", sentence)
                local_extreme = re.search(r"\b(?:peak(?:ed|ing)?|highest|minimum|lowest|low point)\b", sentence)
                overall = re.search(r"\b(?:overall|net change|start to finish|ended|finished|from start|first to last)\b", sentence)
                if interval in {"weekly", "monthly", "yearly"}:
                    if re.search(r"\b(?:increasing|decreasing|upward|downward) trend\b", sentence):
                        return False
                    periods = fact.get("periods", {})
                    dates = DATE.findall(_canonical_periods(sentence, [fact]))
                    endpoints = dates == [periods.get("start_period"), periods.get("end_period")]
                    endpoint_words = re.search(
                        r"\bfirst\b.*\blast\b|\b(?:ended|finished)\b.*\b(?:start(?:ed)?|began|beginning)\b", sentence
                    )
                    if (up or down) and "overall" in sentence and not endpoints and not endpoint_words:
                        return False
                if (overall or not local_extreme) and ((up and change <= 0) or (down and change >= 0)):
                    return False
            if fact["kind"] == "correlation":
                direction = fact.get("direction")
                strength = fact.get("strength")
                if re.search(
                    r"\b(?:result(?:s|ed)? in (?:higher|lower|more|less|an? (?:increase|decrease))|"
                    r"leads? (?:directly )?to|contributes? to|influenc\w*|"
                    r"impact(?:s|ed|ing)?|responsible for|makes?\b.*\b(?:rise|fall|increase|decrease))\b",
                    sentence,
                ):
                    return False
                # A negated consistency claim can describe a negligible linear association.
                consistency_claim = sentence
                if strength == "negligible":
                    consistency_claim = re.sub(
                        r"\b(?:do not|does not|did not|don't|doesn't|didn't) consistently "
                        r"(?=align\b|correspond\b|line up\b|occur together\b|move together\b)", "", sentence
                    )
                if re.search(r"\b(?:always|consistently|every pair|every record)\b", consistency_claim):
                    return False
                if re.search(r"\b(?:no|zero) (?:straight-line|linear) (?:relationship|correlation|association|link)\b", sentence):
                    if metrics.get("correlation") != 0:
                        return False
                if re.search(r"\bno (?:clear|meaningful) (?:straight-line|linear) (?:relationship|correlation|association|link)\b", sentence):
                    if strength != "negligible":
                        return False
                for claimed in ("positive", "negative", "neutral"):
                    if re.search(r"\b" + claimed + r"\s+(?:(?:linear|straight-line)\s+)?(?:relationship|correlation|association|link|pattern)\b", sentence) or re.search(
                        r"\b(?:relationship|correlation|association|link|pattern)\s+(?:is|was)\s+" + claimed + r"\b", sentence
                    ):
                        if direction != claimed:
                            return False
                for claimed in ("strong", "moderate", "weak", "negligible"):
                    if re.search(r"\b" + claimed + r"\s+(?:(?:positive|negative|linear|straight-line)\s+)*(?:relationship|correlation|association|link|pattern)\b", sentence) or re.search(
                        r"\b(?:relationship|correlation|association|link|pattern)\s+(?:is|was)\s+" + claimed + r"\b", sentence
                    ):
                        if strength != claimed:
                            return False
                if (re.search(r"\b(?:same direction|rise together|increase together)\b", sentence) and direction != "positive") or (
                    re.search(r"\b(?:opposite directions|one rises as the other falls)\b", sentence) and direction != "negative"
                ):
                    return False
                if metrics.get("correlation") is None and re.search(r"\b(?:move together|moved together|straight-line pattern was)\b", sentence):
                    return False
    return True


def _diagnostics_enabled():
    return os.getenv("FLASK_DEBUG") == "1" and os.getenv("EXPLANATION_DEBUG") == "1"


def _record_replacement(section, evidence_ids=()):
    if _diagnostics_enabled():
        LOGGER.warning("Statistical fallback replaced %s | evidence %s", section, evidence_ids)


def _log_diagnostic(reason, clause, evidence_ids):
    if clause and _diagnostics_enabled():
        # Keep names, identifiers, email addresses and links out of diagnostic text.
        safe = re.sub(r'["“][^"”]*["”]|\S+@\S+|https?://\S+|\b\d{7,}\b', "[redacted]", clause)
        LOGGER.warning("Explanation diagnostic | %s | evidence %s | %r", reason, evidence_ids, safe)


def _reject(reason, clause=None, evidence_ids=()):
    LOGGER.warning("Gemini explanation validation failed: %s", reason)
    _log_diagnostic(reason, clause, evidence_ids)
    return None


def _scoped_references(section, text_fields, references, extras=()):
    if not isinstance(section, dict) or set(section) != set(text_fields) | {"evidence_ids", *extras}:
        return None
    ids = section["evidence_ids"]
    if not isinstance(ids, list) or not ids or any(not isinstance(key, str) or key not in references for key in ids):
        return None
    if len(set(ids)) != len(ids):
        return None
    if any(not isinstance(section[field], str) or not section[field].strip()
           or len(section[field]) > 600 or any(char in section[field] for char in "<\n") for field in text_fields):
        return None
    return [references[key] for key in ids]


def _check_section(section, text_fields, references, one_goal=False, name="section", extras=()):
    scoped = _scoped_references(section, text_fields, references, extras)
    if not scoped:
        return _reject(name + ": invalid fields, text, or evidence IDs")
    groups = {item[0] for item in scoped}
    if one_goal and len(groups) != 1:
        return _reject(name + ": an insight must cite one goal")

    known_columns = {column.casefold() for _, columns, _ in references.values() for column in columns}
    for field in text_fields:
        sentences = re.split(r"(?<=[.!])\s+", section[field])
        for sentence in sentences:
            # A summary can join claims with natural connectors. Check each clause separately.
            clauses = re.split(r";\s*|,\s+and\s+|\s+(?:while|whereas)\s+"
                               r"|\s+and\s+(?=leads in average\b)", sentence, flags=re.I) if len(groups) > 1 else [sentence]
            for raw_clause in clauses:
                clause = _replace_fact_tokens(raw_clause, section["evidence_ids"], references)
                if "[[" in clause or "]]" in clause:
                    return _reject(name + "." + field + ": invalid fact reference", raw_clause, section["evidence_ids"])
                used_ids = {match[0] for match in FACT_TOKEN.findall(raw_clause)}
                mentioned = {column for column in known_columns
                             if re.search(r"(?<!\w)" + re.escape(column) + r"(?!\w)", clause, re.I)}
                failures = []
                for group in groups:
                    if used_ids and any(references[key][0] != group for key in used_ids):
                        continue
                    entries = [item for item in scoped if item[0] == group]
                    if used_ids:
                        entries = [references[key] for key in section["evidence_ids"] if key in used_ids]
                    columns = entries[0][1]
                    if not mentioned.issubset({column.casefold() for column in columns}):
                        failures.append("column scope")
                        continue
                    facts = [item[2] for item in entries]
                    column_facts = [fact for fact in facts if (fact.get("column") or "").casefold() in mentioned]
                    facts = column_facts or facts
                    if not _numbers_supported(clause, facts, columns):
                        failures.append("numbers or dates")
                    elif not _categories_supported(clause, facts, columns):
                        failures.append("category")
                    elif not all(_trend_extremes_supported(clause, fact) for fact in facts if fact["kind"] == "trend"):
                        failures.append("peak or minimum value/date")
                    elif not _interpretation_supported(clause, facts, columns):
                        failures.append("statistical interpretation")
                    else:
                        break
                else:
                    details = ", ".join(sorted(set(failures))) or "split claims from different goals"
                    return _reject(name + "." + field + ": " + details, raw_clause, section["evidence_ids"])
    return groups


def _next_step_problem(section, references, column_roles):
    legacy = isinstance(section, dict) and set(section) == {"text", "evidence_ids"}
    extras = () if legacy else ("columns", "analysis_type") if isinstance(section, dict) and "analysis_type" in section else ("columns",)
    scoped = _scoped_references(section, ["text"], references, extras)
    if not scoped:
        return "invalid fields or evidence IDs"
    columns = list(dict.fromkeys(column for _, names, _ in scoped for column in names)) if legacy else section["columns"]
    if not isinstance(columns, list) or not columns or any(
        not isinstance(column, str) or (not legacy and column not in column_roles) for column in columns
    ) or len(set(columns)) != len(columns):
        return "unknown, missing, or duplicate column"

    if not isinstance(section.get("analysis_type", "inspect"), str):
        return "invalid analysis type"

    text = section["text"].strip()
    if re.search(r"\b(?:we|the analysis|the results)\s+(?:already\s+)?(?:found|showed|confirmed|proved)\b", text, re.I):
        return "the recommendation reports a completed investigation"
    if re.search(r"\bpearson correlation\b", text, re.I) and all(column_roles.get(column) == "category" for column in columns):
        return "Pearson correlation requires numerical measurements"

    declared = {column.casefold() for column in columns}
    quoted = {value.casefold() for value in QUOTED.findall(text)}
    if (quoted & {column.casefold() for column in column_roles}) - declared:
        return "a quoted dataset column was not declared"
    facts = [item[2] for item in scoped]
    if (any(fact["kind"] in ("outlier", "distribution") and fact["metrics"].get("outlier_count") == 0 for fact in facts)
            and not any((fact["metrics"].get("outlier_count") or 0) > 0 for fact in facts)
            and re.search(r"\b(?:the flagged (?:records|values|observations)|(?:review|inspect|remove|correct|check) (?:the )?(?:flagged|outlying)\b)", text, re.I)):
        return "the suggestion refers to flagged values when none were found"
    if not _numbers_supported(text, facts, columns):
        return "unsupported number or date"
    if not _categories_supported(text, facts, columns):
        return "unsupported quoted name"
    if not _interpretation_supported(text, [], columns):
        return "unsupported interpretation"
    cited_columns = {column.casefold() for _, group_columns, _ in scoped for column in group_columns}
    names = cited_columns & declared
    categories = {value.casefold() for fact in facts for value in fact.get("categories", {}).values()
                  if isinstance(value, str)}
    # Match readable column names too, such as "customer ratings" for customer_rating.
    words = {word for name in names for word in re.findall(r"[^\W_]+", name) if len(word) >= 3 or word == name}
    related = quoted & categories or any(
        re.search(r"(?<!\w)" + re.escape(word) + r"(?:s|es|ing)?(?!\w)", text, re.I) for word in words
    )
    if not related and legacy:
        # A legacy suggestion may refer directly to a result without repeating a column.
        result_terms = {
            "trend": r"periods?|dates?|daily totals",
            "comparison": r"group sizes|group averages|records (?:are )?in each group",
            "frequency": r"categor(?:y|ies)|category counts",
            "correlation": r"scatter plot|point pattern",
            "distribution": r"spread|quartiles",
        }
        related = any(
            fact["kind"] in result_terms and re.search(r"\b(?:" + result_terms[fact["kind"]] + r")\b", text, re.I)
            for fact in facts
        )
    if not names or not related:
        return "the suggestion is unrelated to the cited finding"
    return None


def _validate_card(insight, evidence, references):
    if not isinstance(insight, dict) or set(insight) - {"title", "text", "meaning", "evidence_ids", "indicator"}:
        return _reject("insight: invalid fields")
    has_indicator = "indicator" in insight
    factual = {key: value for key, value in insight.items() if key != "meaning"}
    groups = _check_section(factual, ["title", "text"], references, one_goal=True,
                            name="insight", extras=("indicator",) if has_indicator else ())
    if groups is None:
        return None
    ids = insight["evidence_ids"]
    goal = evidence[next(iter(groups))]
    fact = references[ids[0]][2]
    indicators = fact.get("indicators")
    if indicators is None:
        indicators = {card["stage_label"]: card["highlight_metric"] for card in goal["findings"]}
    label = insight.get("indicator", next(iter(indicators), None))
    if isinstance(label, str):
        label = label.strip().upper()
    if has_indicator and (len(ids) != 1 or not isinstance(label, str) or label not in indicators):
        return _reject("insight: indicator must belong to the cited fact")
    title = _replace_fact_tokens(insight["title"].strip(), ids, references)
    if len(title) > 125:
        return _reject("insight: invalid title length")
    meaning = insight.get("meaning")
    meaning_source = "AI"
    if not _check_section({"meaning": meaning, "evidence_ids": ids}, ["meaning"], references, name="insight"):
        candidates = [card for card in goal["findings"] if card["stage_label"] == label]
        if len(candidates) > 1 and fact.get("column"):
            name = r"(?<!\w)" + re.escape(fact["column"]) + r"(?!\w)"
            candidates = [card for card in candidates if re.search(name, card["title"], re.I)]
        matching = candidates[0] if len(candidates) == 1 else None
        meaning = matching.get("what_it_means", "") if matching else ""
        meaning_source = "Rule-Based Fallback"
        _record_replacement("insight meaning", ids)
    return {
        "goal_id": goal.get("goal_id"),
        "title": format_verified_text(title, [fact], goal["columns"]),
        "stage_label": label or "KEY FINDING",
        "highlight_metric": indicators.get(label, ""),
        "highlight_sub": " \u00b7 ".join(goal["columns"]),
        "icon_type": "lightbulb",
        "takeaway": format_verified_text(_replace_fact_tokens(insight["text"].strip(), ids, references), [fact], goal["columns"]),
        "what_it_means": format_verified_text(_replace_fact_tokens(meaning.strip(), ids, references), [fact], goal["columns"]),
        "takeaway_source": "AI",
        "meaning_source": meaning_source,
    }


def validate_explanation(response, evidence, column_roles=None, fallback=None, next_step_types=None):
    if not isinstance(response, dict) or response.keys() - {"summary", "insights", "next_step"}:
        return _reject("invalid response fields")
    references = {
        f"{index + 1}.{fact_index}": (index, goal["columns"], fact)
        for index, goal in enumerate(evidence)
        for fact_index, fact in enumerate(goal.get("facts", []), 1)
    }
    summary = response.get("summary")
    summary_valid = _check_section(summary, ["text"], references, name="summary") is not None
    if not summary_valid and fallback is None:
        return None
    insights = response.get("insights")
    if not isinstance(insights, list) or not 1 <= len(insights) <= 4:
        _reject("invalid insight count")
        if fallback is None:
            return None
        insights = []
    covered = set()
    titles = set()
    takeaways = set()
    fallback_cards = fallback["insights"] if fallback else []
    checked_cards = []
    for insight in insights:
        ids = insight.get("evidence_ids") if isinstance(insight, dict) else None
        if not isinstance(ids, list) or not ids or any(not isinstance(key, str) or key not in references for key in ids):
            _reject("insight: invalid evidence IDs")
            continue
        group = references[ids[0]][0]
        card = _validate_card(insight, evidence, references)
        if card and (card["title"].casefold() in titles or card["takeaway"].casefold() in takeaways):
            card = _reject("insight: duplicate card")
        if card:
            titles.add(card["title"].casefold())
            takeaways.add(card["takeaway"].casefold())
        checked_cards.append((group, ids, insight.get("indicator"), card))

    # Reserve validated AI cards before choosing replacements for rejected cards.
    cards = fallback_cards.copy() if not insights else []
    for group, ids, label, card in checked_cards:
        if card is None:
            candidates = [item for item in fallback_cards if item["goal_id"] == evidence[group].get("goal_id")]
            matching = [item for item in candidates if item["stage_label"] == label]
            card = next((item for item in matching + candidates if item["title"].casefold() not in titles
                         and item["takeaway"].casefold() not in takeaways), None)
            _record_replacement("insight card", ids)
        if card:
            cards.append(card)
            titles.add(card["title"].casefold())
            takeaways.add(card["takeaway"].casefold())
            covered.add(group)
    for group, goal in enumerate(evidence):
        if insights and group not in covered:
            card = next((item for item in fallback_cards if item["goal_id"] == goal.get("goal_id")), None)
            if not card:
                return _reject("missing goal coverage")
            cards.append(card)
            _record_replacement("missing insight card", (group + 1,))
    if not cards:
        return _reject("no usable insights")
    next_step = response.get("next_step")
    next_step_problem = _next_step_problem(next_step, references, column_roles or {})
    if not next_step_problem and next_step_types is not None:
        analysis_type = next_step.get("analysis_type")
        if analysis_type == "inspect":
            if not next_step.get("columns") or not any(
                references[key][2]["kind"] == "insufficient"
                or (references[key][2]["kind"] == "correlation"
                    and references[key][2]["metrics"].get("correlation") is None)
                for key in next_step["evidence_ids"]
            ):
                next_step_problem = "inspection requires an unusable cited result"
        elif sorted((column_roles or {})[column] for column in next_step.get("columns", [])) != next_step_types.get(analysis_type):
            next_step_problem = "incompatible follow-up analysis or columns"
    if next_step_problem:
        LOGGER.warning("Gemini next step replaced: %s", next_step_problem)
        if isinstance(next_step, dict) and isinstance(next_step.get("text"), str):
            _log_diagnostic("next step: " + next_step_problem, next_step["text"], next_step.get("evidence_ids", ()))
    if not summary_valid:
        _record_replacement("summary", summary.get("evidence_ids", ()) if isinstance(summary, dict) else ())
    sources = {"AI" if summary_valid else "Rule-Based Fallback"}
    for card in cards:
        sources.update((card["takeaway_source"], card["meaning_source"]))
    if next_step_problem:
        sources.add("Rule-Based Fallback")
    else:
        sources.add("AI")
    return {
        "summary": format_verified_text(_replace_fact_tokens(summary["text"].strip(), summary["evidence_ids"], references),
                                         [entry[2] for entry in references.values()], column_roles or
                                         {column for goal in evidence for column in goal["columns"]})
        if summary_valid else fallback["summary"],
        "summary_source": "AI" if summary_valid else "Rule-Based Fallback",
        "insights": cards,
        "recommended_action": None if next_step_problem else next_step["text"].strip(),
        "explanation_source": "Mixed" if len(sources) > 1 else next(iter(sources)),
    }
