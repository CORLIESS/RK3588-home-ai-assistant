import json
from pathlib import Path


class SafetyService:
    def __init__(self, schema_path="devices/device_schema.json"):
        self.schema = json.loads(Path(schema_path).read_text(encoding="utf-8"))

    def validate_actions(self, actions):
        valid_actions = []

        if not isinstance(actions, list):
            return valid_actions

        for item in actions:
            if not isinstance(item, dict):
                continue

            device = item.get("device")
            action = item.get("action")
            value = item.get("value")

            if device not in self.schema:
                continue

            device_info = self.schema[device]
            action_info = device_info["actions"].get(action)
            if not action_info:
                continue

            if not self._validate_value(value, action_info):
                continue

            valid_actions.append({
                "device": device,
                "action": action,
                "value": value,
                "topic": device_info["topic"],
            })

        return valid_actions

    def _validate_value(self, value, rule):
        rule_type = rule.get("type")

        if rule_type == "boolean":
            return isinstance(value, bool)

        if rule_type == "integer":
            if not isinstance(value, int):
                return False
            return rule["min"] <= value <= rule["max"]

        if rule_type == "enum":
            return value in rule["values"]

        return False
