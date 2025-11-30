import sys
import cv2
import face_recognition
import sqlite3
import os
import csv
from datetime import datetime, timedelta, timezone

from PyQt5.QtWidgets import QApplication, QWidget, QLabel, QPushButton, QVBoxLayout, QMessageBox
from PyQt5.QtGui import QImage, QPixmap
from PyQt5.QtCore import QTimer


class FaceLoginApp(QWidget):
    def __init__(self):
        super().__init__()

        self.setWindowTitle("Face Login System with Attendance")
        self.setGeometry(200, 200, 500, 500)

        # Camera
        self.camera = cv2.VideoCapture(0)

        # Load known face
        self.known_image = face_recognition.load_image_file("tamim.jpg")
        self.known_encoding = face_recognition.face_encodings(self.known_image)[0]

        # Create folder to save login photos
        if not os.path.exists("logins"):
            os.makedirs("logins")

        # Connect SQLite
        self.create_database()

        # CSV File
        self.csv_file = "attendance.csv"
        self.init_csv()

        # UI Elements
        self.video_label = QLabel(self)
        self.btn_start = QPushButton("Start Login")
        self.btn_start.clicked.connect(self.start_login)

        layout = QVBoxLayout()
        layout.addWidget(self.video_label)
        layout.addWidget(self.btn_start)
        self.setLayout(layout)

        # Timer for frames
        self.timer = QTimer()
        self.timer.timeout.connect(self.update_frame)
        self.timer.start(20)

    # ----------------------------------------------------------
    # CREATE DATABASE
    # ----------------------------------------------------------
    def create_database(self):
        self.conn = sqlite3.connect("attendance.db")
        self.cursor = self.conn.cursor()
        self.cursor.execute("""
            CREATE TABLE IF NOT EXISTS attendance(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT,
                date TEXT,
                time TEXT,
                image_path TEXT
            )
        """)
        self.conn.commit()

    # ----------------------------------------------------------
    # INIT CSV FILE
    # ----------------------------------------------------------
    def init_csv(self):
        if not os.path.exists(self.csv_file):
            with open(self.csv_file, mode="w", newline="") as f:
                writer = csv.writer(f)
                writer.writerow(["name", "date", "time", "image_path"])

    # ----------------------------------------------------------
    # SAVE ATTENDANCE
    # ----------------------------------------------------------
    def save_attendance(self, name, image_path):
        bd_time = datetime.now(timezone(timedelta(hours=6)))
        today_date = bd_time.strftime("%Y-%m-%d")
        current_time = bd_time.strftime("%H:%M:%S")

        # Save to SQLite
        self.cursor.execute("""
            INSERT INTO attendance(name, date, time, image_path)
            VALUES (?, ?, ?, ?)
        """, (name, today_date, current_time, image_path))
        self.conn.commit()

        # Save to CSV
        with open(self.csv_file, mode="a", newline="") as f:
            writer = csv.writer(f)
            writer.writerow([name, today_date, current_time, image_path])

    # ----------------------------------------------------------
    # SAVE PICTURE
    # ----------------------------------------------------------
    def save_picture(self, frame):
        bd_time = datetime.now(timezone(timedelta(hours=6)))
        timestamp = bd_time.strftime("%Y-%m-%d_%H-%M-%S")
        filename = f"logins/login_{timestamp}.jpg"
        cv2.imwrite(filename, frame)
        return filename

    # ----------------------------------------------------------
    # UPDATE VIDEO FRAME
    # ----------------------------------------------------------
    def update_frame(self):
        ret, frame = self.camera.read()
        if not ret:
            return

        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        h, w, ch = rgb.shape
        qImg = QImage(rgb.data, w, h, ch * w, QImage.Format_RGB888)
        self.video_label.setPixmap(QPixmap.fromImage(qImg))

    # ----------------------------------------------------------
    # LOGIN FUNCTION
    # ----------------------------------------------------------
    def start_login(self):
        ret, frame = self.camera.read()
        if not ret:
            return

        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        faces = face_recognition.face_encodings(rgb)

        if len(faces) == 0:
            QMessageBox.warning(self, "Error", "No face detected!")
            return

        match = face_recognition.compare_faces([self.known_encoding], faces[0])[0]

        if match:
            name = "Tamim"

            # Save picture
            image_path = self.save_picture(frame)

            # Save attendance
            self.save_attendance(name, image_path)

            QMessageBox.information(self, "Login", f"Login Successful!\nWelcome {name}")
        else:
            QMessageBox.critical(self, "Login Failed", "Face not recognized")

    # ----------------------------------------------------------
    # CLOSE EVENT
    # ----------------------------------------------------------
    def closeEvent(self, event):
        self.camera.release()
        self.conn.close()
        event.accept()


if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = FaceLoginApp()
    window.show()
    sys.exit(app.exec_())
