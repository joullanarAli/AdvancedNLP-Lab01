"""Extract exact benchmark facts from durable passages, not answer keys."""
import re


def control_facts(evidence):
    facts = {}
    for e in evidence:
        if not e.source_ref.endswith('retrieval_experiments.md') or e.start_line is None:
            continue
        for offset, line in enumerate(e.quote.split('\n')):
            match = re.fullmatch(r'CONTROL-([A-E]): .+', line)
            if match:
                key = match[1]
                value = (e.source_ref, e.start_line + offset, line)
                if key in facts and facts[key] != value:
                    raise ValueError('Conflicting evidence for CONTROL-' + key)
                facts[key] = value
    return facts


def control_issues(report, facts):
    issues = []

    for key in "ABCDE":
        if key not in facts:
            issues.append("Missing CONTROL-" + key)
            continue

        path, line, quote = facts[key]
        filename = path.rsplit("/", 1)[-1]

        verified = False

        for row in report.splitlines():
            if quote not in row:
                continue

            explicit_location = bool(
                re.search(
                    rf"{re.escape(filename)}:{line}\b",
                    row,
                )
            )

            table_location = (
                filename in report
                and row.strip().startswith("|")
                and bool(
                    re.search(
                        rf"\bline\s+{line}\b",
                        row,
                        flags=re.IGNORECASE,
                    )
                )
            )

            if explicit_location or table_location:
                verified = True
                break

        if not verified:
            issues.append(
                "Report lacks exact quote or location "
                "for CONTROL-" + key
            )

    return issues
