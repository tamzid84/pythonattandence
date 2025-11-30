import sys
import os
import cv2
import csv
import sqlite3
import face_recognition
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
        self.setWindowTitle("Face Login System with Registration")
        self.setGeometry(200, 200, 640, 600)

        # Camera
        self.camera = cv2.VideoCapture(0)

        # Folders
        for folder in ["logins", "csv", "users"]:
            if not os.path.exists(folder):
                os.makedirs(folder)

        # Load existing users
        self.known_encodings = []
        self.known_ids = []
        self.known_names = []
        self.load_users()

        # SQLite database
        self.create_database()

        # ----------------- UI -----------------
        self.video_label = QLabel(self)

        self.input_id = QLineEdit()
        self.input_id.setPlaceholderText("Enter User ID")
        self.input_name = QLineEdit()
        self.input_name.setPlaceholderText("Enter Name")

        self.btn_register = QPushButton("Register User")
        self.btn_register.clicked.connect(self.register_user)

        self.btn_login = QPushButton("Login")
        self.btn_login.clicked.connect(self.start_login)

        h_layout = QHBoxLayout()
        h_layout.addWidget(self.input_id)
        h_layout.addWidget(self.input_name)
        h_layout.addWidget(self.btn_register)

        v_layout = QVBoxLayout()
        v_layout.addWidget(self.video_label)
        v_layout.addLayout(h_layout)
        v_layout.addWidget(self.btn_login)

        self.setLayout(v_layout)

        # Timer for camera
        self.timer = QTimer()
        self.timer.timeout.connect(self.update_frame)
        self.timer.start(20)

    # ----------------- Load Users from CSV -----------------
    def load_users(self):
        self.known_encodings = []
        self.known_ids = []
        self.known_names = []

        csv_file = "csv/users.csv"
        if not os.path.exists(csv_file):
            with open(csv_file, "w", newline="") as f:
                writer = csv.writer(f)
                writer.writerow(["ID", "Name", "FaceImage"])

        with open(csv_file, "r") as f:
            reader = csv.DictReader(f)
            for row in reader:
                face_path = row["FaceImage"]
                if os.path.exists(face_path):
                    image = face_recognition.load_image_file(face_path)
                    encoding = face_recognition.face_encodings(image)
                    if encoding:
                        self.known_encodings.append(encoding[0])
                        self.known_ids.append(row["ID"])
                        self.known_names.append(row["Name"])

    # ----------------- Database -----------------
    def create_database(self):
        self.conn = sqlite3.connect("attendance.db")
        self.cursor = self.conn.cursor()
        self.cursor.execute("""
            CREATE TABLE IF NOT EXISTS attendance(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id TEXT,
                name TEXT,
                date TEXT,
                time TEXT,
                image_path TEXT
            )
        """)
        self.conn.commit()

    # ----------------- Attendance -----------------
    def save_attendance(self, user_id, name, image_path):
        bd_time = datetime.now(timezone(timedelta(hours=6)))
        today_date = bd_time.strftime("%Y-%m-%d")
        current_time = bd_time.strftime("%H:%M:%S")

        # SQLite
        self.cursor.execute("""
            INSERT INTO attendance(user_id, name, date, time, image_path)
            VALUES (?, ?, ?, ?, ?)
        """, (user_id, name, today_date, current_time, image_path))
        self.conn.commit()

        # CSV (datewise)
        csv_file = f"csv/attendance_{today_date}.csv"
        file_exists = os.path.exists(csv_file)
        with open(csv_file, "a", newline="") as f:
            writer = csv.writer(f)
            if not file_exists:
                writer.writerow(["ID", "Name", "Date", "Time", "ImagePath"])
            writer.writerow([user_id, name, today_date, current_time, image_path])

    # ----------------- Save Picture -----------------
    def save_picture(self, frame, user_id, name, folder="logins"):
        bd_time = datetime.now(timezone(timedelta(hours=6)))
        today_date = bd_time.strftime("%Y-%m-%d")
        timestamp = bd_time.strftime("%Y-%m-%d_%H-%M-%S")

        folder_path = os.path.join(folder, today_date)
        if not os.path.exists(folder_path):
            os.makedirs(folder_path)

        filename = os.path.join(folder_path, f"{user_id}_{name}_{timestamp}.jpg")
        cv2.imwrite(filename, frame)
        return filename

    # ----------------- Update Camera Frame -----------------
    def update_frame(self):
        ret, frame = self.camera.read()
        if not ret:
            return
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        h, w, ch = rgb.shape
        qImg = QImage(rgb.data, w, h, ch * w, QImage.Format_RGB888)
        self.video_label.setPixmap(QPixmap.fromImage(qImg))

    # ----------------- Login -----------------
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
                user_id = self.known_ids[index]
                name = self.known_names[index]
                image_path = self.save_picture(frame, user_id, name)
                self.save_attendance(user_id, name, image_path)
                QMessageBox.information(self, "Login", f"Login Successful!\nWelcome {name}")
                return

        QMessageBox.critical(self, "Login Failed", "Face not recognized")

    # ----------------- Register User -----------------
    def register_user(self):
        user_id = self.input_id.text().strip()
        name = self.input_name.text().strip()

        if not user_id or not name:
            QMessageBox.warning(self, "Error", "Enter both ID and Name")
            return

        # CSV duplicate check
        csv_file = "csv/users.csv"
        with open(csv_file, "r") as f:
            reader = csv.DictReader(f)
            for row in reader:
                if row["ID"] == user_id:
                    QMessageBox.warning(self, "Error", f"User ID '{user_id}' already exists")
                    return
                if row["Name"].lower() == name.lower():
                    QMessageBox.warning(self, "Error", f"User Name '{name}' already exists")
                    return

        # Capture face
        ret, frame = self.camera.read()
        if not ret:
            QMessageBox.warning(self, "Error", "Camera not available")
            return

        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        faces = face_recognition.face_encodings(rgb)
        if len(faces) == 0:
            QMessageBox.warning(self, "Error", "No face detected, try again")
            return

        new_face_encoding = faces[0]

        # Check for unique face
        for known_face in self.known_encodings:
            match = face_recognition.compare_faces([known_face], new_face_encoding, tolerance=0.5)
            if match[0]:
                QMessageBox.warning(self, "Error", "This face is already registered for another user!")
                return

        # Save face image
        user_file = os.path.join("users", f"{user_id}_{name}.jpg")
        cv2.imwrite(user_file, frame)

        # Append to CSV
        with open(csv_file, "a", newline="") as f:
            writer = csv.writer(f)
            writer.writerow([user_id, name, user_file])

        # Reload users
        self.load_users()
        QMessageBox.information(self, "Success", f"User {name} ({user_id}) registered successfully!")

    # ----------------- Close Event -----------------
    def closeEvent(self, event):
        self.camera.release()
        self.conn.close()
        event.accept()


if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = FaceLoginApp()
    window.show()
    sys.exit(app.exec_())
