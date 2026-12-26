
import sys
import json
import requests
import folium

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from timezonefinder import TimezoneFinder
from skyfield.api import load, wgs84

from PySide6.QtWidgets import (
    QApplication, QWidget, QLabel, QVBoxLayout,
    QLineEdit, QPushButton, QHBoxLayout
)
from PySide6.QtCore import Qt, QTimer, QSettings
from PySide6.QtWebEngineWidgets import QWebEngineView

from tracker import load_iss, get_position, next_pass


class ISSTracker(QWidget):
    def __init__(self):
        super().__init__()

        self.resize(1200, 1000)
        self.iss = None
        self.pass_time = None
        self.map_ready = False
        self.ts = load.timescale()

        self.settings = QSettings("ISS Tracker", "Settings")
        self.timezone_finder = TimezoneFinder()

        self.city_name = self.settings.value("city", "Нальчик")
        self.city_lat = float(
            self.settings.value("latitude", 43.4853)
        )
        self.city_lon = float(
            self.settings.value("longitude", 43.6071)
        )

        self.city_timezone = self.get_timezone()

        self.setWindowTitle(
            f"ISS Tracker — {self.city_name}"
        )

        self.setStyleSheet("""
            QWidget {
                background-color: #0B1120;
                color: #38BDF8;
                font-family: Segoe UI;
            }
            QLabel {
                font-size: 20px;
                padding: 5px;
            }
        """)

        layout = QVBoxLayout(self)

        title = QLabel("ISS TRACKER")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title.setStyleSheet("""
            font-size: 36px;
            font-weight: bold;
            color: #FFFFFF;
        """)
        layout.addWidget(title)

        self.city_input = QLineEdit()
        self.city_input.setPlaceholderText("Введите город")
        self.city_input.setText(self.city_name)
        self.city_input.setStyleSheet("""
            background-color: #1E293B;
            color: white;
            font-size: 18px;
            padding: 10px;
            border-radius: 6px;
        """)

        self.search_button = QPushButton("Найти")
        self.search_button.setStyleSheet("""
            background-color: #2563EB;
            color: white;
            font-size: 18px;
            padding: 10px;
            border-radius: 6px;
        """)

        self.search_button.clicked.connect(self.search_city)
        self.city_input.returnPressed.connect(self.search_city)

        search_layout = QHBoxLayout()
        search_layout.addWidget(self.city_input)
        search_layout.addWidget(self.search_button)
        layout.addLayout(search_layout)

        self.search_status = QLabel("")
        layout.addWidget(self.search_status)

        self.status = QLabel("Подключение к CelesTrak...")
        self.city = QLabel(f"Город: {self.city_name}")
        self.local_time = QLabel("Местное время: —")
        self.latitude = QLabel("Широта: —")
        self.longitude = QLabel("Долгота: —")
        self.altitude = QLabel("Высота: —")
        self.speed = QLabel("Скорость: —")
        self.next_pass_label = QLabel("Ближайший пролёт: —")
        self.countdown = QLabel("До пролёта: —")

        self.countdown.setStyleSheet("""
            color: #22D3EE;
            font-size: 28px;
            font-weight: bold;
        """)

        for label in [
            self.status,
            self.city,
            self.local_time,
            self.latitude,
            self.longitude,
            self.altitude,
            self.speed,
            self.next_pass_label,
            self.countdown
        ]:
            layout.addWidget(label)

        self.map_view = QWebEngineView()
        self.map_view.setMinimumHeight(350)

        self.world_map = folium.Map(
            location=[self.city_lat, self.city_lon],
            zoom_start=2,
            tiles="OpenStreetMap"
        )

        self.city_marker = folium.Marker(
            [self.city_lat, self.city_lon],
            tooltip=self.city_name,
            icon=folium.Icon(
                color="green",
                icon="home"
            )
        ).add_to(self.world_map)

        self.iss_marker = folium.Marker(
            [0, 0],
            tooltip="Международная космическая станция",
            opacity=0,
            icon=folium.Icon(
                color="blue",
                icon="satellite",
                prefix="fa"
            )
        ).add_to(self.world_map)

        self.past_track = folium.PolyLine(
            [[0, 0], [0, 0]],
            color="#2563EB",
            weight=3,
            opacity=0.9
        ).add_to(self.world_map)

        self.future_track = folium.PolyLine(
            [[0, 0], [0, 0]],
            color="#F97316",
            weight=3,
            opacity=0.9,
            dash_array="8, 8"
        ).add_to(self.world_map)

        self.map_view.loadFinished.connect(
            self.on_map_loaded
        )

        self.map_view.setHtml(
            self.world_map.get_root().render()
        )

        layout.addWidget(self.map_view, 1)

        self.position_timer = QTimer(self)
        self.position_timer.timeout.connect(
            self.update_position
        )
        self.position_timer.start(10000)

        self.countdown_timer = QTimer(self)
        self.countdown_timer.timeout.connect(
            self.update_countdown
        )
        self.countdown_timer.start(1000)

        self.orbit_timer = QTimer(self)
        self.orbit_timer.timeout.connect(
            self.refresh_orbit
        )
        self.orbit_timer.start(3600000)

        QTimer.singleShot(100, self.refresh_orbit)

    def get_timezone(self):
        try:
            name = self.timezone_finder.timezone_at(
                lat=self.city_lat,
                lng=self.city_lon
            )
            return ZoneInfo(name or "UTC")
        except Exception:
            return timezone.utc

    def search_city(self):
        query = self.city_input.text().strip()

        if not query:
            self.search_status.setText("Введите название города")
            return

        self.search_button.setEnabled(False)
        self.search_status.setText("Поиск города...")
        QApplication.processEvents()

        try:
            response = requests.get(
                "https://geocoding-api.open-meteo.com/v1/search",
                params={
                    "name": query,
                    "count": 1,
                    "language": "ru",
                    "format": "json"
                },
                timeout=10
            )

            response.raise_for_status()
            results = response.json().get("results", [])

            if not results:
                self.search_status.setText("Город не найден")
                return

            result = results[0]

            self.city_name = result["name"]
            self.city_lat = float(result["latitude"])
            self.city_lon = float(result["longitude"])

            self.city_timezone = self.get_timezone()

            self.settings.setValue("city", self.city_name)
            self.settings.setValue("latitude", self.city_lat)
            self.settings.setValue("longitude", self.city_lon)
            self.settings.sync()

            self.city_input.setText(self.city_name)
            self.city.setText(f"Город: {self.city_name}")

            self.setWindowTitle(
                f"ISS Tracker — {self.city_name}"
            )

            country = result.get("country", "")

            self.search_status.setText(
                f"Найдено: {self.city_name}, {country}"
            )

            self.search_status.setStyleSheet(
                "color: #4ADE80;"
            )

            self.pass_time = None
            self.update_city_marker()
            self.update_pass()
            self.update_countdown()

        except Exception as error:
            self.search_status.setText("Ошибка поиска города")
            self.search_status.setStyleSheet(
                "color: #F87171;"
            )
            print(error)

        finally:
            self.search_button.setEnabled(True)

    def update_city_marker(self):
        if not self.map_ready:
            return

        marker = self.city_marker.get_name()
        map_name = self.world_map.get_name()
        city_text = json.dumps(self.city_name)

        self.map_view.page().runJavaScript(
            f"{marker}.setLatLng("
            f"[{self.city_lat}, {self.city_lon}]);"
            f"{marker}.unbindTooltip();"
            f"{marker}.bindTooltip({city_text});"
            f"{map_name}.panTo("
            f"[{self.city_lat}, {self.city_lon}]);"
        )

    def on_map_loaded(self, success):
        self.map_ready = success

        if success:
            self.update_city_marker()
            self.update_position()
        else:
            print("Ошибка загрузки карты")

    def refresh_orbit(self):
        try:
            self.iss = load_iss()

            self.status.setText(
                "● Орбитальные данные загружены"
            )

            self.status.setStyleSheet(
                "color: #4ADE80;"
            )

            self.update_position()
            self.update_pass()

        except Exception as error:
            self.status.setText(
                "● Ошибка обновления орбиты"
            )

            self.status.setStyleSheet(
                "color: #F87171;"
            )

            print(error)

    def update_position(self):
        if self.iss is None:
            return

        try:
            data = get_position(self.iss)

            lat = float(data["latitude"])
            lon = float(data["longitude"])

            self.latitude.setText(
                f"Широта: {lat:.4f}°"
            )

            self.longitude.setText(
                f"Долгота: {lon:.4f}°"
            )

            self.altitude.setText(
                f"Высота: {data['altitude']:.2f} км"
            )

            self.speed.setText(
                f"Скорость: {data['speed']:.2f} км/ч"
            )

            if self.map_ready:
                self.update_trajectory()

                marker = self.iss_marker.get_name()

                self.map_view.page().runJavaScript(
                    f"if (typeof {marker} !== 'undefined') {{"
                    f"{marker}.setLatLng([{lat}, {lon}]);"
                    f"{marker}.setOpacity(1);"
                    f"}}"
                )

        except Exception as error:
            print(error)

    def update_trajectory(self):
        if self.iss is None or not self.map_ready:
            return

        now = datetime.now(timezone.utc)

        def calculate(start, end):
            segments = [[]]
            previous_lon = None

            for minute in range(start, end + 1):
                moment = now + timedelta(minutes=minute)
                t = self.ts.from_datetime(moment)

                position = self.iss.at(t)
                point = wgs84.subpoint(position)

                lat = float(point.latitude.degrees)
                lon = float(point.longitude.degrees)

                if previous_lon is not None:
                    if abs(lon - previous_lon) > 180:
                        segments.append([])

                segments[-1].append([lat, lon])
                previous_lon = lon

            return segments

        past = json.dumps(calculate(-90, 0))
        future = json.dumps(calculate(0, 90))

        past_name = self.past_track.get_name()
        future_name = self.future_track.get_name()

        self.map_view.page().runJavaScript(
            f"{past_name}.setLatLngs({past});"
            f"{future_name}.setLatLngs({future});"
        )

    def update_pass(self):
        if self.iss is None:
            return

        try:
            result = next_pass(
                self.iss,
                self.city_lat,
                self.city_lon
            )

            if result == "Пролёт не найден":
                self.pass_time = None
                self.next_pass_label.setText(
                    "Ближайший пролёт: не найден"
                )
                return

            moscow_time = datetime.strptime(
                result, "%d.%m.%Y %H:%M:%S"
            ).replace(
                tzinfo=timezone(timedelta(hours=3))
            )

            self.pass_time = moscow_time.astimezone(
                timezone.utc
            )

            local = self.pass_time.astimezone(
                self.city_timezone
            )

            formatted = local.strftime(
                "%d.%m.%Y %H:%M:%S"
            )

            self.next_pass_label.setText(
                f"Ближайший пролёт: {formatted}"
            )

        except Exception as error:
            self.pass_time = None
            self.next_pass_label.setText(
                "Ближайший пролёт: ошибка расчёта"
            )
            print(error)

    def update_countdown(self):
        local_now = datetime.now(self.city_timezone)

        self.local_time.setText(
            "Местное время: "
            + local_now.strftime("%H:%M:%S %Z")
        )

        if self.pass_time is None:
            self.countdown.setText("До пролёта: —")
            return

        now = datetime.now(timezone.utc)

        remaining = (
            self.pass_time - now
        ).total_seconds()

        if remaining <= 0:
            self.countdown.setText(
                "Время пролёта наступило!"
            )

            self.pass_time = None

            QTimer.singleShot(
                60000, self.update_pass
            )

            return

        hours, remainder = divmod(
            int(remaining), 3600
        )

        minutes, seconds = divmod(
            remainder, 60
        )

        self.countdown.setText(
            f"До пролёта: "
            f"{hours:02d}:{minutes:02d}:{seconds:02d}"
        )


if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = ISSTracker()
    window.show()
    sys.exit(app.exec())
