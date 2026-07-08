from __future__ import annotations

import json
import os
import time
import urllib.parse
import urllib.request
from pathlib import Path


class ContextService:
    def __init__(self, context_path: str | Path = "memory/runtime_context.json") -> None:
        self.context_path = Path(context_path)
        self.context = self._load()

    def _load(self) -> dict:
        if not self.context_path.exists():
            return {}
        try:
            data = json.loads(self.context_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return {}
        return data if isinstance(data, dict) else {}

    def save(self) -> None:
        self.context_path.parent.mkdir(parents=True, exist_ok=True)
        self.context_path.write_text(
            json.dumps(self.context, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def _weather_description(self, code: int) -> str:
        if code == 0:
            return "晴"
        if code in {1, 2}:
            return "多云"
        if code == 3:
            return "阴"
        if code in {45, 48}:
            return "有雾"
        if 51 <= code <= 67 or 80 <= code <= 82:
            return "有雨"
        if 71 <= code <= 77 or 85 <= code <= 86:
            return "有雪"
        if 95 <= code <= 99:
            return "雷雨"
        return "多云"

    def _clean_weather_value(self, value: object) -> str:
        text = str(value or "").strip()
        if text in {"--", "-"}:
            return ""
        if text in {"--%", "-%", "--℃", "-℃"}:
            return ""
        return text

    def is_valid_weather_payload(self, payload: dict) -> bool:
        temperature = self._clean_weather_value(payload.get("temperature"))
        humidity = self._clean_weather_value(payload.get("humidity"))
        condition = self._clean_weather_value(payload.get("condition"))
        if condition in {"天气同步中", "天气同步失败", "天气未知"}:
            condition = ""
        if not temperature and not humidity and condition:
            return condition in {"晴", "多云", "阴", "有雾", "有雨", "有雪", "雷雨"}
        return bool(temperature or humidity or condition)

    def update_weather(self, payload: dict) -> dict:
        if not self.is_valid_weather_payload(payload):
            existing = self.context.get("weather")
            return existing if isinstance(existing, dict) else {}
        weather = {
            "location": str(payload.get("location") or "").strip(),
            "temperature": self._clean_weather_value(payload.get("temperature")),
            "condition": self._clean_weather_value(payload.get("condition")),
            "humidity": self._clean_weather_value(payload.get("humidity")),
            "icon": str(payload.get("icon") or "").strip(),
            "report_time": str(payload.get("report_time") or payload.get("reportTime") or "").strip(),
            "source": str(payload.get("source") or "").strip(),
            "updated_at": int(time.time()),
        }
        self.context["weather"] = weather
        self.save()
        return weather

    def update_vision(self, payload: dict) -> dict:
        vision = dict(payload)
        vision["updated_at"] = int(time.time())
        self.context["vision"] = vision
        self.save()
        return vision

    def get_weather(self, max_age_seconds: int = 1800) -> dict | None:
        weather = self.context.get("weather")
        if not isinstance(weather, dict):
            return None
        updated_at = int(weather.get("updated_at") or 0)
        if updated_at and time.time() - updated_at > max_age_seconds:
            return None
        if not any(str(weather.get(key) or "").strip() for key in ("temperature", "condition")):
            return None
        return weather

    def fetch_current_weather(self) -> dict | None:
        amap_weather = self.fetch_amap_weather()
        if amap_weather:
            return amap_weather

        latitude = os.getenv("SMART_HOME_LAT", "37.8706").strip()
        longitude = os.getenv("SMART_HOME_LON", "112.5489").strip()
        location = os.getenv("SMART_HOME_LOCATION", "山西 · 太原").strip() or "当前位置"
        timeout = float(os.getenv("WEATHER_FETCH_TIMEOUT_SECONDS", "4"))
        query = urllib.parse.urlencode(
            {
                "latitude": latitude,
                "longitude": longitude,
                "current": "temperature_2m,relative_humidity_2m,weather_code",
                "timezone": "auto",
                "forecast_days": "1",
            }
        )

    def fetch_amap_weather(self) -> dict | None:
        api_key = os.getenv("AMAP_WEATHER_KEY", "").strip()
        if not api_key:
            return None

        city = os.getenv("AMAP_WEATHER_CITY", "140100").strip() or "140100"
        extensions = os.getenv("AMAP_WEATHER_EXTENSIONS", "all").strip() or "all"
        timeout = float(os.getenv("WEATHER_FETCH_TIMEOUT_SECONDS", "4"))
        query = urllib.parse.urlencode(
            {
                "key": api_key,
                "city": city,
                "extensions": extensions,
                "output": "JSON",
            }
        )
        url = f"https://restapi.amap.com/v3/weather/weatherInfo?{query}"
        safe_url = url.replace(api_key, "***")
        try:
            with urllib.request.urlopen(url, timeout=timeout) as response:
                data = json.loads(response.read().decode("utf-8"))
        except Exception as exc:
            print(f"[context] amap weather fetch failed: {exc}; url={safe_url}")
            return None

        if not isinstance(data, dict) or data.get("status") != "1":
            print(
                "[context] amap weather api failed: "
                f"info={data.get('info') if isinstance(data, dict) else ''} "
                f"infocode={data.get('infocode') if isinstance(data, dict) else ''}"
            )
            return None

        location = ""
        temperature = ""
        condition = ""
        humidity = ""
        report_time = ""

        lives = data.get("lives")
        if isinstance(lives, list) and lives:
            live = lives[0] if isinstance(lives[0], dict) else {}
            province = str(live.get("province") or "").strip()
            city_name = str(live.get("city") or "").strip()
            location = f"{province} · {city_name}" if province and city_name and province != city_name else (city_name or province)
            temperature = str(live.get("temperature") or "").strip()
            condition = str(live.get("weather") or "").strip()
            humidity = str(live.get("humidity") or "").strip()
            report_time = str(live.get("reporttime") or "").strip()

        if not temperature:
            forecasts = data.get("forecasts")
            if isinstance(forecasts, list) and forecasts:
                forecast = forecasts[0] if isinstance(forecasts[0], dict) else {}
                province = str(forecast.get("province") or "").strip()
                city_name = str(forecast.get("city") or "").strip()
                location = f"{province} · {city_name}" if province and city_name and province != city_name else (city_name or province)
                report_time = str(forecast.get("reporttime") or "").strip()
                casts = forecast.get("casts")
                if isinstance(casts, list) and casts:
                    today = casts[0] if isinstance(casts[0], dict) else {}
                    temperature = str(today.get("daytemp") or today.get("daytemp_float") or "").strip()
                    condition = str(today.get("dayweather") or "").strip()

        if not temperature:
            return None

        return self.update_weather(
            {
                "location": location or os.getenv("SMART_HOME_LOCATION", "山西 · 太原"),
                "temperature": temperature,
                "condition": condition or "天气已更新",
                "humidity": f"{humidity}%" if humidity and not humidity.endswith("%") else humidity,
                "icon": "sun" if "晴" in condition else "cloudy",
                "report_time": report_time,
                "source": "python_amap",
            }
        )
        url = f"https://api.open-meteo.com/v1/forecast?{query}"
        try:
            with urllib.request.urlopen(url, timeout=timeout) as response:
                data = json.loads(response.read().decode("utf-8"))
        except Exception as exc:
            print(f"[context] weather fetch failed: {exc}")
            return None

        current = data.get("current") if isinstance(data, dict) else None
        if not isinstance(current, dict):
            return None
        temperature = current.get("temperature_2m")
        humidity = current.get("relative_humidity_2m")
        code = int(current.get("weather_code") or 0)
        return self.update_weather(
            {
                "location": location,
                "temperature": str(round(float(temperature))) if temperature is not None else "",
                "condition": self._weather_description(code),
                "humidity": f"{round(float(humidity))}%" if humidity is not None else "",
                "icon": "sun" if code == 0 else "cloudy",
                "source": "python_open_meteo",
            }
        )

    def get_weather_or_fetch(self, max_age_seconds: int = 1800) -> dict | None:
        return self.get_weather(max_age_seconds=max_age_seconds) or self.fetch_current_weather()

    def all_context(self) -> dict:
        return dict(self.context)
