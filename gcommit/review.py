from __future__ import annotations

from dataclasses import dataclass
import json
import os
import re

from .config import (
    DEFAULT_FAST_CHARS,
    DEFAULT_FAST_OUTPUT_TOKENS,
    DEFAULT_REVIEW_CHARS,
    DEFAULT_REVIEW_MAX_CHUNKS,
    DEFAULT_REVIEW_OUTPUT_TOKENS,
)
from .diff import StagedSnapshot, cap_text, int_env, parse_name_status
from .subject import (
    GeneratedMessage,
    changed_categories,
    fallback_subject,
    format_category_subject,
    readable_name,
    subject_is_grounded,
)


STRING_ARRAY_SCHEMA = {"type": "array", "items": {"type": "string"}}

CHUNK_REVIEW_SCHEMA = {
    "type": "object",
    "properties": {
        "covered_files": STRING_ARRAY_SCHEMA,
        "summary": {"type": "string"},
        "risks": STRING_ARRAY_SCHEMA,
        "missing_tests": STRING_ARRAY_SCHEMA,
        "commit_terms": STRING_ARRAY_SCHEMA,
    },
    "required": ["covered_files", "summary", "risks", "missing_tests", "commit_terms"],
}

FINAL_REVIEW_SCHEMA = {
    "type": "object",
    "properties": {
        "subject": {"type": "string"},
        "body": {"type": "string"},
        "summary": {"type": "string"},
        "risks": STRING_ARRAY_SCHEMA,
        "test_suggestions": STRING_ARRAY_SCHEMA,
        "confidence": {"type": "string", "enum": ["low", "medium", "high"]},
        "files_covered": STRING_ARRAY_SCHEMA,
    },
    "required": ["subject", "body", "summary", "risks", "test_suggestions", "confidence", "files_covered"],
}


@dataclass(frozen=True)
class ReviewChunk:
    files: list[str]
    text: str


@dataclass(frozen=True)
class ChunkReview:
    covered_files: list[str]
    summary: str
    risks: list[str]
    missing_tests: list[str]
    commit_terms: list[str]


def generate_auto_feedback(
    snapshot: StagedSnapshot,
    model: str,
    base_url: str,
    rejected: list[str],
    model_client,
) -> GeneratedMessage:
    if not rejected:
        message = caveman_message(snapshot)
        if message is not None:
            return message
    return generate_fast_feedback(snapshot, model, base_url, rejected, model_client)


def generate_fast_feedback(
    snapshot: StagedSnapshot,
    model: str,
    base_url: str,
    rejected: list[str],
    model_client,
) -> GeneratedMessage:
    validation_note = ""
    last_model_text = ""
    rejected_message = None
    fallback = fallback_message(snapshot, [])

    for _attempt in range(2):
        prompt = build_fast_prompt(snapshot, rejected, validation_note)
        raw = model_client(
            prompt,
            model,
            base_url,
            schema=FINAL_REVIEW_SCHEMA,
            num_predict=DEFAULT_FAST_OUTPUT_TOKENS,
            temperature=0,
        )
        last_model_text = raw.strip()
        message, validation_note, rejected_candidate = validate_final_response(snapshot, raw, last_model_text, fallback)
        if message is not None:
            return message
        if rejected_candidate is not None:
            rejected_message = rejected_candidate

    return GeneratedMessage(
        subject=fallback.subject,
        model_text=last_model_text,
        used_fallback=True,
        fallback_reason=validation_note,
        body=fallback.body,
        summary=fallback.summary,
        risks=fallback.risks,
        test_suggestions=fallback.test_suggestions,
        confidence="low",
        files_covered=snapshot.files,
        rejected_message=rejected_message,
    )


def generate_commit_feedback(
    snapshot: StagedSnapshot,
    model: str,
    base_url: str,
    rejected: list[str],
    model_client,
) -> GeneratedMessage:
    chunks = build_review_chunks(snapshot)
    chunk_reviews = [
        review_chunk(snapshot, chunk, model, base_url, model_client)
        for chunk in chunks
    ]

    validation_note = ""
    last_model_text = ""
    rejected_message = None
    expected_files = snapshot.files
    fallback = fallback_message(snapshot, chunk_reviews)

    for _attempt in range(2):
        prompt = build_reduce_prompt(snapshot, chunk_reviews, rejected, validation_note)
        raw = model_client(
            prompt,
            model,
            base_url,
            schema=FINAL_REVIEW_SCHEMA,
            num_predict=DEFAULT_REVIEW_OUTPUT_TOKENS,
            temperature=0,
        )
        last_model_text = raw.strip()

        message, validation_note, rejected_candidate = validate_final_response(snapshot, raw, last_model_text, fallback)
        if message is None:
            if rejected_candidate is not None:
                rejected_message = rejected_candidate
            continue
        return message

    return GeneratedMessage(
        subject=fallback.subject,
        model_text=last_model_text,
        used_fallback=True,
        fallback_reason=validation_note,
        body=fallback.body,
        summary=fallback.summary,
        risks=fallback.risks,
        test_suggestions=fallback.test_suggestions,
        confidence="low",
        files_covered=expected_files,
        rejected_message=rejected_message,
    )


def caveman_message(snapshot: StagedSnapshot) -> GeneratedMessage | None:
    paths = snapshot.files
    entries = parse_name_status(snapshot.name_status)
    statuses = {status[0] for status, _paths in entries}
    top_dirs = {path.split("/", 1)[0] for path in paths if "/" in path}

    if not paths:
        return None

    if statuses == {"A"} and "gcommit" in top_dirs and "g" in paths:
        return deterministic_message(snapshot, "Add gcommit", "Added the gcommit wrapper and support files.")

    if len(paths) == 1:
        action = "Update"
        if "A" in statuses:
            action = "Add"
        elif "D" in statuses:
            action = "Remove"
        elif "R" in statuses:
            action = "Rename"
        subject = f"{action} {readable_name(paths[0])}"
        return deterministic_message(snapshot, subject, f"{action} {paths[0]}.")

    categories = changed_categories(paths, require_all=True)
    if categories:
        subject = format_category_subject(categories)
        return deterministic_message(snapshot, subject, "Updated " + ", ".join(paths) + ".")

    if all("/" in path for path in paths):
        first_dirs = [path.split("/", 1)[0] for path in paths]
        if len(set(first_dirs)) == 1:
            subject = f"Update {readable_name(first_dirs[0])}"
            return deterministic_message(snapshot, subject, "Updated files under " + first_dirs[0] + ".")

    return None


def deterministic_message(snapshot: StagedSnapshot, subject: str, summary: str) -> GeneratedMessage:
    return GeneratedMessage(
        subject=subject,
        model_text="",
        used_fallback=True,
        summary=summary,
        confidence="high",
        files_covered=snapshot.files,
    )


def build_fast_prompt(snapshot: StagedSnapshot, rejected: list[str], validation_note: str) -> str:
    rejected_block = ""
    if rejected:
        rejected_block = "\nRejected subjects to avoid:\n" + "\n".join(f"- {subject}" for subject in rejected)

    validation_block = ""
    if validation_note:
        validation_block = "\nValidation failure to fix:\n" + validation_note + "\n"

    patch_limit = int_env("GCOMMIT_FAST_CHARS", DEFAULT_FAST_CHARS)
    return f"""Produce commit feedback for all staged changes.

Return JSON only matching the provided schema.
The files_covered field must include every staged file exactly as listed.

For the subject, focus on the bigger picture: describe what this change
accomplishes as a whole, not a line-by-line account of the diff.
Write it as a Conventional Commits line: type(optional scope): description.
Choose type from feat, fix, refactor, perf, docs, test, build, ci, chore based
on the dominant intent. Use imperative mood, lowercase after the colon, no
trailing period. The subject must cover every changed area, not just the first
or most obvious file.
Do not invent risks or tests. Use empty arrays when there is no concrete issue.

Repository: {snapshot.repo}

Complete staged file inventory:
{snapshot.name_status or "(none)"}

Staged numstat:
{snapshot.numstat or "(none)"}

Staged stat:
{snapshot.stat or "(none)"}

Staged patch excerpt:
{cap_text(snapshot.patch or "(none)", patch_limit)}
{rejected_block}
{validation_block}
"""


def validate_final_response(
    snapshot: StagedSnapshot,
    raw: str,
    model_text: str,
    fallback: GeneratedMessage,
) -> tuple[GeneratedMessage | None, str, GeneratedMessage | None]:
    try:
        parsed = parse_json_object(raw)
    except RuntimeError as exc:
        return None, f"Previous response was not valid JSON: {exc}", None

    message = message_from_review(parsed, model_text)
    if not message.subject:
        return None, "Previous response did not include a commit subject.", None

    missing_files = missing_covered_files(snapshot.files, message.files_covered)
    if missing_files:
        return None, "Previous response did not cover these staged files: " + ", ".join(missing_files), None

    if not subject_is_grounded(message.subject, snapshot.name_status, snapshot.patch, fallback.subject):
        note = f"Previous subject was not grounded in every staged change: {message.subject}"
        return None, note, message

    return message, "", None


def build_review_chunks(snapshot: StagedSnapshot) -> list[ReviewChunk]:
    expected_files = snapshot.files
    patch_chunks = split_patch_by_file(snapshot.patch)
    chunk_by_file = {file: chunk for file, chunk in patch_chunks}
    review_chunks = []
    chunk_limit = int_env("GCOMMIT_REVIEW_CHARS", DEFAULT_REVIEW_CHARS)

    for status, paths in parse_name_status(snapshot.name_status):
        if not paths:
            continue
        file = paths[-1]
        raw_patch = chunk_by_file.get(file, "")
        metadata = "\n".join(
            [
                f"FILE: {file}",
                f"STATUS: {status}",
                "PATCH:",
                cap_text(raw_patch or "(no textual patch; possibly binary, generated, or mode-only)", chunk_limit),
            ]
        )
        review_chunks.append(ReviewChunk(files=[file], text=metadata))

    max_chunks = positive_int_env("GCOMMIT_REVIEW_MAX_CHUNKS", DEFAULT_REVIEW_MAX_CHUNKS)
    if len(review_chunks) <= max_chunks:
        return review_chunks

    kept = review_chunks[: max_chunks - 1]
    overflow = review_chunks[max_chunks - 1 :]
    overflow_files = [file for chunk in overflow for file in chunk.files]
    overflow_text = "\n\n".join(cap_text(chunk.text, max(1000, chunk_limit // 4)) for chunk in overflow)
    kept.append(
        ReviewChunk(
            files=overflow_files,
            text="FILES IN THIS COMBINED CHUNK:\n"
            + "\n".join(overflow_files)
            + "\n\nPATCH EXCERPTS:\n"
            + cap_text(overflow_text, chunk_limit),
        )
    )
    return kept or [ReviewChunk(files=expected_files, text=snapshot.stat or snapshot.name_status)]


def split_patch_by_file(patch: str) -> list[tuple[str, str]]:
    chunks = []
    current = []

    for line in patch.splitlines():
        if line.startswith("diff --git ") and current:
            chunks.append(resolve_patch_chunk(current))
            current = []
        current.append(line)

    if current:
        chunks.append(resolve_patch_chunk(current))

    return [(file, text) for file, text in chunks if file]


def resolve_patch_chunk(lines: list[str]) -> tuple[str, str]:
    file = ""
    for line in lines:
        if line.startswith("+++ b/"):
            file = line[6:]
            break
    if not file:
        for line in lines:
            if line.startswith("--- a/"):
                file = line[6:]
                break
    if not file and lines:
        match = re.match(r"diff --git a/(.+?) b/(.+)$", lines[0])
        if match:
            file = match.group(2)
    return file, "\n".join(lines)


def review_chunk(snapshot: StagedSnapshot, chunk: ReviewChunk, model: str, base_url: str, model_client) -> ChunkReview:
    prompt = build_chunk_prompt(snapshot, chunk)
    raw = model_client(
        prompt,
        model,
        base_url,
        schema=CHUNK_REVIEW_SCHEMA,
        num_predict=600,
        temperature=0,
    )

    try:
        parsed = parse_json_object(raw)
    except RuntimeError:
        return ChunkReview(
            covered_files=chunk.files,
            summary="Could not parse structured review for " + ", ".join(chunk.files),
            risks=[],
            missing_tests=[],
            commit_terms=[readable_commit_term(file) for file in chunk.files],
        )

    covered_files = normalize_file_list(parsed.get("covered_files"), chunk.files)
    return ChunkReview(
        covered_files=covered_files,
        summary=string_value(parsed.get("summary")),
        risks=string_list(parsed.get("risks")),
        missing_tests=string_list(parsed.get("missing_tests")),
        commit_terms=string_list(parsed.get("commit_terms")),
    )


def build_chunk_prompt(snapshot: StagedSnapshot, chunk: ReviewChunk) -> str:
    return f"""Review this staged diff chunk for commit feedback.

Return JSON only matching the provided schema.
In the summary, focus on the bigger picture: what this change accomplishes and
why, not a line-by-line restatement of the diff.
Do not invent facts. Only mention risks supported by this chunk.

Repository: {snapshot.repo}

Complete staged file inventory:
{snapshot.name_status or "(none)"}

Chunk files:
{chr(10).join(chunk.files)}

Chunk:
{chunk.text}
"""


def build_reduce_prompt(
    snapshot: StagedSnapshot,
    chunk_reviews: list[ChunkReview],
    rejected: list[str],
    validation_note: str,
) -> str:
    rejected_block = ""
    if rejected:
        rejected_block = "\nRejected subjects to avoid:\n" + "\n".join(f"- {subject}" for subject in rejected)

    validation_block = ""
    if validation_note:
        validation_block = "\nValidation failure to fix:\n" + validation_note + "\n"

    reviews = [
        {
            "covered_files": review.covered_files,
            "summary": review.summary,
            "risks": review.risks,
            "missing_tests": review.missing_tests,
            "commit_terms": review.commit_terms,
        }
        for review in chunk_reviews
    ]

    return f"""Produce commit feedback for all staged changes.

Return JSON only matching the provided schema.
The final files_covered field must include every staged file exactly as listed.

For the subject, focus on the bigger picture: describe what this change
accomplishes as a whole, not a line-by-line account of the diff.
Write it as a Conventional Commits line: type(optional scope): description.
Choose type from feat, fix, refactor, perf, docs, test, build, ci, chore based
on the dominant intent. Use imperative mood, lowercase after the colon, no
trailing period. The subject must cover every changed area, not just the first
or most obvious file. Keep it concise but do not omit staged areas to make it
shorter.

Repository: {snapshot.repo}

Complete staged file inventory:
{snapshot.name_status or "(none)"}

Staged stat:
{snapshot.stat or "(none)"}

Chunk reviews:
{json.dumps(reviews, indent=2)}
{rejected_block}
{validation_block}
"""


def message_from_review(parsed: dict, model_text: str) -> GeneratedMessage:
    return GeneratedMessage(
        subject=string_value(parsed.get("subject")),
        body=string_value(parsed.get("body")),
        summary=string_value(parsed.get("summary")),
        risks=string_list(parsed.get("risks")),
        test_suggestions=string_list(parsed.get("test_suggestions")),
        confidence=confidence_value(parsed.get("confidence")),
        files_covered=string_list(parsed.get("files_covered")),
        model_text=model_text,
    )


def fallback_message(snapshot: StagedSnapshot, chunk_reviews: list[ChunkReview]) -> GeneratedMessage:
    risks = unique_strings(risk for review in chunk_reviews for risk in review.risks)
    tests = unique_strings(test for review in chunk_reviews for test in review.missing_tests)
    summaries = [review.summary for review in chunk_reviews if review.summary]
    summary = " ".join(summaries[:3]) or "Updated staged files."
    subject = fallback_subject(snapshot.name_status, snapshot.patch)
    body = summary if len(snapshot.files) > 1 else ""
    return GeneratedMessage(
        subject=subject,
        body=body,
        summary=summary,
        risks=risks,
        test_suggestions=tests,
        files_covered=snapshot.files,
        model_text="",
        used_fallback=True,
    )


def missing_covered_files(expected: list[str], covered: list[str]) -> list[str]:
    normalized_covered = {normalize_path(file) for file in covered}
    return [file for file in expected if normalize_path(file) not in normalized_covered]


def normalize_file_list(value, fallback: list[str]) -> list[str]:
    files = string_list(value)
    return files or fallback


def parse_json_object(text: str) -> dict:
    stripped = text.strip()
    stripped = re.sub(r"^```(?:json)?\s*", "", stripped)
    stripped = re.sub(r"\s*```$", "", stripped)
    if not stripped.startswith("{"):
        start = stripped.find("{")
        end = stripped.rfind("}")
        if start == -1 or end == -1 or end < start:
            raise RuntimeError("response did not contain a JSON object")
        stripped = stripped[start : end + 1]

    try:
        parsed = json.loads(stripped)
    except json.JSONDecodeError as exc:
        raise RuntimeError(str(exc)) from exc
    if not isinstance(parsed, dict):
        raise RuntimeError("response JSON was not an object")
    return parsed


def string_value(value) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value.strip()
    return str(value).strip()


def string_list(value) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [value.strip()] if value.strip() else []
    if isinstance(value, list):
        return [string_value(item) for item in value if string_value(item)]
    return [string_value(value)] if string_value(value) else []


def confidence_value(value) -> str:
    value = string_value(value).lower()
    if value in {"low", "medium", "high"}:
        return value
    return "low"


def unique_strings(values) -> list[str]:
    seen = set()
    result = []
    for value in values:
        normalized = value.strip()
        if normalized and normalized not in seen:
            seen.add(normalized)
            result.append(normalized)
    return result


def normalize_path(path: str) -> str:
    return path.strip().removeprefix("./")


def readable_commit_term(path: str) -> str:
    return path.rsplit("/", 1)[-1].split(".", 1)[0].replace("-", " ").replace("_", " ")


def positive_int_env(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if not raw:
        return default
    try:
        return max(1, int(raw))
    except ValueError:
        return default
