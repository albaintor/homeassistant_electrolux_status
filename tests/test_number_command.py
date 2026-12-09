"""Isolate the number setter from Home Assistant and the appliance API."""
import ast
import json
import logging
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock

COMPONENT = Path(__file__).resolve().parents[1] / "custom_components" / "electrolux_status"


def load_setter():
    """Run the actual setter and time converter without starting Home Assistant."""
    number = ast.parse((COMPONENT / "number.py").read_text(encoding="utf-8"))
    platform = next(node for node in number.body if isinstance(node, ast.ClassDef)
                    and node.name == "ElectroluxNumber")
    setter = next(node for node in platform.body if isinstance(node, ast.AsyncFunctionDef)
                  and node.name == "async_set_native_value")
    funcs = ast.parse((COMPONENT / "util.py").read_text(encoding="utf-8"))
    minutes = next(node for node in funcs.body if isinstance(node, ast.FunctionDef)
                   and node.name == "time_minutes_to_seconds")
    namespace = {
        "UnitOfTime": SimpleNamespace(SECONDS="s"),
        "_LOGGER": logging.getLogger(__name__),
    }
    exec(compile(ast.Module(body=[minutes, setter], type_ignores=[]),
                 str(COMPONENT / "number.py"), "exec"), namespace)
    return namespace[setter.name]


class NumberCommandTests(unittest.IsolatedAsyncioTestCase):
    async def test_native_values_keep_expected_wire_types(self):
        for step, value, unit, source, attr, expected in (
            (5, 45.0, "%", "", "targetHumidity", 45),
            (0.5, 20.5, "°C", "userSelections", "targetTemperature", 20.5),
            (60, 2.0, "s", "", "duration", 120),
            (1, 21.0, "°C", "", "targetTemperature", 21),
        ):
            with self.subTest(step=step, value=value, attr=attr):
                execute = AsyncMock(return_value=None)
                entity = SimpleNamespace(
                    api=SimpleNamespace(execute_appliance_command=execute),
                    pnc_id="test-appliance",
                    capability={"step": step},
                    entity_source=source,
                    entity_attr=attr,
                    unit=unit,
                    appliance_status={"properties": {"reported": {
                        "userSelections": {"programUID": "test-program"}
                    }}},
                )
                await load_setter()(entity, value)
                execute.assert_awaited_once()
                appliance, command = execute.await_args.args
                self.assertEqual(appliance, entity.pnc_id)
                expected_command = {attr: expected}
                if source:
                    expected_command["programUID"] = "test-program"
                    expected_command = {source: expected_command}
                # Python compares 45 == 45.0, but JSON encodes them differently.
                self.assertEqual(json.dumps(command, sort_keys=True),
                                 json.dumps(expected_command, sort_keys=True))
