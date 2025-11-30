import sys
import os
import csv
import sqlite3
import cv2
import face_recognition
import traceback
from datetime import datetime, timezone, timedelta

from PyQt5.QtWidgets import (
    QApplication, QWidget, QLabel, QPushButton, QVBoxLayout, QHBoxLayout,
    QLineEdit, QMessageBox, QInputDialog, QFrame
)
from PyQt5.QtGui import QImage, QPixmap, QFont, QPalette, QColor
from PyQt5.QtCore import QTimer

# Playwright (synchronous API)
from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeoutError

# ---------------- CONFIG ----------------
LOGIN_URL = "https://mtpos.innonest.net/login-page"
DASHBOARD_PART = "/dashboard-page"
TZ = timezone(timedelta(hours=6))  # Asia/Dhaka

# CSS styling for a modern look
APP_STYLE = """
QWidget {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
                                stop:0 #eef2f7, stop:1 #dfe9f3);
    font-family: "Segoe UI", Roboto, Arial;
}
QLabel#title {
    font-size: 20px;
    font-weight: 600;
    color: #1f2d3d;
    margin-bottom: 8px;
}
QLabel {
    color: #1f2d3d;
    font-size: 13px;
}
QLineEdit {
    border: 1px solid #bfcbd8;
    border-radius: 8px;
    padding: 8px;
    background: white;
}
QPushButton {
    background-color: #2b8cff;
    color: white;
    border-radius: 8px;
    padding: 8px 12px;
    font-weight: 600;
}
QPushButton:hover {
    background-color: #1670ff;
}
QPushButton:disabled {
    background-color: #9fc3ff;
    color: #eaf2ff;
}
QFrame#video_frame {
    border-radius: 12px;
    background: #ffffff;
    border: 1px solid #d1dbe8;
    padding: 6px;
}
"""

# ---------------- Application ----------------
class FaceAutoLoginApp(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Face → Email → Auto Login (Playwright)")
        self.setGeometry(180, 80, 820, 700)
        self.setStyleSheet(APP_STYLE)

        # camera capture
        self.cap = cv2.VideoCapture(0)

        # ensure folders
        for d in ("logins", "csv", "users"):
            os.makedirs(d, exist_ok=True)

        # SQLite setup
        self.conn = sqlite3.connect("attendance.db")
        self.cursor = self.conn.cursor()
        self._create_tables()

        # runtime state
        self.known_encodings = []
        self.known_ids = []
        self.known_names = []
        self.known_emails = []
        self.known_passwords = []
        self.load_users()

        self.verified_user_id = None
        self.verified_name = None
        self.verified_email = None

        # ---- UI ----
        title = QLabel("Face → Email → Auto Login")
        title.setObjectName("title")
        title.setFont(QFont("Segoe UI", 18, QFont.Bold))

        # Video frame (QLabel inside styled QFrame)
        video_frame_container = QFrame()
        video_frame_container.setObjectName("video_frame")
        self.video_label = QLabel()
        self.video_label.setFixedSize(640, 480)
        # center video_label inside frame
        vf_layout = QVBoxLayout(video_frame_container)
        vf_layout.addWidget(self.video_label)

        # inputs
        self.input_id = QLineEdit(); self.input_id.setPlaceholderText("User ID")
        self.input_name = QLineEdit(); self.input_name.setPlaceholderText("Name")

        self.btn_verify = QPushButton("Verify Face (ID + Name)")
        self.btn_verify.clicked.connect(self.verify_face)

        self.btn_register = QPushButton("Register New User")
        self.btn_register.clicked.connect(self.register_user)

        # email login inputs (disabled until face verification)
        self.label_email = QLineEdit()
        self.label_email.setPlaceholderText("Email (auto-filled after face verify)")
        self.label_email.setEnabled(False)
        self.input_password = QLineEdit()
        self.input_password.setPlaceholderText("Enter Password")
        self.input_password.setEchoMode(QLineEdit.Password)
        self.input_password.setEnabled(False)

        self.btn_auto_login = QPushButton("Auto Login to Dashboard")
        self.btn_auto_login.setEnabled(False)
        self.btn_auto_login.clicked.connect(self.auto_login_playwright)

        # arrange layouts
        top_row = QHBoxLayout()
        left_col = QVBoxLayout()
        left_col.addWidget(title)
        left_col.addWidget(video_frame_container)
        left_col.addStretch()

        right_col = QVBoxLayout()
        right_col.addWidget(QLabel("Enter ID and Name for Face Verification:"))
        right_col.addWidget(self.input_id)
        right_col.addWidget(self.input_name)
        right_col.addSpacing(6)

        btn_row = QHBoxLayout()
        btn_row.addWidget(self.btn_verify)
        btn_row.addWidget(self.btn_register)

        right_col.addLayout(btn_row)
        right_col.addSpacing(12)

        right_col.addWidget(QLabel("Email (Auto-filled):"))
        right_col.addWidget(self.label_email)
        right_col.addWidget(QLabel("Password:"))
        right_col.addWidget(self.input_password)
        right_col.addSpacing(10)
        right_col.addWidget(self.btn_auto_login)
        right_col.addStretch()

        top_row.addLayout(left_col, 2)
        top_row.addLayout(right_col, 1)

        main_layout = QVBoxLayout()
        main_layout.addLayout(top_row)
        self.setLayout(main_layout)

        # camera timer
        self.timer = QTimer()
        self.timer.timeout.connect(self.update_frame)
        self.timer.start(30)

    # ---------------- DB / CSV ----------------
    def _create_tables(self):
        # attendance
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
        # email_users table for authentication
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
        """Load CSV users.csv (ID,Name,Email,Password,FaceImage) and compute encodings."""
        self.known_encodings = []
        self.known_ids = []
        self.known_names = []
        self.known_emails = []
        self.known_passwords = []

        csv_file = os.path.join("csv", "users.csv")
        if not os.path.exists(csv_file):
            # create header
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
                        encs = face_recognition.face_encodings(img)
                        if encs:
                            self.known_encodings.append(encs[0])
                            self.known_ids.append(row["ID"])
                            self.known_names.append(row["Name"])
                            self.known_emails.append(row["Email"])
                            self.known_passwords.append(row["Password"])
                    except Exception:
                        # skip problematic files
                        continue

    # ---------------- Camera UI ----------------
    def update_frame(self):
        ret, frame = self.cap.read()
        if not ret:
            return
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        h, w, ch = rgb.shape
        qimg = QImage(rgb.data, w, h, ch * w, QImage.Format_RGB888)
        self.video_label.setPixmap(QPixmap.fromImage(qimg).scaled(self.video_label.size()))

    # ---------------- Registration ----------------
    def register_user(self):
        try:
            user_id, ok1 = QInputDialog.getText(self, "Register", "User ID:")
            if not ok1 or not user_id.strip():
                return
            name, ok2 = QInputDialog.getText(self, "Register", "Name:")
            if not ok2 or not name.strip():
                return
            email, ok3 = QInputDialog.getText(self, "Register", "Email:")
            if not ok3 or not email.strip():
                return
            password, ok4 = QInputDialog.getText(self, "Register", "Password:")
            if not ok4 or not password:
                return

            # duplicate checks
            if user_id in self.known_ids:
                QMessageBox.warning(self, "Register", "User ID already exists")
                return
            if name in self.known_names:
                QMessageBox.warning(self, "Register", "Name already exists")
                return
            if email in self.known_emails:
                QMessageBox.warning(self, "Register", "Email already registered")
                return

            # capture face frame
            ret, frame = self.cap.read()
            if not ret:
                QMessageBox.warning(self, "Register", "Camera not available")
                return

            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            encs = face_recognition.face_encodings(rgb)
            if not encs:
                QMessageBox.warning(self, "Register", "No face detected; try again")
                return

            # ensure unique face
            new_enc = encs[0]
            for known in self.known_encodings:
                if face_recognition.compare_faces([known], new_enc, tolerance=0.5)[0]:
                    QMessageBox.warning(self, "Register", "Face already registered for another user")
                    return

            # save face image
            face_path = os.path.join("users", f"{user_id}_{name}.jpg")
            cv2.imwrite(face_path, frame)

            # append CSV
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
                QMessageBox.warning(self, "Register", "Email already exists in DB; registration aborted")
                return

            # reload
            self.load_users()
            QMessageBox.information(self, "Register", f"Registered {name} ({user_id}) successfully")
        except Exception as e:
            QMessageBox.critical(self, "Register Error", f"An error occurred:\n{e}\n{traceback.format_exc()}")

    # ---------------- Face verification ----------------
    def verify_face(self):
        user_id = self.input_id.text().strip()
        name = self.input_name.text().strip()
        if not user_id or not name:
            QMessageBox.warning(self, "Verify", "Enter User ID and Name")
            return

        # find matching registered index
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
        matched = face_recognition.compare_faces([self.known_encodings[idx]], encs[0], tolerance=0.5)[0]
        if not matched:
            QMessageBox.critical(self, "Verify", "Face does NOT match the provided ID and Name")
            return

        # success - save attendance (face verification moment)
        image_path = self._save_login_image(frame, user_id, name)
        self._save_attendance(user_id, name, image_path)

        # enable & autofill email
        email = self.known_emails[idx]
        self.verified_user_id = user_id
        self.verified_name = name
        self.verified_email = email

        self.label_email.setText(email)
        self.label_email.setEnabled(True)
        self.input_password.setEnabled(True)
        self.btn_auto_login.setEnabled(True)
        QMessageBox.information(self, "Verify", f"Face verified for {name}. Enter password and click Auto Login.")

    # ---------------- Playwright auto login ----------------
    def auto_login_playwright(self):
        if not self.verified_user_id:
            QMessageBox.warning(self, "Auto Login", "Face verification required first")
            return

        email = self.label_email.text().strip()
        password = self.input_password.text().strip()
        if not email or not password:
            QMessageBox.warning(self, "Auto Login", "Email or password missing")
            return

        # Use Playwright sync API
        try:
            with sync_playwright() as p:
                # launch chromium (show UI so user sees the login)
                browser = p.chromium.launch(headless=False, args=["--start-maximized"])
                context = browser.new_context()
                page = context.new_page()

                # Navigate
                page.goto(LOGIN_URL, wait_until="networkidle")

                # Fill selectors provided (per your snippet)
                # NOTE: user gave `input[type='email']` and `input[type='Password']` and button role "Sign In"
                # We'll attempt both provided selector AND fallback 'input[type="password"]' if not found.
                page.locator("input[type='email']").fill(email)

                # try primary 'Password' selector; fallback to lowercase 'password'
                try:
                    page.locator("input[type='Password']").fill(password)
                except Exception:
                    try:
                        page.locator("input[type='password']").fill(password)
                    except Exception:
                        # fallback: try input[name="password"]
                        try:
                            page.locator("input[name='password']").fill(password)
                        except Exception:
                            pass

                # Click Sign In (role-based as you provided)
                with page.expect_navigation(wait_until="networkidle", timeout=15000):
                    # using role locator (may raise if not found)
                    page.get_by_role("button", name="Sign In").click()

                # wait for dashboard URL pattern
                try:
                    page.wait_for_url(f"**{DASHBOARD_PART}", timeout=10000)
                    QMessageBox.information(self, "Auto Login", "Auto login succeeded — dashboard reached.")
                except PlaywrightTimeoutError:
                    # maybe still succeeded but different path; check current url
                    current = page.url
                    if DASHBOARD_PART in current:
                        QMessageBox.information(self, "Auto Login", "Auto login succeeded — dashboard reached.")
                    else:
                        QMessageBox.warning(self, "Auto Login", f"Login attempt finished but dashboard not reached.\nCurrent URL: {current}")

                # keep browser open for user (optionally close)
                # context.close(); browser.close()
        except Exception as e:
            QMessageBox.critical(self, "Playwright Error", f"Auto login failed:\n{e}\n{traceback.format_exc()}")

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
    window = FaceAutoLoginApp()
    window.show()
    sys.exit(app.exec_())
