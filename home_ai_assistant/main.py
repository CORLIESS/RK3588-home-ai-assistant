from pathlib import Path
import os
import re
import time

from services.llm_service import LLMService
from services.command_service import CommandService
from services.memory_service import MemoryService
from services.mqtt_service import MQTTService
from services.safety_service import SafetyService
from services.context_service import ContextService
from services.todo_service import TodoService


PROMPT_PATH = Path("prompts/emotional_assistant_prompt.txt")

system_prompt = None
llm = None
mqtt = None
safety = None
memory = None
commands = None
context = None
todos = None


def _init_services():
    global system_prompt, llm, mqtt, safety, memory, commands, context, todos

    if system_prompt is None:
        system_prompt = PROMPT_PATH.read_text(encoding="utf-8")
    if llm is None:
        llm = LLMService()
    if mqtt is None:
        mqtt = MQTTService()
    if safety is None:
        safety = SafetyService()
    if memory is None:
        memory = MemoryService()
    if commands is None:
        commands = CommandService()
    if context is None:
        context = ContextService()
    if todos is None:
        todos = TodoService()

    return system_prompt, llm, mqtt, safety, memory, commands, context, todos


def _is_proactive_system_text(text: str) -> bool:
    stripped = str(text or "").strip()
    return stripped.startswith(("主动关怀：", "系统主动关怀：", "系统主动交互："))


def _clean_proactive_reply_prefix(reply: str) -> str:
    cleaned = str(reply or "").strip()
    return re.sub(r"^(好的|好)[，,。.\s]+", "", cleaned).strip() or cleaned


def _action_reply(actions: list[dict]) -> str:
    if not actions:
        return ""
    if len(actions) > 1:
        return "已" + "，并".join(_action_summary(action) for action in actions) + "。"
    return "已" + _action_summary(actions[0]) + "。"


def _action_summary(action: dict) -> str:
    device = action.get("device")
    op = action.get("action")
    value = action.get("value")
    if device == "livingroom_light":
        if op == "turn_on":
            return "打开客厅灯"
        if op == "turn_off":
            return "关闭客厅灯"
        if op == "set_brightness":
            return f"设置客厅灯亮度{value}"
        if op == "set_color_temp":
            names = {"warm": "暖光", "cool": "冷光", "neutral": "自然光"}
            return f"设置客厅灯{names.get(value, value)}"
    device_names = {
        "curtain": "窗帘",
        "fan": "风扇",
        "ambient_light": "氛围灯",
        "speaker": "音响",
    }
    if device in device_names:
        if op == "turn_on":
            return f"打开{device_names[device]}"
        if op == "turn_off":
            return f"关闭{device_names[device]}"
        if device == "ambient_light" and op == "set_mode":
            mode_names = {
                "quiet": "安静模式",
                "dynamic": "动感模式",
                "cool": "酷炫模式",
            }
            return f"设置氛围灯为{mode_names.get(value, value)}"
    return "执行"


def _is_pure_control_text(user_text: str) -> bool:
    text = re.sub(r"\s+", "", user_text)
    question_markers = (
        "多少",
        "什么",
        "为什么",
        "怎么",
        "怎样",
        "谁",
        "哪里",
        "天气",
        "介绍",
        "讲",
        "告诉",
        "问",
        "吗",
        "？",
        "?",
    )
    return not any(marker in text for marker in question_markers)


def _control_context(actions: list[dict]) -> str:
    if not actions:
        return ""
    return "我已执行设备控制：" + "、".join(_action_summary(action) for action in actions) + "。"


def _try_realtime_info_reply(
    user_text: str,
    prefix: str = "",
    current_context: ContextService | None = None,
) -> dict | None:
    text = re.sub(r"\s+", "", user_text)
    if "天气" in text:
        weather = current_context.get_weather_or_fetch() if current_context is not None else None
        if weather:
            location = weather.get("location") or "当前位置"
            temperature = weather.get("temperature") or "--"
            condition = weather.get("condition") or "天气未知"
            humidity = str(weather.get("humidity") or "").strip()
            report_time = str(weather.get("report_time") or "").strip()
            advice = ""
            try:
                temperature_value = float(str(temperature).replace("℃", ""))
            except ValueError:
                temperature_value = None
            humidity_value = None
            if humidity and humidity not in {"--", "--%"}:
                try:
                    humidity_value = float(humidity.replace("%", ""))
                except ValueError:
                    humidity_value = None

            if temperature_value is not None and temperature_value >= 32:
                advice = "外面会比较热，出门记得少晒太阳、带点水。"
            elif "雨" in condition:
                advice = "出门最好带伞，路上也注意防滑。"
            elif "雪" in condition:
                advice = "外面可能比较冷，出门注意保暖。"
            elif humidity_value is not None and humidity_value <= 35:
                advice = "空气有点干，屋里可以适当补水或开一会儿加湿。"
            elif "晴" in condition:
                advice = "天气还不错，适合开窗通风一会儿。"

            details = f"{location}现在{condition}，气温{temperature}℃"
            if humidity and humidity not in {"--", "--%"}:
                details += f"，湿度{humidity}"
            if report_time:
                details += f"。更新时间：{report_time}"
            if advice:
                details += f"。{advice}"
            return {
                "reply": f"{prefix}{details}。",
                "emotion": "calm",
                "confidence": 1.0,
                "need_confirm": False,
                "actions": [],
            }
        return {
            "reply": prefix + "我现在还没有接入实时天气接口，暂时不能准确查询今天的天气。",
            "emotion": "calm",
            "confidence": 1.0,
            "need_confirm": False,
            "actions": [],
        }
    return None


def _try_simple_math(user_text: str) -> dict | None:
    text = re.sub(r"\s+", "", user_text)
    text = (
        text.replace("乘以", "×")
        .replace("乘", "×")
        .replace("x", "×")
        .replace("X", "×")
        .replace("*", "×")
        .replace("加", "+")
        .replace("减", "-")
        .replace("除以", "÷")
        .replace("除", "÷")
        .replace("/", "÷")
    )
    match = re.search(r"(-?\d+(?:\.\d+)?)([+\-×÷])(-?\d+(?:\.\d+)?)", text)
    if not match:
        return None

    left = float(match.group(1))
    op = match.group(2)
    right = float(match.group(3))
    if op == "+":
        value = left + right
        op_text = "加"
    elif op == "-":
        value = left - right
        op_text = "减"
    elif op == "×":
        value = left * right
        op_text = "乘以"
    else:
        if right == 0:
            return {
                "reply": "除数不能为0。",
                "emotion": "calm",
                "confidence": 1.0,
                "need_confirm": False,
                "actions": [],
            }
        value = left / right
        op_text = "除以"

    def fmt(number: float) -> str:
        return str(int(number)) if number.is_integer() else f"{number:.6g}"

    return {
        "reply": f"{fmt(left)}{op_text}{fmt(right)}等于{fmt(value)}。",
        "emotion": "calm",
        "confidence": 1.0,
        "need_confirm": False,
        "actions": [],
    }


def handle_user_text(user_text: str) -> dict:
    start = time.perf_counter()
    (
        current_prompt,
        current_llm,
        current_mqtt,
        current_safety,
        current_memory,
        current_commands,
        current_context,
    ) = _init_services()

    setting_reply = current_memory.apply_user_settings(user_text)
    if setting_reply is not None:
        result = {
            "reply": setting_reply,
            "emotion": "calm",
            "confidence": 1.0,
            "need_confirm": False,
            "actions": [],
        }
    else:
        fast_actions = current_commands.infer_actions(user_text, [])
        if (
            fast_actions
            and os.getenv("COMMAND_FAST_PATH", "1") != "0"
            and _is_pure_control_text(user_text)
        ):
            result = {
                "reply": _action_reply(fast_actions),
                "emotion": "calm",
                "confidence": 1.0,
                "need_confirm": False,
                "actions": fast_actions,
            }
            print("[TIMING] llm_skipped_by_command_fast_path=1")
        elif os.getenv("MATH_FAST_PATH", "1") != "0" and (
            math_result := _try_simple_math(user_text)
        ) is not None:
            result = math_result
            print("[TIMING] llm_skipped_by_math_fast_path=1")
        else:
            non_control_text = (
                current_commands.extract_non_control_text(user_text) if fast_actions else user_text
            )
            control_prefix = _control_context(fast_actions) if fast_actions else ""
            if (
                realtime_result := _try_realtime_info_reply(
                    non_control_text,
                    prefix=control_prefix,
                    current_context=current_context,
                )
            ) is not None:
                result = realtime_result
                result["actions"] = fast_actions
                print("[TIMING] llm_skipped_by_realtime_guard=1")
            else:
                llm_start = time.perf_counter()
                personalized_prompt = current_memory.build_context_prompt(current_prompt)
                llm_text = non_control_text or user_text
                if fast_actions:
                    llm_text = (
                        f"{llm_text}\n\n"
                        f"系统提示：{control_prefix}"
                        "请只回答用户剩余的非设备控制问题；不要反问用户是否想了解。"
                    )
                result = current_llm.chat(llm_text, system_prompt=personalized_prompt)
                if fast_actions:
                    result["actions"] = fast_actions
                    reply = str(result.get("reply", "")).strip()
                    if not reply:
                        result["reply"] = control_prefix
                    elif not any(summary in reply for summary in (_action_summary(a) for a in fast_actions)):
                        result["reply"] = control_prefix + reply
                print(f"[TIMING] llm_ms={(time.perf_counter() - llm_start) * 1000:.0f}")

    result["reply"] = current_memory.clean_assistant_reply(str(result.get("reply", "")))
    if _is_proactive_system_text(user_text):
        result["reply"] = _clean_proactive_reply_prefix(result["reply"])
    result["actions"] = current_commands.infer_actions(user_text, result["actions"])
    valid_actions = current_safety.validate_actions(result["actions"])
    result["actions"] = valid_actions
    current_memory.append_turn(user_text, result)

    print(f"助手：{result['reply']}")
    print(f"情绪：{result['emotion']}  置信度：{result['confidence']}")
    print(f"动作：{result['actions']}")

    current_mqtt.publish_dialog_state(user_text, result)
    current_mqtt.publish_emotion_state(result)

    for action in valid_actions:
        current_mqtt.publish_device_action(action)
        print(f"MQTT：已发布设备控制 {action['topic']}")

    print(f"[TIMING] handle_user_text_total_ms={(time.perf_counter() - start) * 1000:.0f}")
    return result


def handle_user_text(user_text: str) -> dict:
    start = time.perf_counter()
    (
        current_prompt,
        current_llm,
        current_mqtt,
        current_safety,
        current_memory,
        current_commands,
        current_context,
        current_todos,
    ) = _init_services()

    skip_device_infer = False
    setting_reply = current_memory.apply_user_settings(user_text)
    if setting_reply is not None:
        result = {
            "reply": setting_reply,
            "emotion": "calm",
            "confidence": 1.0,
            "need_confirm": False,
            "actions": [],
        }
    else:
        todo_result = current_todos.try_handle(user_text)
        if todo_result is not None:
            result = todo_result
            skip_device_infer = True
            print("[TIMING] llm_skipped_by_todo_fast_path=1")
        else:
            fast_actions = current_commands.infer_actions(user_text, [])
            if (
                fast_actions
                and os.getenv("COMMAND_FAST_PATH", "1") != "0"
                and _is_pure_control_text(user_text)
            ):
                result = {
                    "reply": _action_reply(fast_actions),
                    "emotion": "calm",
                    "confidence": 1.0,
                    "need_confirm": False,
                    "actions": fast_actions,
                }
                print("[TIMING] llm_skipped_by_command_fast_path=1")
            elif os.getenv("MATH_FAST_PATH", "1") != "0" and (
                math_result := _try_simple_math(user_text)
            ) is not None:
                result = math_result
                print("[TIMING] llm_skipped_by_math_fast_path=1")
            else:
                non_control_text = (
                    current_commands.extract_non_control_text(user_text) if fast_actions else user_text
                )
                control_prefix = _control_context(fast_actions) if fast_actions else ""
                if (
                    realtime_result := _try_realtime_info_reply(
                        non_control_text,
                        prefix=control_prefix,
                        current_context=current_context,
                    )
                ) is not None:
                    result = realtime_result
                    result["actions"] = fast_actions
                    print("[TIMING] llm_skipped_by_realtime_guard=1")
                else:
                    llm_start = time.perf_counter()
                    personalized_prompt = current_memory.build_context_prompt(current_prompt)
                    llm_text = non_control_text or user_text
                    if fast_actions:
                        llm_text = (
                            f"{llm_text}\n\n"
                            f"系统提示：{control_prefix}"
                            "请只回答用户剩余的非设备控制问题；不要反问用户是否想了解。"
                        )
                    result = current_llm.chat(llm_text, system_prompt=personalized_prompt)
                    if fast_actions:
                        result["actions"] = fast_actions
                        reply = str(result.get("reply", "")).strip()
                        if not reply:
                            result["reply"] = control_prefix
                        elif not any(summary in reply for summary in (_action_summary(a) for a in fast_actions)):
                            result["reply"] = control_prefix + reply
                    print(f"[TIMING] llm_ms={(time.perf_counter() - llm_start) * 1000:.0f}")

    result["reply"] = current_memory.clean_assistant_reply(str(result.get("reply", "")))
    if _is_proactive_system_text(user_text):
        result["reply"] = _clean_proactive_reply_prefix(result["reply"])
    if skip_device_infer:
        result["actions"] = []
    else:
        result["actions"] = current_commands.infer_actions(user_text, result.get("actions", []))
    valid_actions = current_safety.validate_actions(result["actions"])
    result["actions"] = valid_actions
    current_memory.append_turn(user_text, result)

    print(f"助手：{result['reply']}")
    print(f"情绪：{result['emotion']}  置信度：{result['confidence']}")
    print(f"动作：{result['actions']}")
    if result.get("todo_actions"):
        print(f"待办动作：{result['todo_actions']}")

    current_mqtt.publish_dialog_state(user_text, result)
    current_mqtt.publish_emotion_state(result)

    for action in valid_actions:
        current_mqtt.publish_device_action(action)
        print(f"MQTT：已发布设备控制 {action['topic']}")

    print(f"[TIMING] handle_user_text_total_ms={(time.perf_counter() - start) * 1000:.0f}")
    return result


def main():
    print("RK3588 情感对话助手 - MQTT 设备控制测试")
    print("输入 exit 退出")

    while True:
        user_text = input("\n你：").strip()
        if user_text.lower() in {"exit", "quit", "q"}:
            break
        if not user_text:
            continue

        try:
            handle_user_text(user_text)
        except Exception as e:
            print(f"调用失败：{e}")


if __name__ == "__main__":
    main()
