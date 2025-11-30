import sys
import os
import cv2
import csv
import sqlite3
import face_recognition
import webbrowser
from datetime import datetime, timezone, timedelta

from PyQt5.QtWidgets import (
    QApplication, QWidget, QLabel, QPushButton,
    QVBoxLayout, QLineEdit, QMessageBox, QFormLayout, QInputDialog
)
from PyQt5.QtGui import QImage, QPixmap
from PyQt5.QtCore import QTimer

class FaceIDLoginSystem(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Face + ID + Email Login System")
        self.setGeometry(200, 200, 700, 600)

        # Camera
        self.camera = cv2.VideoCapture(0)

        # Folders
        for folder in ["logins", "csv", "users"]:
            if not os.path.exists(folder):
                os.makedirs(folder)

        # Load Face Users
        self.known_encodings = []
        self.known_ids = []
        self.known_names = []
        self.load_users()

        # SQLite
        self.conn = sqlite3.connect("attendance.db")
        self.cursor = self.conn.cursor()
        self.create_attendance_table()
        self.create_email_users_table()

        # UI
        self.face_label = QLabel(self)
        self.input_id = QLineEdit()
        self.input_id.setPlaceholderText("Enter User ID")
        self.input_name = QLineEdit()
        self.input_name.setPlaceholderText("Enter Name")
        self.btn_verify_face = QPushButton("Verify Face")
        self.btn_verify_face.clicked.connect(self.verify_face)
        self.btn_register_user = QPushButton("Register New User")
        self.btn_register_user.clicked.connect(self.register_user)

        self.input_email = QLineEdit()
        self.input_email.setPlaceholderText("Enter Email")
        self.input_email.setEnabled(False)
        self.input_password = QLineEdit()
        self.input_password.setPlaceholderText("Enter Password")
        self.input_password.setEchoMode(QLineEdit.Password)
        self.input_password.setEnabled(False)
        self.btn_email_login = QPushButton("Login with Email")
        self.btn_email_login.setEnabled(False)
        self.btn_email_login.clicked.connect(self.login_with_email)

        layout = QVBoxLayout()
        layout.addWidget(self.face_label)
        layout.addWidget(self.input_id)
        layout.addWidget(self.input_name)
        layout.addWidget(self.btn_verify_face)
        layout.addWidget(self.btn_register_user)
        layout.addWidget(QLabel("Email Login (Enabled after Face Verification):"))
        layout.addWidget(self.input_email)
        layout.addWidget(self.input_password)
        layout.addWidget(self.btn_email_login)
        self.setLayout(layout)

        # Camera timer
        self.timer = QTimer()
        self.timer.timeout.connect(self.update_camera)
        self.timer.start(20)

        self.verified_user_id = None
        self.verified_name = None

    # Load users from CSV
    def load_users(self):
        self.known_encodings = []
        self.known_ids = []
        self.known_names = []

        csv_file = "csv/users.csv"
        if not os.path.exists(csv_file):
            with open(csv_file, "w", newline="") as f:
                writer = csv.writer(f)
                writer.writerow(["ID", "Name", "Email", "Password", "FaceImage"])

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

    # SQLite tables
    def create_attendance_table(self):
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

    def create_email_users_table(self):
        self.cursor.execute("""
            CREATE TABLE IF NOT EXISTS email_users(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                email TEXT UNIQUE,
                password TEXT,
                user_id TEXT
            )
        """)
        self.conn.commit()

    # Camera update
    def update_camera(self):
        ret, frame = self.camera.read()
        if not ret:
            return
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        h, w, ch = rgb.shape
        qImg = QImage(rgb.data, w, h, ch * w, QImage.Format_RGB888)
        self.face_label.setPixmap(QPixmap.fromImage(qImg))

    # ---------------- Register User ----------------
    def register_user(self):
        user_id, ok1 = QInputDialog.getText(self, "User ID", "Enter User ID:")
        name, ok2 = QInputDialog.getText(self, "Name", "Enter Name:")
        email, ok3 = QInputDialog.getText(self, "Email", "Enter Email:")
        password, ok4 = QInputDialog.getText(self, "Password", "Enter Password:")

        if not (ok1 and ok2 and ok3 and ok4) or not (user_id and name and email and password):
            QMessageBox.warning(self, "Error", "All fields are required")
            return

        # Capture face
        ret, frame = self.camera.read()
        if not ret:
            QMessageBox.warning(self, "Error", "Camera not available")
            return

        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        faces = face_recognition.face_encodings(rgb)
        if len(faces) == 0:
            QMessageBox.warning(self, "Error", "No face detected!")
            return

        new_encoding = faces[0]
        for known_face in self.known_encodings:
            if face_recognition.compare_faces([known_face], new_encoding, tolerance=0.5)[0]:
                QMessageBox.warning(self, "Error", "Face already registered!")
                return

        # Save face image
        face_path = f"users/{user_id}_{name}.jpg"
        cv2.imwrite(face_path, frame)

        # Append to CSV
        with open("csv/users.csv", "a", newline="") as f:
            writer = csv.writer(f)
            writer.writerow([user_id, name, email, password, face_path])

        # Add to SQLite email users
        self.cursor.execute(
            "INSERT INTO email_users(email, password, user_id) VALUES (?, ?, ?)",
            (email, password, user_id)
        )
        self.conn.commit()

        self.load_users()
        QMessageBox.information(self, "Success", f"User {name} registered successfully!")

    # ---------------- Face Verification ----------------
    def verify_face(self):
        user_id = self.input_id.text().strip()
        name = self.input_name.text().strip()

        if not user_id or not name:
            QMessageBox.warning(self, "Error", "Enter User ID and Name")
            return

        index = [i for i, uid in enumerate(self.known_ids) if uid == user_id and self.known_names[i] == name]
        if not index:
            QMessageBox.warning(self, "Error", "No face registered for this User ID & Name")
            return
        index = index[0]

        ret, frame = self.camera.read()
        if not ret:
            QMessageBox.warning(self, "Error", "Camera not available")
            return

        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        faces = face_recognition.face_encodings(rgb)
        if len(faces) == 0:
            QMessageBox.warning(self, "Error", "No face detected")
            return

        if face_recognition.compare_faces([self.known_encodings[index]], faces[0], tolerance=0.5)[0]:
            self.verified_user_id = user_id
            self.verified_name = name
            image_path = self.save_login_image(frame, user_id, name)
            self.save_attendance(user_id, name, image_path)
            QMessageBox.information(self, "Verified", f"Face verified for {name}")

            # Enable email login
            self.input_email.setEnabled(True)
            self.input_password.setEnabled(True)
            self.btn_email_login.setEnabled(True)
        else:
            QMessageBox.critical(self, "Verification Failed", "Face does not match the ID & Name")

    # ---------------- Email Login ----------------
    def login_with_email(self):
        if not self.verified_user_id:
            QMessageBox.warning(self, "Error", "Face verification required first!")
            return

        email = self.input_email.text().strip()
        password = self.input_password.text().strip()
        self.cursor.execute(
            "SELECT * FROM email_users WHERE email=? AND password=? AND user_id=?",
            (email, password, self.verified_user_id)
        )
        user = self.cursor.fetchone()
        if user:
            QMessageBox.information(self, "Login Successful", f"Welcome {self.verified_name}!")
            webbrowser.open("https://mtpos.innonest.net/dashboard-page")
        else:
            QMessageBox.critical(self, "Login Failed", "Invalid email/password for this user!")

    # ---------------- Attendance Logging ----------------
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

        # CSV
        csv_file = f"csv/attendance_{today_date}.csv"
        file_exists = os.path.exists(csv_file)
        with open(csv_file, "a", newline="") as f:
            writer = csv.writer(f)
            if not file_exists:
                writer.writerow(["ID", "Name", "Date", "Time", "ImagePath"])
            writer.writerow([user_id, name, today_date, current_time, image_path])

    # Save login image
    def save_login_image(self, frame, user_id, name):
        bd_time = datetime.now(timezone(timedelta(hours=6)))
        today_date = bd_time.strftime("%Y-%m-%d")
        timestamp = bd_time.strftime("%H-%M-%S")

        folder_path = os.path.join("logins", today_date)
        if not os.path.exists(folder_path):
            os.makedirs(folder_path)

        filename = os.path.join(folder_path, f"{user_id}_{name}_{timestamp}.jpg")
        cv2.imwrite(filename, frame)
        return filename

    # Close
    def closeEvent(self, event):
        self.camera.release()
        self.conn.close()
        event.accept()


if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = FaceIDLoginSystem()
    window.show()
    sys.exit(app.exec_())
