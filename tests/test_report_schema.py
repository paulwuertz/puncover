import json
import unittest

from puncover import collector
from puncover.collector import Collector
from puncover.report_schema import (
    SCHEMA_PATH,
    Report,
    TagEntry,
    generate_schema,
)


class TestSchemaInSync(unittest.TestCase):
    """Verify the committed schema.json matches the current Pydantic models."""

    def test_committed_schema_matches_models(self):
        committed = json.loads(SCHEMA_PATH.read_text())
        generated = generate_schema()
        self.assertEqual(
            committed,
            generated,
            "report_schema.json is out of sync with the Pydantic models. "
            "Run `python -m puncover.report_schema` to regenerate it.",
        )


class TestSchemaValidatesOutput(unittest.TestCase):
    """Verify that report output actually conforms to the schema."""

    def _make_report(self, entries, report_type="json"):
        from puncover.backtrace_helper import BacktraceHelper

        cc = Collector(None)
        thread_fn = cc.add_symbol(
            "thread_fn", "0x0001", type=collector.TYPE_FUNCTION, stack_size=10
        )
        callee_fn = cc.add_symbol(
            "callee_fn", "0x0002", type=collector.TYPE_FUNCTION, stack_size=20
        )
        thread_fn[collector.DISPLAY_NAME] = "thread_fn"
        callee_fn[collector.DISPLAY_NAME] = "callee_fn"
        cc.enhance_call_tree()
        cc.add_function_call(thread_fn, callee_fn)

        h = BacktraceHelper(cc)
        for f in cc.all_functions():
            h.deepest_callee_tree(f)
            h.deepest_caller_tree(f)

        return cc.report_max_static_stack_usages_from_function_names(entries, report_type)

    def test_report_output_valid_against_schema(self):
        stack_report = self._make_report(["thread_fn:::64"])

        # Build a full tagged report dict as puncover.py would write it
        report_data = {
            "ci_build_42": TagEntry(
                timestamp="2024-01-01T00:00:00",
                stack_report=stack_report,  # type: ignore[arg-type]
            ).model_dump()
        }

        # model_validate parses and raises ValidationError if structure is wrong
        Report.model_validate(report_data)

    def test_report_output_without_stack_limit_is_valid(self):
        stack_report = self._make_report(["thread_fn"])

        report_data = {
            "no_tag": TagEntry(
                timestamp="2024-01-01T00:00:00",
                stack_report=stack_report,  # type: ignore[arg-type]
            ).model_dump(exclude_none=True)
        }

        Report.model_validate(report_data)

    def test_report_without_stack_report_is_valid(self):
        report_data = {
            "no_tag": {"timestamp": "2024-01-01T00:00:00"},
        }
        Report.model_validate(report_data)

    def test_report_with_ci_function_refs_without_address_or_size_is_valid(self):
        report_data = {
            "ci_run": {
                "timestamp": "2026-12-17T12:00:00+00:00",
                "functions": [
                    {
                        "name": "thread_main",
                        "file": "/app/main.c",
                        "line": 10,
                        "callers": [],
                        "callees": [
                            {
                                "from": {"name": "thread_main", "file": "/app/main.c"},
                                "to": {"name": "worker", "file": "/app/worker.c"},
                                "dynamic": False,
                            },
                            {
                                "from": {"name": "thread_main", "file": "/app/main.c"},
                                "to": {"name": "ext_lib"},
                                "dynamic": False,
                            },
                            {
                                "from": {"name": "thread_main", "file": "/app/main.c"},
                                "dynamic": True,
                            },
                        ],
                        "called_from_other_file": False,
                        "performs_indirect_call": True,
                        "stack_size": 32,
                        "stack_qualifiers": "static",
                    },
                    {
                        "name": "ext_lib",
                        "callers": [
                            {
                                "from": {"name": "thread_main", "file": "/app/main.c"},
                                "to": {"name": "ext_lib"},
                                "dynamic": False,
                            }
                        ],
                        "callees": [],
                        "performs_indirect_call": False,
                    },
                ],
            }
        }
        validated = Report.model_validate(report_data)
        self.assertEqual(len(validated.root["ci_run"].functions), 2)
        self.assertEqual(
            validated.root["ci_run"].functions[0].callees[0].from_fn.name, "thread_main"
        )
        self.assertEqual(validated.root["ci_run"].functions[0].callees[0].to.file, "/app/worker.c")

    def test_report_with_elf_integer_addresses_remains_valid(self):
        report_data = {
            "elf_run": {
                "timestamp": "2026-12-17T12:00:00+00:00",
                "functions": [
                    {
                        "name": "reset_handler",
                        "address": 0x08000000,
                        "size": 24,
                        "callees": [{"from": 0x08000000, "to": 0x08000020, "dynamic": False}],
                    }
                ],
            }
        }
        validated = Report.model_validate(report_data)
        self.assertEqual(validated.root["elf_run"].functions[0].address, 0x08000000)
        self.assertEqual(validated.root["elf_run"].functions[0].callees[0].from_fn, 0x08000000)
