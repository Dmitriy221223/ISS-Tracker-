import numpy as np
import requests
from skyfield.api import EarthSatellite, load, wgs84
from datetime import timedelta, timezone

# Источник орбитальных данных МКС
URL = "https://celestrak.org/NORAD/elements/gp.php?CATNR=25544&FORMAT=TLE"

ts = load.timescale()

# Координаты Нальчика
city = wgs84.latlon(43.4853, 43.6071)

# Загрузка орбиты
def load_iss():
    response = requests.get(URL, timeout=20)
    response.raise_for_status()
    lines = response.text.strip().splitlines()

    return EarthSatellite(
        lines[1], lines[2], lines[0], ts
    )

# Текущие параметры МКС
def get_position(iss):
    position = iss.at(ts.now())
    point = wgs84.subpoint(position)

    return {
        "latitude": point.latitude.degrees,
        "longitude": point.longitude.degrees,
        "altitude": point.elevation.km,
        "speed": np.linalg.norm(position.velocity.km_per_s) * 3600
    }

# Прогноз ближайшего пролёта
def next_pass(iss, latitude=43.4853, longitude=43.6071):
    observer = wgs84.latlon(latitude, longitude)

    start = ts.now()
    end = ts.from_datetime(
        start.utc_datetime() + timedelta(days=7)
    )

    times, events = iss.find_events(
        observer, start, end,
        altitude_degrees=10
    )

    for time, event in zip(times, events):
        if event == 0:
            local = time.utc_datetime().astimezone(
                timezone(timedelta(hours=3))
            )
            return local.strftime("%d.%m.%Y %H:%M:%S")

    return "Пролёт не найден"

# Проверка работы
if __name__ == "__main__":
    iss = load_iss()
    data = get_position(iss)

    print("МКС — текущие параметры")
    print(f"Широта: {data['latitude']:.4f}")
    print(f"Долгота: {data['longitude']:.4f}")
    print(f"Высота: {data['altitude']:.2f} км")
    print(f"Скорость: {data['speed']:.2f} км/ч")
    print("Ближайший пролёт:", next_pass(iss))
