"""Safely synchronize the Django catalog from the static web data files.

The source files deliberately remain JavaScript modules for the static app.  This
command accepts only the small literal subset used by those files and never
executes JavaScript (or Python assembled from it).
"""

from __future__ import annotations

import ast
import math
import re
from pathlib import Path
from typing import Any

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from api.models import Course, Restaurant


MAX_SOURCE_BYTES = 2 * 1024 * 1024
MAX_OBJECT_LINE_CHARS = 64 * 1024
MAX_OBJECTS = 1_000
MAX_NESTING_DEPTH = 20

COURSE_FIELDS = frozenset(
    {
        "id",
        "name",
        "type",
        "region",
        "lat",
        "lng",
        "distance",
        "duration",
        "difficulty",
        "env",
        "start",
        "end",
        "desc",
        "parking",
        "toilet",
        "store",
        "pet",
        "best",
        "night",
        "weather",
        "safety",
        "minDistance",
        "minDuration",
        "coords",
        "restaurants",
        "reason",
        "scene",
    }
)

RESTAURANT_FIELDS = frozenset(
    {
        "id",
        "name",
        "region",
        "lat",
        "lng",
        "menu",
        "price",
        "hours",
        "breakTime",
        "closed",
        "parking",
        "solo",
        "takeout",
        "category",
        "travelMode",
        "travelMin",
        "reason",
        "courses",
        "verified",
        "osmUrl",
    }
)

COURSE_IMAGE_URL = (
    f"{settings.PUBLIC_FRONTEND_URL.rstrip('/')}/static/assets/hondigil-jeju-hero.webp"
)

_IDENTIFIER = re.compile(r"[A-Za-z][A-Za-z0-9_]*")
_NUMBER = re.compile(r"-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?")
_HEX = frozenset("0123456789abcdefABCDEF")


class CatalogFormatError(ValueError):
    """Raised when a source file is outside the permitted literal format."""


def _decode_js_string(source: str, start: int) -> tuple[str, int]:
    quote = source[start]
    output: list[str] = []
    index = start + 1
    simple_escapes = {
        "'": "'",
        '"': '"',
        "\\": "\\",
        "/": "/",
        "b": "\b",
        "f": "\f",
        "n": "\n",
        "r": "\r",
        "t": "\t",
    }

    while index < len(source):
        character = source[index]
        if character == quote:
            return "".join(output), index + 1
        if character == "\\":
            index += 1
            if index >= len(source):
                raise CatalogFormatError("unfinished string escape")
            escaped = source[index]
            if escaped == "u":
                digits = source[index + 1 : index + 5]
                if len(digits) != 4 or any(value not in _HEX for value in digits):
                    raise CatalogFormatError("invalid unicode escape")
                codepoint = int(digits, 16)
                if 0xD800 <= codepoint <= 0xDFFF:
                    raise CatalogFormatError("unicode surrogate escapes are not permitted")
                output.append(chr(codepoint))
                index += 5
                continue
            if escaped not in simple_escapes:
                raise CatalogFormatError("unsupported string escape")
            output.append(simple_escapes[escaped])
            index += 1
            continue
        if ord(character) < 0x20 or 0xD800 <= ord(character) <= 0xDFFF:
            raise CatalogFormatError("control characters and surrogates are not permitted")
        output.append(character)
        index += 1

    raise CatalogFormatError("unterminated string")


def _normalize_js_literal(source: str) -> str:
    """Normalize a strict JS-literal subset into a Python literal string."""

    output: list[str] = []
    brackets: list[str] = []
    index = 0
    while index < len(source):
        character = source[index]
        if character.isspace():
            output.append(character)
            index += 1
            continue
        if character in {"'", '"'}:
            value, index = _decode_js_string(source, index)
            output.append(repr(value))
            continue
        if character.isalpha():
            match = _IDENTIFIER.match(source, index)
            if match is None:  # pragma: no cover - guarded by isalpha
                raise CatalogFormatError("invalid identifier")
            identifier = match.group(0)
            next_index = match.end()
            lookahead = next_index
            while lookahead < len(source) and source[lookahead].isspace():
                lookahead += 1
            if lookahead < len(source) and source[lookahead] == ":":
                output.append(repr(identifier))
            elif identifier == "true":
                output.append("True")
            elif identifier == "false":
                output.append("False")
            elif identifier == "null":
                output.append("None")
            else:
                raise CatalogFormatError("identifiers are only permitted as object keys")
            index = next_index
            continue
        if character == "-" or character.isdigit():
            match = _NUMBER.match(source, index)
            if match is None:
                raise CatalogFormatError("invalid number")
            number = match.group(0)
            next_index = match.end()
            if next_index < len(source) and not (
                source[next_index].isspace() or source[next_index] in ",]}"
            ):
                raise CatalogFormatError("invalid character after number")
            output.append(number)
            index = next_index
            continue
        if character in "[{":
            brackets.append("]" if character == "[" else "}")
            if len(brackets) > MAX_NESTING_DEPTH:
                raise CatalogFormatError("literal nesting is too deep")
            output.append(character)
            index += 1
            continue
        if character in "]}":
            if not brackets or brackets.pop() != character:
                raise CatalogFormatError("mismatched literal brackets")
            output.append(character)
            index += 1
            continue
        if character in ":,":
            output.append(character)
            index += 1
            continue
        raise CatalogFormatError("unsupported token")

    if brackets:
        raise CatalogFormatError("unfinished literal brackets")
    return "".join(output)


def _reject_duplicate_keys(tree: ast.AST) -> None:
    for node in ast.walk(tree):
        if not isinstance(node, ast.Dict):
            continue
        keys: set[str] = set()
        for key in node.keys:
            if not isinstance(key, ast.Constant) or not isinstance(key.value, str):
                raise CatalogFormatError("object keys must be strings")
            if key.value in keys:
                raise CatalogFormatError("duplicate object key")
            keys.add(key.value)


def _parse_object(source: str) -> dict[str, Any]:
    try:
        normalized = _normalize_js_literal(source)
        tree = ast.parse(normalized, mode="eval")
        _reject_duplicate_keys(tree)
        value = ast.literal_eval(tree)
    except (CatalogFormatError, MemoryError, RecursionError, SyntaxError, ValueError) as error:
        if isinstance(error, CatalogFormatError):
            raise
        raise CatalogFormatError("invalid literal object") from error
    if not isinstance(value, dict):
        raise CatalogFormatError("each catalog item must be an object")
    return value


def load_js_object_array(path: Path, export_name: str) -> list[dict[str, Any]]:
    """Read one literal object per line from an exact ES module wrapper."""

    try:
        size = path.stat().st_size
    except OSError as error:
        raise CatalogFormatError("source file is unavailable") from error
    if not 0 < size <= MAX_SOURCE_BYTES:
        raise CatalogFormatError("source file size is outside the permitted range")

    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeError) as error:
        raise CatalogFormatError("source file must be readable UTF-8") from error

    significant_indexes = [
        index
        for index, line in enumerate(lines)
        if line.strip() and not line.strip().startswith("//")
    ]
    if len(significant_indexes) < 2:
        raise CatalogFormatError("source file is incomplete")
    first_index = significant_indexes[0]
    last_index = significant_indexes[-1]
    if lines[first_index].strip() != f"export const {export_name} = [":
        raise CatalogFormatError("unexpected export declaration")
    if lines[last_index].strip() != "];":
        raise CatalogFormatError("unexpected export terminator")

    object_lines: list[tuple[int, str, bool]] = []
    for line_number, raw_line in enumerate(lines[first_index + 1 : last_index], start=first_index + 2):
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("//"):
            continue
        if len(stripped) > MAX_OBJECT_LINE_CHARS:
            raise CatalogFormatError(f"object on line {line_number} is too large")
        has_comma = stripped.endswith(",")
        literal = stripped[:-1].rstrip() if has_comma else stripped
        if not literal.startswith("{") or not literal.endswith("}"):
            raise CatalogFormatError(f"line {line_number} must contain exactly one object")
        object_lines.append((line_number, literal, has_comma))

    if not object_lines or len(object_lines) > MAX_OBJECTS:
        raise CatalogFormatError("catalog object count is outside the permitted range")
    for _line_number, _literal, has_comma in object_lines[:-1]:
        if not has_comma:
            raise CatalogFormatError("non-final objects must end with a comma")
    if object_lines[-1][2]:
        raise CatalogFormatError("the final object must not have a trailing comma")

    objects: list[dict[str, Any]] = []
    for line_number, literal, _has_comma in object_lines:
        try:
            objects.append(_parse_object(literal))
        except CatalogFormatError as error:
            raise CatalogFormatError(f"invalid object on line {line_number}: {error}") from error
    return objects


def _expect_schema(item: dict[str, Any], expected: frozenset[str], label: str) -> None:
    fields = frozenset(item)
    if fields != expected:
        missing = ", ".join(sorted(expected - fields)) or "none"
        extra = ", ".join(sorted(fields - expected)) or "none"
        raise CatalogFormatError(f"{label} has an unexpected schema (missing: {missing}; extra: {extra})")


def _expect_string(value: Any, label: str, *, allow_empty: bool = False) -> str:
    if not isinstance(value, str):
        raise CatalogFormatError(f"{label} must be a string")
    if not allow_empty and not value.strip():
        raise CatalogFormatError(f"{label} must not be empty")
    if any(ord(character) < 0x20 or ord(character) == 0x7F for character in value):
        raise CatalogFormatError(f"{label} contains a control character")
    return value.strip()


def _expect_number(value: Any, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise CatalogFormatError(f"{label} must be a number")
    number = float(value)
    if not math.isfinite(number):
        raise CatalogFormatError(f"{label} must be finite")
    return number


def _expect_positive_integer(value: Any, label: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise CatalogFormatError(f"{label} must be a positive integer")
    return value


def _expect_bool_or_none(value: Any, label: str) -> bool | None:
    if value is not None and not isinstance(value, bool):
        raise CatalogFormatError(f"{label} must be a boolean or null")
    return value


def _expect_string_list(value: Any, label: str, *, allow_empty: bool = True) -> list[str]:
    if not isinstance(value, list) or (not allow_empty and not value):
        raise CatalogFormatError(f"{label} must be a string array")
    output = [_expect_string(item, label) for item in value]
    if len(output) != len(set(output)):
        raise CatalogFormatError(f"{label} contains a duplicate")
    return output


def _validate_course_source(item: dict[str, Any], index: int) -> tuple[dict[str, Any], list[str]]:
    label = f"course #{index}"
    _expect_schema(item, COURSE_FIELDS, label)
    course_id = _expect_string(item["id"], f"{label}.id")
    course_type_label = _expect_string(item["type"], f"{label}.type")
    type_map = {"러닝": Course.Type.RUN, "트래킹": Course.Type.WALK}
    if course_type_label not in type_map:
        raise CatalogFormatError(f"{label}.type is not supported")

    coords = item["coords"]
    if not isinstance(coords, list) or len(coords) < 2:
        raise CatalogFormatError(f"{label}.coords must contain at least two points")
    route: list[list[float]] = []
    for point_index, point in enumerate(coords, start=1):
        if not isinstance(point, list) or len(point) != 2:
            raise CatalogFormatError(f"{label}.coords point #{point_index} is invalid")
        route.append(
            [
                _expect_number(point[0], f"{label}.coords latitude"),
                _expect_number(point[1], f"{label}.coords longitude"),
            ]
        )

    source_lat = _expect_number(item["lat"], f"{label}.lat")
    source_lng = _expect_number(item["lng"], f"{label}.lng")
    if not math.isclose(source_lat, route[0][0], abs_tol=1e-9) or not math.isclose(
        source_lng, route[0][1], abs_tol=1e-9
    ):
        raise CatalogFormatError(f"{label} start coordinates disagree with its route")

    for boolean_field in ("parking", "toilet", "store"):
        if not isinstance(item[boolean_field], bool):
            raise CatalogFormatError(f"{label}.{boolean_field} must be a boolean")
    _expect_number(item["minDistance"], f"{label}.minDistance")
    _expect_positive_integer(item["minDuration"], f"{label}.minDuration")
    env = _expect_string(item["env"], f"{label}.env")
    weather = _expect_string(item["weather"], f"{label}.weather")
    safety = _expect_string(item["safety"], f"{label}.safety")
    restaurant_ids = _expect_string_list(item["restaurants"], f"{label}.restaurants")

    defaults = {
        "id": course_id,
        "name": _expect_string(item["name"], f"{label}.name"),
        "type": type_map[course_type_label],
        "type_label": course_type_label,
        "distance": _expect_number(item["distance"], f"{label}.distance"),
        "duration_min": _expect_positive_integer(item["duration"], f"{label}.duration"),
        "difficulty": _expect_string(item["difficulty"], f"{label}.difficulty"),
        "region": _expect_string(item["region"], f"{label}.region"),
        "description": _expect_string(item["desc"], f"{label}.desc"),
        "image": COURSE_IMAGE_URL,
        "image_alt": f"{_expect_string(item['name'], f'{label}.name')} 코스 안내 이미지",
        "start_name": _expect_string(item["start"], f"{label}.start"),
        "end_name": _expect_string(item["end"], f"{label}.end"),
        "start_lat": source_lat,
        "start_lng": source_lng,
        "end_lat": route[-1][0],
        "end_lng": route[-1][1],
        "route": route,
        "caution": f"{weather} {safety}",
        "supplies": ["물", "러닝화" if course_type_label == "러닝" else "트레킹화"],
        "sort_order": index,
        "active": True,
    }

    # Validate otherwise-unused source fields as part of the fail-closed schema.
    for text_field in ("pet", "best", "night", "reason", "scene"):
        _expect_string(item[text_field], f"{label}.{text_field}")
    return defaults, restaurant_ids


def _validate_restaurant_source(item: dict[str, Any], index: int) -> tuple[dict[str, Any], list[str]]:
    label = f"restaurant #{index}"
    _expect_schema(item, RESTAURANT_FIELDS, label)
    restaurant_id = _expect_string(item["id"], f"{label}.id")
    name = _expect_string(item["name"], f"{label}.name")
    travel_mode = _expect_string(item["travelMode"], f"{label}.travelMode")
    travel_min = _expect_positive_integer(item["travelMin"], f"{label}.travelMin")
    course_ids = _expect_string_list(item["courses"], f"{label}.courses", allow_empty=False)
    for nullable_field in ("parking", "solo", "takeout"):
        _expect_bool_or_none(item[nullable_field], f"{label}.{nullable_field}")
    for text_field in ("region", "price", "breakTime", "closed", "verified", "osmUrl"):
        _expect_string(item[text_field], f"{label}.{text_field}")

    defaults = {
        "id": restaurant_id,
        "name": name,
        "category": _expect_string(item["category"], f"{label}.category"),
        "distance": f"{travel_mode} {travel_min}분",
        "hours": _expect_string(item["hours"], f"{label}.hours"),
        "description": _expect_string(item["reason"], f"{label}.reason"),
        "menu": _expect_string(item["menu"], f"{label}.menu"),
        "query": f"제주 {name}",
        "lat": _expect_number(item["lat"], f"{label}.lat"),
        "lng": _expect_number(item["lng"], f"{label}.lng"),
        "sort_order": index,
        "active": True,
    }
    return defaults, course_ids


def _ensure_unique_ids(records: list[dict[str, Any]], label: str) -> None:
    ids = [record["id"] for record in records]
    if len(ids) != len(set(ids)):
        raise CatalogFormatError(f"{label} ids must be unique")


class Command(BaseCommand):
    help = "정적 웹 카탈로그를 JavaScript 실행 없이 Django DB에 안전하게 동기화합니다."

    def add_arguments(self, parser):
        parser.add_argument(
            "--courses-file",
            type=Path,
            default=Path(settings.BASE_DIR) / "static" / "assets" / "js" / "data" / "courses.js",
        )
        parser.add_argument(
            "--restaurants-file",
            type=Path,
            default=Path(settings.BASE_DIR) / "static" / "assets" / "js" / "data" / "restaurants.js",
        )
        parser.add_argument(
            "--deactivate-missing",
            action="store_true",
            help="웹 원천에 없는 기존 레코드를 삭제하지 않고 비활성화합니다.",
        )

    def handle(self, *args, **options):
        try:
            raw_courses = load_js_object_array(options["courses_file"], "courses")
            raw_restaurants = load_js_object_array(options["restaurants_file"], "restaurants")
            courses_with_relations = [
                _validate_course_source(item, index)
                for index, item in enumerate(raw_courses, start=1)
            ]
            restaurants_with_relations = [
                _validate_restaurant_source(item, index)
                for index, item in enumerate(raw_restaurants, start=1)
            ]
            course_records = [record for record, _relations in courses_with_relations]
            restaurant_records = [record for record, _relations in restaurants_with_relations]
            _ensure_unique_ids(course_records, "course")
            _ensure_unique_ids(restaurant_records, "restaurant")

            course_ids = {record["id"] for record in course_records}
            restaurant_ids = {record["id"] for record in restaurant_records}
            expected_restaurants_by_course = {
                record["id"]: set(relations) for record, relations in courses_with_relations
            }
            for course_id, related_ids in expected_restaurants_by_course.items():
                unknown_ids = related_ids - restaurant_ids
                if unknown_ids:
                    raise CatalogFormatError(
                        f"course {course_id} refers to unknown restaurants: {', '.join(sorted(unknown_ids))}"
                    )

            restaurant_source_courses = {
                record["id"]: set(relations) for record, relations in restaurants_with_relations
            }
            for restaurant_id, related_course_ids in restaurant_source_courses.items():
                unknown_ids = related_course_ids - course_ids
                if unknown_ids:
                    raise CatalogFormatError(
                        f"restaurant {restaurant_id} refers to unknown courses: {', '.join(sorted(unknown_ids))}"
                    )
                unmirrored = {
                    course_id
                    for course_id in related_course_ids
                    if restaurant_id not in expected_restaurants_by_course[course_id]
                }
                if unmirrored:
                    raise CatalogFormatError(
                        f"restaurant {restaurant_id} has unmirrored course relations: "
                        f"{', '.join(sorted(unmirrored))}"
                    )

            expected_courses_by_restaurant = {restaurant_id: set() for restaurant_id in restaurant_ids}
            for course_id, related_restaurant_ids in expected_restaurants_by_course.items():
                for restaurant_id in related_restaurant_ids:
                    expected_courses_by_restaurant[restaurant_id].add(course_id)
            unreferenced = sorted(
                restaurant_id
                for restaurant_id, related_course_ids in expected_courses_by_restaurant.items()
                if not related_course_ids
            )
            if unreferenced:
                raise CatalogFormatError(
                    f"restaurants are not referenced by any course: {', '.join(unreferenced)}"
                )

            for record in course_records:
                Course(**record).full_clean(validate_unique=False, validate_constraints=False)
            for record in restaurant_records:
                Restaurant(**record).full_clean(validate_unique=False, validate_constraints=False)
        except (CatalogFormatError, ValidationError) as error:
            raise CommandError(f"웹 카탈로그 검증 실패: {error}") from error

        created_courses = updated_courses = 0
        created_restaurants = updated_restaurants = 0
        deactivated_courses = deactivated_restaurants = 0
        with transaction.atomic():
            course_objects: dict[str, Course] = {}
            for record in course_records:
                defaults = dict(record)
                course_id = defaults.pop("id")
                course, created = Course.objects.update_or_create(id=course_id, defaults=defaults)
                course_objects[course_id] = course
                created_courses += int(created)
                updated_courses += int(not created)

            for record in restaurant_records:
                defaults = dict(record)
                restaurant_id = defaults.pop("id")
                restaurant, created = Restaurant.objects.update_or_create(
                    id=restaurant_id,
                    defaults=defaults,
                )
                restaurant.courses.set(
                    course_objects[course_id]
                    for course_id in sorted(expected_courses_by_restaurant[restaurant_id])
                )
                created_restaurants += int(created)
                updated_restaurants += int(not created)

            if options["deactivate_missing"]:
                deactivated_courses = Course.objects.exclude(id__in=course_ids).filter(
                    active=True
                ).update(active=False)
                deactivated_restaurants = Restaurant.objects.exclude(
                    id__in=restaurant_ids
                ).filter(active=True).update(active=False)

        self.stdout.write(
            self.style.SUCCESS(
                "웹 카탈로그 동기화 완료: "
                f"코스 {created_courses}개 생성/{updated_courses}개 갱신, "
                f"맛집 {created_restaurants}개 생성/{updated_restaurants}개 갱신, "
                f"원천 외 코스 {deactivated_courses}개/맛집 {deactivated_restaurants}개 비활성화"
            )
        )
