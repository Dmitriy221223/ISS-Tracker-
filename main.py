import json
from skyfield.api import load, wgs84
import sys
import folium
from datetime import datetime, timedelta, timezone

from PySide6.QtWidgets import (
    QApplication, QWidget, QLabel, QVBoxLayout
)
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWebEngineWidgets import QWebEngineView

from tracker import load_iss, get_position, next_pass


class ISSTracker(QWidget):
    def __init__(self):
        super().__init__()

        self.setWindowTitle("ISS Tracker — Нальчик")
        self.resize(1200, 1000)

        self.iss = None
        self.pass_time = None
        self.map_ready = False
        self.ts = load.timescale()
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

        self.status = QLabel("Подключение к CelesTrak...")
        self.city = QLabel("Город: Нальчик")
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
            self.latitude,
            self.longitude,
            self.altitude,
            self.speed,
            self.next_pass_label,
            self.countdown
        ]:
            layout.addWidget(label)

        # Интерактивная карта Земли

        self.map_view = QWebEngineView()
        self.map_view.setMinimumHeight(350)

        self.world_map = folium.Map(
            location=[30, 40],
            zoom_start=2,
            tiles="OpenStreetMap"
        )

        # Маркер Нальчика

        folium.Marker(
            [43.4853, 43.6071],
            tooltip="Нальчик",
            icon=folium.Icon(
                color="green",
                icon="home"
            )
        ).add_to(self.world_map)

        # Маркер МКС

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

        # Обновление координат каждые 10 секунд

        self.position_timer = QTimer(self)
        self.position_timer.timeout.connect(
            self.update_position
        )
        self.position_timer.start(10000)

        # Обратный отсчёт каждую секунду

        self.countdown_timer = QTimer(self)
        self.countdown_timer.timeout.connect(
            self.update_countdown
        )
        self.countdown_timer.start(1000)

        # Обновление орбиты каждый час

        self.orbit_timer = QTimer(self)
        self.orbit_timer.timeout.connect(
            self.refresh_orbit
        )
        self.orbit_timer.start(3600000)

        QTimer.singleShot(100, self.refresh_orbit)

    def on_map_loaded(self, success):
        self.map_ready = success

        if success:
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

            # Перемещение МКС на карте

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
            result = next_pass(self.iss)

            self.next_pass_label.setText(
                f"Ближайший пролёт: {result} (МСК)"
            )

            self.pass_time = datetime.strptime(
                result, "%d.%m.%Y %H:%M:%S"
            ).replace(
                tzinfo=timezone(timedelta(hours=3))
            )

        except Exception as error:
            self.pass_time = None
            print(error)

    def update_countdown(self):
        if self.pass_time is None:
            self.countdown.setText("До пролёта: —")
            return

        now = datetime.now(
            timezone(timedelta(hours=3))
        )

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
