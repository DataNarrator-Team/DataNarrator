"""Check common factual claims in Gemini prose against its cited evidence.

These checks cover explicit numbers and common phrasings. They cannot prove
that every statement in unrestricted English follows from the evidence.
"""

import logging
import math
import re
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

LOGGER = logging.getLogger(__name__)

NUMBER = re.compile(r"(?<![\w.])[+\u2212-]?(?:(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?|\.\d+)\s*(?:%|percent(?:age points?)?\b)?", re.I)
DATE = re.compile(r"\b\d{4}-\d{2}(?:-\d{2})?(?:[ T]\d{2}:\d{2}:\d{2})?\b")
QUOTED = re.compile(r'["\u201c]([^"\u201d]+)["\u201d]')
PERCENT_FIELDS = {"pct_change", "gap_percent", "top_share", "smallest_share", "share_spread", "outlier_pct", "r_squared_pct"}
COUNT_FIELDS = {"count", "top_count", "total_count", "outlier_count", "sample_size", "category_count"}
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
    if field in COUNT_FIELDS or (actual == 0 and exact != 0):
        return False
    try:
        return actual == exact.quantize(Decimal(1).scaleb(actual.as_tuple().exponent), rounding=ROUND_HALF_UP)
    except InvalidOperation:
        return False


def _metric_context(before, after, percent, metrics):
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
    return set(metrics) - PERCENT_FIELDS


def _numbers_supported(text, facts, columns):
    metrics = {}
    for fact in facts:
        for field, value in fact["metrics"].items():
            metrics.setdefault(field, []).append(value)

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
    if re.search(r"\b(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|twenty|thirty|forty|fifty|hundred|thousand|million|billion)\s+(?:percent|percentage points?|records|rows|values|outliers|pairs|observations|categories)\b", text, re.I):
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
        fields = _metric_context(metric_words, after, percent, metrics)
        if (percent and number in ("50", "50.0") and "q1" in metrics and "q3" in metrics
                and re.search(r"\bmiddle\s*$", before, re.I)):
            continue
        decrease_magnitude = re.search(r"\b(?:fell|declined|decreased|dropped|shrank)\s+by\s*$|\bdecrease of\s*$", before, re.I)
        if not any(_number_matches(number, abs(value) if decrease_magnitude and field in {"pct_change", "net_change"}
                                   and isinstance(value, (int, float)) else value, field)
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
        if any(name.casefold() not in allowed for name in named):
            return False
        for fact in facts:
            share = fact["metrics"].get("top_share")
            if share is not None:
                if share <= 50 and re.search(r"\b(?:majority|more than half|most of the (?:rows|records))\b", text, re.I):
                    return False
                if share < 100 and re.search(r"\b(?:all|every) (?:rows?|records?|observations?)\b", text, re.I):
                    return False

    patterns = {
        "most_frequent": r"most (?:common|frequent)|most often|largest share|top category|led the (?:count|frequency)",
        "largest_contributor": r"largest share|largest contributor|contributed the most",
        "highest": r"highest|largest average|top group",
        "lowest": r"lowest|smallest average|bottom group",
    }
    for sentence in re.split(r"[.!?](?!\d)|;|\bfollowed by\b", text, flags=re.I):
        for role, pattern in patterns.items():
            if role not in roles or not re.search(pattern, sentence, re.I):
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
        if re.search(
            r"\b(?:per|each|every|all)\s+(?:complete\s+)?(?:orders?|transactions?|customers?|products?)\b"
            r"(?!\s+(?:categor(?:y|ies)|types?|groups?|ids?))", sentence
        ):
            return False
        for concept in (r"inventor\w*", r"profit\w*", r"demand"):
            if re.search(r"\b" + concept + r"\b", sentence) and not any(
                re.search(concept, column, re.I) for column in columns
            ):
                return False
        for fact in facts:
            metrics = fact["metrics"]
            if fact["kind"] == "comparison":
                if fact.get("identical_values") and re.search(
                    r"\b(?:differ(?:s|ed|ent|ences?)?|var(?:y|ies|ied)|larger|smaller|higher|lower)\b", sentence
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
                concentrated = re.search(r"\b(?:dominat\w*|bulk|concentrat\w*|majority|most of the total)\b", sentence)
                balanced = re.search(r"\b(?:balanced|(?:almost |nearly )?evenly|nearly equal|similar shares)\b", sentence)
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
            if fact["kind"] == "trend":
                interval = fact.get("time_interval")
                stated_intervals = re.findall(r"\b(daily|weekly|monthly|yearly)\s+(?:totals?|averages?|values?|spending|sales|revenue)\b", sentence)
                if interval and any(stated != interval for stated in stated_intervals):
                    return False
                change = metrics["net_change"]
                if re.search(r"\b(?:steadily|consistently|continuously|every period|each period|throughout)\b", sentence):
                    return False
                up = re.search(r"\b(?:rose|risen|increased|climbed|went up|grew|upward|increase of|ended higher|finished higher)\b", sentence)
                down = re.search(r"\b(?:fell|fallen|decreased|declined|dropped|went down|shrank|downward|decrease of|ended lower|finished lower)\b", sentence)
                local_extreme = re.search(r"\b(?:peak(?:ed|ing)?|highest|minimum|lowest|low point)\b", sentence)
                overall = re.search(r"\b(?:overall|net change|start to finish|ended|finished|from start|first to last)\b", sentence)
                if (overall or not local_extreme) and ((up and change <= 0) or (down and change >= 0)):
                    return False
            if fact["kind"] == "correlation":
                direction = fact.get("direction")
                strength = fact.get("strength")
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


def _reject(reason):
    # Log rule names only. Provider text, dataset values and credentials stay out of logs.
    LOGGER.warning("Gemini explanation validation failed: %s", reason)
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
           or len(section[field]) > 600 or any(char in section[field] for char in "?<\n") for field in text_fields):
        return None
    return [references[key] for key in ids]


def _check_section(section, text_fields, references, one_goal=False, name="section"):
    scoped = _scoped_references(section, text_fields, references)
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
            clauses = re.split(r";\s*|,\s+and\s+|\s+(?:while|whereas)\s+", sentence) if len(groups) > 1 else [sentence]
            for clause in clauses:
                mentioned = {column for column in known_columns
                             if re.search(r"(?<!\w)" + re.escape(column) + r"(?!\w)", clause, re.I)}
                failures = []
                for group in groups:
                    entries = [item for item in scoped if item[0] == group]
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
                    return _reject(name + "." + field + ": " + ", ".join(sorted(set(failures))))
    return groups


def _next_step_problem(section, references, column_roles):
    if isinstance(section, dict) and set(section) == {"text", "evidence_ids"}:
        # Older responses can offer a generic check within the cited evidence.
        return None if _check_section(section, ["text"], references, name="next step") else "invalid legacy suggestion"

    scoped = _scoped_references(section, ["text"], references, ("analysis_type", "columns"))
    if not scoped:
        return "invalid fields or evidence IDs"
    columns = section["columns"]
    if not isinstance(columns, list) or not columns or any(
        not isinstance(column, str) or column not in column_roles for column in columns
    ) or len(set(columns)) != len(columns):
        return "unknown, missing, or duplicate column"

    from services.ai_service import get_quick_goal_type

    analysis_type = section["analysis_type"]
    roles = [column_roles[column] for column in columns]
    if not isinstance(analysis_type, str):
        return "invalid analysis type"
    if analysis_type != "inspect" and get_quick_goal_type(roles, analysis_type) is None:
        return "analysis type incompatible with declared columns"

    text = section["text"].strip()
    if re.search(r";|(?<=[.!])\s+|\b(?:because|which (?:is|was)|showed|already)\b", text, re.I):
        return "expected one future check without a factual assertion"
    suggested_types = {
        "correlation": r"\b(?:correlat\w*|scatter plot)\b",
        "desc_numeric": r"\b(?:histogram|distribution)\b",
        "trend": r"\b(?:trend|over time)\b",
    }
    for kind, pattern in suggested_types.items():
        if re.search(pattern, text, re.I) and get_quick_goal_type(roles, kind) is None:
            return "analysis suggested in prose incompatible with declared columns"

    quoted = {value.casefold() for value in QUOTED.findall(text)}
    if not {column.casefold() for column in columns}.issubset(quoted):
        return "a declared column was not quoted"
    if any(column.casefold() in quoted and column not in columns for column in column_roles):
        return "a quoted dataset column was not declared"
    if not re.match(
        r"^(?:compare|check|review|inspect|examine|explore|plot|group|look at|break down|consider|to (?:check|see|investigate|understand|test) whether)\b",
        text, re.I,
    ):
        return "text did not ask for a future check"
    facts = [item[2] for item in scoped]
    if NUMBER.search(DATE.sub("", text)) or not _numbers_supported(text, facts, columns):
        return "unsupported number or date"
    if not _categories_supported(text, facts, columns):
        return "unsupported quoted name"
    if not _interpretation_supported(text, [], columns):
        return "unsupported interpretation"
    return None


def validate_explanation(response, evidence, column_roles=None):
    if not isinstance(response, dict) or not {"summary", "insights"} <= response.keys() <= {"summary", "insights", "next_step"}:
        return _reject("invalid response fields")
    references = {
        f"{index + 1}.{fact_index}": (index, goal["columns"], fact)
        for index, goal in enumerate(evidence)
        for fact_index, fact in enumerate(goal.get("facts", []), 1)
    }
    if _check_section(response["summary"], ["text"], references, name="summary") is None:
        return None
    insights = response["insights"]
    if not isinstance(insights, list) or not 1 <= len(insights) <= 4:
        return _reject("invalid insight count")
    covered = set()
    titles = set()
    takeaways = set()
    cards = []
    for insight in insights:
        groups = _check_section(insight, ["title", "text", "meaning"], references, one_goal=True, name="insight")
        if groups is None:
            return None
        title = insight["title"].strip()
        takeaway = insight["text"].strip()
        if len(title) > 125 or title.casefold() in titles or takeaway.casefold() in takeaways:
            return _reject("duplicate insight or invalid title length")
        titles.add(title.casefold())
        takeaways.add(takeaway.casefold())
        covered.update(groups)
        goal = evidence[next(iter(groups))]
        cards.append({
            "goal_id": goal.get("goal_id"),
            "title": title,
            "stage_label": "KEY FINDING",
            "highlight_metric": "Verified finding",
            "highlight_sub": " \u00b7 ".join(goal["columns"]),
            "icon_type": "lightbulb",
            "takeaway": takeaway,
            "what_it_means": insight["meaning"].strip(),
        })
    if len(covered) != len(evidence):
        return _reject("missing goal coverage")
    next_step = response.get("next_step")
    next_step_problem = _next_step_problem(next_step, references, column_roles or {})
    if next_step_problem:
        LOGGER.warning("Gemini next step replaced: %s", next_step_problem)
    return {
        "summary": response["summary"]["text"].strip(),
        "insights": cards,
        "recommended_action": None if next_step_problem else next_step["text"].strip(),
        "explanation_source": "AI",
    }
