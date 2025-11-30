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
    QVBoxLayout, QLineEdit, QMessageBox, QInputDialog, QHBoxLayout
)
from PyQt5.QtGui import QImage, QPixmap
from PyQt5.QtCore import QTimer

# ---------------- CONFIG ----------------
DASHBOARD_URL = "https://mtpos.innonest.net/dashboard-page"
TZ = timezone(timedelta(hours=6))  # Asia/Dhaka

# ---------------- App ----------------
class SequentialFaceEmailLogin(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Face → Email → Dashboard")
        self.setGeometry(180, 100, 720, 640)

        # camera
        self.cap = cv2.VideoCapture(0)

        # ensure folders
        for d in ("logins", "csv", "users"):
            os.makedirs(d, exist_ok=True)

        # DB
        self.conn = sqlite3.connect("attendance.db")
        self.cursor = self.conn.cursor()
        self._create_tables()

        # state
        self.known_encodings = []
        self.known_ids = []
        self.known_names = []
        self.known_emails = []
        self.known_passwords = []
        self.load_users()

        self.verified_user_id = None
        self.verified_name = None
        self.verified_email = None

        # UI
        self.video_label = QLabel(self)
        self.input_id = QLineEdit(); self.input_id.setPlaceholderText("Enter User ID")
        self.input_name = QLineEdit(); self.input_name.setPlaceholderText("Enter Name")
        self.btn_verify = QPushButton("Verify Face (ID + Name)")
        self.btn_verify.clicked.connect(self.verify_face)

        self.btn_register = QPushButton("Register New User")
        self.btn_register.clicked.connect(self.register_user)

        # Email login widgets (disabled until face verified)
        self.label_email = QLineEdit(); self.label_email.setPlaceholderText("Email (auto-filled after face verify)")
        self.label_email.setEnabled(False)
        self.input_password = QLineEdit(); self.input_password.setPlaceholderText("Enter Password")
        self.input_password.setEchoMode(QLineEdit.Password); self.input_password.setEnabled(False)
        self.btn_email_login = QPushButton("Login with Email"); self.btn_email_login.setEnabled(False)
        self.btn_email_login.clicked.connect(self.login_with_email)

        # Layout
        btn_row = QHBoxLayout()
        btn_row.addWidget(self.btn_verify)
        btn_row.addWidget(self.btn_register)

        v = QVBoxLayout()
        v.addWidget(self.video_label)
        v.addWidget(self.input_id)
        v.addWidget(self.input_name)
        v.addLayout(btn_row)
        v.addWidget(self.label_email)
        v.addWidget(self.input_password)
        v.addWidget(self.btn_email_login)
        self.setLayout(v)

        # camera timer
        self.timer = QTimer()
        self.timer.timeout.connect(self.update_frame)
        self.timer.start(30)

    # ---------------- DB / CSV helpers ----------------
    def _create_tables(self):
        # attendance table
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
        # email_users table (email/password linked to user_id)
        self.cursor.execute("""
            CREATE TABLE IF NOT EXISTS email_users(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                email TEXT UNIQUE,
                password TEXT,
                user_id TEXT
            )
        """)
        self.conn.commit()

    def load_users(self):
        # load CSV users.csv (ID,Name,Email,Password,FaceImage)
        self.known_encodings = []
        self.known_ids = []
        self.known_names = []
        self.known_emails = []
        self.known_passwords = []

        csv_file = os.path.join("csv", "users.csv")
        if not os.path.exists(csv_file):
            with open(csv_file, "w", newline="") as f:
                writer = csv.writer(f)
                writer.writerow(["ID", "Name", "Email", "Password", "FaceImage"])
            return

        with open(csv_file, "r", newline="") as f:
            reader = csv.DictReader(f)
            for row in reader:
                face_path = row.get("FaceImage", "")
                if face_path and os.path.exists(face_path):
                    try:
                        img = face_recognition.load_image_file(face_path)
                        enc = face_recognition.face_encodings(img)
                        if enc:
                            self.known_encodings.append(enc[0])
                            self.known_ids.append(row["ID"])
                            self.known_names.append(row["Name"])
                            self.known_emails.append(row["Email"])
                            self.known_passwords.append(row["Password"])
                    except Exception:
                        # skip problematic file
                        continue

    # ---------------- UI camera ----------------
    def update_frame(self):
        ret, frame = self.cap.read()
        if not ret:
            return
        # convert and show in QLabel
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        h, w, ch = rgb.shape
        qimg = QImage(rgb.data, w, h, ch * w, QImage.Format_RGB888)
        self.video_label.setPixmap(QPixmap.fromImage(qimg).scaled(640, 480))

    # ---------------- Registration ----------------
    def register_user(self):
        # ask ID, Name, Email, Password via dialogs (simple flow)
        user_id, ok1 = QInputDialog.getText(self, "Register - User ID", "Enter User ID:")
        if not ok1 or not user_id.strip():
            return
        name, ok2 = QInputDialog.getText(self, "Register - Name", "Enter Name:")
        if not ok2 or not name.strip():
            return
        email, ok3 = QInputDialog.getText(self, "Register - Email", "Enter Email:")
        if not ok3 or not email.strip():
            return
        password, ok4 = QInputDialog.getText(self, "Register - Password", "Enter Password:")
        if not ok4 or not password:
            return

        # check duplicates (ID, Name, Email)
        if user_id in self.known_ids:
            QMessageBox.warning(self, "Register", "User ID already exists")
            return
        if name in self.known_names:
            QMessageBox.warning(self, "Register", "Name already exists")
            return
        if email in self.known_emails:
            QMessageBox.warning(self, "Register", "Email already registered")
            return

        # capture face frame now
        ret, frame = self.cap.read()
        if not ret:
            QMessageBox.warning(self, "Register", "Camera not available")
            return

        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        encs = face_recognition.face_encodings(rgb)
        if not encs:
            QMessageBox.warning(self, "Register", "No face detected; try again")
            return

        # ensure unique face (compare against existing encodings)
        new_enc = encs[0]
        for known in self.known_encodings:
            if face_recognition.compare_faces([known], new_enc, tolerance=0.5)[0]:
                QMessageBox.warning(self, "Register", "Face already registered for another user")
                return

        # save face image to users folder
        face_path = os.path.join("users", f"{user_id}_{name}.jpg")
        cv2.imwrite(face_path, frame)

        # append to csv/users.csv
        csv_file = os.path.join("csv", "users.csv")
        with open(csv_file, "a", newline="") as f:
            writer = csv.writer(f)
            writer.writerow([user_id, name, email, password, face_path])

        # insert into email_users table
        try:
            self.cursor.execute("INSERT INTO email_users(email, password, user_id) VALUES (?, ?, ?)",
                                (email, password, user_id))
            self.conn.commit()
        except sqlite3.IntegrityError:
            # if for some reason email exists in DB, rollback CSV entry (cleanup) and notify
            QMessageBox.warning(self, "Register", "Email already exists in DB; registration aborted")
            # remove CSV last line is complex so just notify
            return

        # reload known users
        self.load_users()
        QMessageBox.information(self, "Register", f"Registered {name} ({user_id}) successfully")

    # ---------------- Face verification (ID+Name) ----------------
    def verify_face(self):
        user_id = self.input_id.text().strip()
        name = self.input_name.text().strip()
        if not user_id or not name:
            QMessageBox.warning(self, "Verify", "Enter User ID and Name")
            return

        # find index of matching ID+Name
        indices = [i for i, uid in enumerate(self.known_ids) if uid == user_id and self.known_names[i] == name]
        if not indices:
            QMessageBox.warning(self, "Verify", "No registered user with that ID and Name")
            return
        idx = indices[0]

        ret, frame = self.cap.read()
        if not ret:
            QMessageBox.warning(self, "Verify", "Camera not available")
            return

        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        encs = face_recognition.face_encodings(rgb)
        if not encs:
            QMessageBox.warning(self, "Verify", "No face detected; try again")
            return

        # compare only to that user's encoding
        match = face_recognition.compare_faces([self.known_encodings[idx]], encs[0], tolerance=0.5)[0]
        if not match:
            QMessageBox.critical(self, "Verify", "Face does NOT match the provided ID and Name")
            return

        # success: save attendance (face verification step)
        image_path = self._save_login_image(frame, user_id, name)
        self._save_attendance(user_id, name, image_path)

        # enable & autofill email field for this user
        email = self.known_emails[idx]
        self.verified_user_id = user_id
        self.verified_name = name
        self.verified_email = email

        self.label_email.setText(email)
        self.label_email.setEnabled(True)
        self.input_password.setEnabled(True)
        self.btn_email_login.setEnabled(True)

        QMessageBox.information(self, "Verify", f"Face verified for {name}. Enter password to complete login.")

    # ---------------- Email login ----------------
    def login_with_email(self):
        if not self.verified_user_id:
            QMessageBox.warning(self, "Login", "Face verification required first")
            return

        email = self.label_email.text().strip()
        password = self.input_password.text().strip()
        self.cursor.execute("SELECT * FROM email_users WHERE email=? AND password=? AND user_id=?",
                            (email, password, self.verified_user_id))
        row = self.cursor.fetchone()
        if row:
            QMessageBox.information(self, "Login", f"Login successful. Welcome {self.verified_name}")
            # open dashboard
            webbrowser.open(DASHBOARD_URL)
            # reset verification (optional)
            self.verified_user_id = None
            self.verified_name = None
            self.verified_email = None
            self.label_email.clear(); self.label_email.setEnabled(False)
            self.input_password.clear(); self.input_password.setEnabled(False)
            self.btn_email_login.setEnabled(False)
        else:
            QMessageBox.critical(self, "Login", "Invalid password for this user")

    # ---------------- attendance & image helpers ----------------
    def _save_login_image(self, frame, user_id, name):
        now = datetime.now(TZ)
        date = now.strftime("%Y-%m-%d")
        ts = now.strftime("%Y-%m-%d_%H-%M-%S")
        folder = os.path.join("logins", date)
        os.makedirs(folder, exist_ok=True)
        filename = os.path.join(folder, f"{user_id}_{name}_{ts}.jpg")
        cv2.imwrite(filename, frame)
        return filename

    def _save_attendance(self, user_id, name, image_path):
        now = datetime.now(TZ)
        date = now.strftime("%Y-%m-%d")
        t = now.strftime("%H:%M:%S")

        # sqlite
        self.cursor.execute("INSERT INTO attendance(user_id, name, date, time, image_path) VALUES (?, ?, ?, ?, ?)",
                            (user_id, name, date, t, image_path))
        self.conn.commit()

        # CSV per day
        csvf = os.path.join("csv", f"attendance_{date}.csv")
        file_exists = os.path.exists(csvf)
        with open(csvf, "a", newline="") as f:
            writer = csv.writer(f)
            if not file_exists:
                writer.writerow(["ID", "Name", "Date", "Time", "ImagePath"])
            writer.writerow([user_id, name, date, t, image_path])

    # ---------------- cleanup ----------------
    def closeEvent(self, ev):
        try:
            self.cap.release()
        except:
            pass
        try:
            self.conn.close()
        except:
            pass
        ev.accept()


if __name__ == "__main__":
    app = QApplication(sys.argv)
    w = SequentialFaceEmailLogin()
    w.show()
    sys.exit(app.exec_())
