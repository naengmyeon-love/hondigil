from __future__ import annotations

from collections import defaultdict
from io import StringIO
from pathlib import Path
from tempfile import NamedTemporaryFile

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from api.management.commands.seed_web_catalog import load_js_object_array
from api.models import Course, Restaurant


DATA_DIR = Path(settings.BASE_DIR) / "static" / "assets" / "js" / "data"
COURSES_FILE = DATA_DIR / "courses.js"
RESTAURANTS_FILE = DATA_DIR / "restaurants.js"


class WebCatalogCommandTests(TestCase):
    def run_seed(self, **options) -> None:
        call_command("seed_web_catalog", stdout=StringIO(), **options)

    def temporary_source(self, contents: str) -> Path:
        source = NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            suffix=".js",
            delete=False,
        )
        with source:
            source.write(contents)
        path = Path(source.name)
        self.addCleanup(path.unlink, missing_ok=True)
        return path

    def test_current_web_catalog_ids_and_exact_relations_are_created(self):
        source_courses = load_js_object_array(COURSES_FILE, "courses")
        source_restaurants = load_js_object_array(RESTAURANTS_FILE, "restaurants")
        expected_course_ids = {item["id"] for item in source_courses}
        expected_restaurant_ids = {item["id"] for item in source_restaurants}
        expected_courses_by_restaurant: dict[str, set[str]] = defaultdict(set)
        for course in source_courses:
            for restaurant_id in course["restaurants"]:
                expected_courses_by_restaurant[restaurant_id].add(course["id"])
        self.assertEqual(
            sum(len(course_ids) for course_ids in expected_courses_by_restaurant.values()),
            72,
        )

        self.run_seed()

        self.assertSetEqual(set(Course.objects.values_list("id", flat=True)), expected_course_ids)
        self.assertSetEqual(
            set(Restaurant.objects.values_list("id", flat=True)),
            expected_restaurant_ids,
        )
        for restaurant_id in expected_restaurant_ids:
            self.assertSetEqual(
                set(
                    Restaurant.objects.get(pk=restaurant_id).courses.values_list(
                        "id", flat=True
                    )
                ),
                expected_courses_by_restaurant[restaurant_id],
            )
        for course in Course.objects.all():
            course.full_clean()
        for restaurant in Restaurant.objects.all():
            restaurant.full_clean()

    def test_seed_is_idempotent_and_repairs_values_and_relations(self):
        source_courses = load_js_object_array(COURSES_FILE, "courses")
        expected_names = {item["id"]: item["name"] for item in source_courses}
        expected_r1_courses = {
            item["id"] for item in source_courses if "r1" in item["restaurants"]
        }
        unrelated_course_id = next(
            item["id"] for item in source_courses if item["id"] not in expected_r1_courses
        )

        self.run_seed()
        course_count = Course.objects.count()
        restaurant_count = Restaurant.objects.count()
        Course.objects.filter(pk="aewol-run").update(name="변조된 이름")
        Restaurant.objects.get(pk="r1").courses.add(
            Course.objects.get(pk=unrelated_course_id)
        )

        self.run_seed()

        self.assertEqual(Course.objects.count(), course_count)
        self.assertEqual(Restaurant.objects.count(), restaurant_count)
        self.assertEqual(Course.objects.get(pk="aewol-run").name, expected_names["aewol-run"])
        self.assertSetEqual(
            set(Restaurant.objects.get(pk="r1").courses.values_list("id", flat=True)),
            expected_r1_courses,
        )

    def test_default_mode_preserves_records_outside_the_web_catalog(self):
        call_command("seed_demo", stdout=StringIO())
        demo_course_ids = set(Course.objects.values_list("id", flat=True))
        demo_restaurant_ids = set(Restaurant.objects.values_list("id", flat=True))

        self.run_seed()

        self.assertFalse(
            Course.objects.filter(id__in=demo_course_ids, active=False).exists()
        )
        self.assertFalse(
            Restaurant.objects.filter(id__in=demo_restaurant_ids, active=False).exists()
        )

    def test_deactivate_missing_is_non_destructive_and_idempotent(self):
        call_command("seed_demo", stdout=StringIO())
        demo_course_ids = set(Course.objects.values_list("id", flat=True))
        demo_restaurant_ids = set(Restaurant.objects.values_list("id", flat=True))
        source_course_ids = {
            item["id"] for item in load_js_object_array(COURSES_FILE, "courses")
        }
        source_restaurant_ids = {
            item["id"]
            for item in load_js_object_array(RESTAURANTS_FILE, "restaurants")
        }

        self.run_seed(deactivate_missing=True)
        counts_after_first_run = (Course.objects.count(), Restaurant.objects.count())
        self.run_seed(deactivate_missing=True)

        self.assertEqual(
            (Course.objects.count(), Restaurant.objects.count()),
            counts_after_first_run,
        )
        self.assertSetEqual(
            set(Course.objects.filter(id__in=demo_course_ids, active=False).values_list("id", flat=True)),
            demo_course_ids,
        )
        self.assertSetEqual(
            set(
                Restaurant.objects.filter(
                    id__in=demo_restaurant_ids, active=False
                ).values_list("id", flat=True)
            ),
            demo_restaurant_ids,
        )
        self.assertSetEqual(
            set(Course.objects.filter(active=True).values_list("id", flat=True)),
            source_course_ids,
        )
        self.assertSetEqual(
            set(Restaurant.objects.filter(active=True).values_list("id", flat=True)),
            source_restaurant_ids,
        )

    def test_malicious_expression_is_never_executed_and_fails_closed(self):
        marker = Path(settings.BASE_DIR) / "catalog-parser-must-not-create-this-file"
        marker.unlink(missing_ok=True)
        self.addCleanup(marker.unlink, missing_ok=True)
        malicious = (
            "export const courses = [\n"
            "    {id:__import__('pathlib').Path('"
            + marker.as_posix()
            + "').write_text('owned')}\n"
            "];\n"
        )
        courses_file = self.temporary_source(malicious)

        with self.assertRaises(CommandError):
            self.run_seed(
                courses_file=courses_file,
                restaurants_file=RESTAURANTS_FILE,
            )

        self.assertFalse(marker.exists())
        self.assertEqual(Course.objects.count(), 0)
        self.assertEqual(Restaurant.objects.count(), 0)

    def test_unknown_relation_rejects_the_whole_catalog(self):
        contents = COURSES_FILE.read_text(encoding="utf-8")
        invalid_contents = contents.replace(
            "restaurants:['r1','r2','r3']",
            "restaurants:['missing-restaurant']",
            1,
        )
        self.assertNotEqual(invalid_contents, contents)
        courses_file = self.temporary_source(invalid_contents)

        with self.assertRaises(CommandError):
            self.run_seed(
                courses_file=courses_file,
                restaurants_file=RESTAURANTS_FILE,
            )

        self.assertEqual(Course.objects.count(), 0)
        self.assertEqual(Restaurant.objects.count(), 0)
