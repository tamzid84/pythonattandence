import sys
import cv2
import face_recognition
import sqlite3
import os
import csv
from datetime import datetime, timedelta, timezone

from PyQt5.QtWidgets import (
    QApplication, QWidget, QLabel, QPushButton,
    QVBoxLayout, QHBoxLayout, QLineEdit, QMessageBox
)
from PyQt5.QtGui import QImage, QPixmap
from PyQt5.QtCore import QTimer


class FaceLoginApp(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Multi-User Face Login with Registration")
        self.setGeometry(200, 200, 600, 600)

        # Camera
        self.camera = cv2.VideoCapture(0)

        # Load all users
        self.known_encodings = []
        self.known_names = []
        self.load_users()

        # Create folders
        for folder in ["logins", "csv", "users"]:
            if not os.path.exists(folder):
                os.makedirs(folder)

        # SQLite
        self.create_database()

        # UI Elements
        self.video_label = QLabel(self)

        # Buttons
        self.btn_login = QPushButton("Login")
        self.btn_login.clicked.connect(self.start_login)

        self.name_input = QLineEdit(self)
        self.name_input.setPlaceholderText("Enter name to register")

        self.btn_register = QPushButton("Register New User")
        self.btn_register.clicked.connect(self.register_user)

        # Layouts
        v_layout = QVBoxLayout()
        v_layout.addWidget(self.video_label)

        h_layout = QHBoxLayout()
        h_layout.addWidget(self.name_input)
        h_layout.addWidget(self.btn_register)

        v_layout.addLayout(h_layout)
        v_layout.addWidget(self.btn_login)

        self.setLayout(v_layout)

        # Timer
        self.timer = QTimer()
        self.timer.timeout.connect(self.update_frame)
        self.timer.start(20)

    # ---------------- Load Users ----------------
    def load_users(self):
        self.known_encodings = []
        self.known_names = []
        if not os.path.exists("users"):
            os.makedirs("users")
        for filename in os.listdir("users"):
            if filename.endswith(".jpg") or filename.endswith(".png"):
                path = os.path.join("users", filename)
                image = face_recognition.load_image_file(path)
                encoding = face_recognition.face_encodings(image)
                if encoding:
                    self.known_encodings.append(encoding[0])
                    self.known_names.append(os.path.splitext(filename)[0])

    # ---------------- Database ----------------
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

    # ---------------- Attendance ----------------
    def save_attendance(self, name, image_path):
        bd_time = datetime.now(timezone(timedelta(hours=6)))
        today_date = bd_time.strftime("%Y-%m-%d")
        current_time = bd_time.strftime("%H:%M:%S")

        # SQLite
        self.cursor.execute("""
            INSERT INTO attendance(name, date, time, image_path)
            VALUES (?, ?, ?, ?)
        """, (name, today_date, current_time, image_path))
        self.conn.commit()

        # CSV (datewise)
        csv_file = f"csv/attendance_{today_date}.csv"
        file_exists = os.path.exists(csv_file)
        with open(csv_file, mode="a", newline="") as f:
            writer = csv.writer(f)
            if not file_exists:
                writer.writerow(["name", "date", "time", "image_path"])
            writer.writerow([name, today_date, current_time, image_path])

    # ---------------- Save Picture ----------------
    def save_picture(self, frame, name, folder="logins"):
        bd_time = datetime.now(timezone(timedelta(hours=6)))
        today_date = bd_time.strftime("%Y-%m-%d")
        timestamp = bd_time.strftime("%Y-%m-%d_%H-%M-%S")

        folder_path = os.path.join(folder, today_date)
        if not os.path.exists(folder_path):
            os.makedirs(folder_path)

        filename = os.path.join(folder_path, f"{name}_{timestamp}.jpg")
        cv2.imwrite(filename, frame)
        return filename

    # ---------------- Update Frame ----------------
    def update_frame(self):
        ret, frame = self.camera.read()
        if not ret:
            return
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        h, w, ch = rgb.shape
        qImg = QImage(rgb.data, w, h, ch * w, QImage.Format_RGB888)
        self.video_label.setPixmap(QPixmap.fromImage(qImg))

    # ---------------- Login ----------------
    def start_login(self):
        ret, frame = self.camera.read()
        if not ret:
            return

        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        faces = face_recognition.face_encodings(rgb)

        if len(faces) == 0:
            QMessageBox.warning(self, "Error", "No face detected!")
            return

        for face_encoding in faces:
            matches = face_recognition.compare_faces(self.known_encodings, face_encoding)
            if True in matches:
                index = matches.index(True)
                name = self.known_names[index]
                image_path = self.save_picture(frame, name)
                self.save_attendance(name, image_path)
                QMessageBox.information(self, "Login", f"Login Successful!\nWelcome {name}")
                return

        QMessageBox.critical(self, "Login Failed", "Face not recognized")

    # ---------------- Register New User ----------------
    def register_user(self):
        name = self.name_input.text().strip()
        if not name:
            QMessageBox.warning(self, "Error", "Enter a name to register")
            return

        ret, frame = self.camera.read()
        if not ret:
            QMessageBox.warning(self, "Error", "Camera not available")
            return

        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        faces = face_recognition.face_encodings(rgb)

        if len(faces) == 0:
            QMessageBox.warning(self, "Error", "No face detected, try again")
            return

        # Save face to users folder
        user_file = os.path.join("users", f"{name}.jpg")
        cv2.imwrite(user_file, frame)

        # Reload users
        self.load_users()

        QMessageBox.information(self, "Success", f"User {name} registered successfully!")

    # ---------------- Close Event ----------------
    def closeEvent(self, event):
        self.camera.release()
        self.conn.close()
        event.accept()


if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = FaceLoginApp()
    window.show()
    sys.exit(app.exec_())
