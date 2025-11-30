#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import sys
import os
import csv
import sqlite3
import cv2
import traceback
from datetime import datetime, timezone, timedelta

import face_recognition

from PyQt5.QtWidgets import (
    QApplication, QWidget, QLabel, QPushButton, QVBoxLayout, QHBoxLayout,
    QLineEdit, QMessageBox, QInputDialog, QFrame, QFileDialog, QSizePolicy
)
from PyQt5.QtGui import QImage, QPixmap, QFont
from PyQt5.QtCore import QTimer

# Playwright synchronous API
from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeoutError

# ---------------- CONFIG ----------------
LOGIN_URL = "https://mtpos.innonest.net/login-page"
DASHBOARD_URL = "https://mtpos.innonest.net/dashboard-page"
CUSTOMER_PAGE_URL = "https://mtpos.innonest.net/customer-page"
CUSTOMER_CREATE_URL = "https://mtpos.innonest.net/customer-save-page?id=0"

TZ = timezone(timedelta(hours=6))  # Asia/Dhaka

# Default CSV for customers (can be changed in UI)
DEFAULT_CUSTOMER_CSV = "customers.csv"

# ---------------- UI STYLE ----------------
APP_STYLE = """
QWidget { background: qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 #eef2f7, stop:1 #dfe9f3); font-family: "Segoe UI", Roboto, Arial; }
QLabel#title { font-size: 18px; font-weight: 700; color: #1f2d3d; margin-bottom: 8px; }
QFrame#video_frame { border-radius: 10px; background: #ffffff; border: 1px solid #d1dbe8; padding: 6px; }
QLineEdit { border: 1px solid #bfcbd8; border-radius: 8px; padding: 6px; background: white; }
QPushButton { background-color: #2b8cff; color: white; border-radius: 8px; padding: 8px 12px; font-weight:600; }
QPushButton:hover { background-color: #1670ff; }
QPushButton:disabled { background-color: #9fc3ff; color: #eaf2ff; }
"""

# ---------------- Helpers ----------------
def ensure_paths():
    for d in ("logins", "csv", "users"):
        os.makedirs(d, exist_ok=True)

def now_bd():
    return datetime.now(TZ)

# ---------------- Main Application ----------------
class FaceAutoCreateApp(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Face → Auto Login → Create Customers")
        self.setGeometry(140, 60, 920, 720)
        self.setStyleSheet(APP_STYLE)

        # resources
        ensure_paths()
        self.cap = cv2.VideoCapture(0, cv2.CAP_DSHOW) if os.name == "nt" else cv2.VideoCapture(0)

        # sqlite
        self.conn = sqlite3.connect("attendance.db")
        self.cursor = self.conn.cursor()
        self._create_tables()

        # user data
        self.known_encodings = []
        self.known_ids = []
        self.known_names = []
        self.known_emails = []
        self.known_passwords = []
        self.load_users()  # loads csv/users.csv and encodings

        # verification state
        self.verified_user_id = None
        self.verified_name = None
        self.verified_email = None

        # ui
        self._build_ui()

        # camera timer
        self.timer = QTimer()
        self.timer.timeout.connect(self._update_frame)
        self.timer.start(30)

    # ---------------- UI ----------------
    def _build_ui(self):
        title = QLabel("Face → Auto Login → Create Customers")
        title.setObjectName("title")
        title.setFont(QFont("Segoe UI", 16, QFont.Bold))

        # video frame in a QFrame
        video_frame = QFrame()
        video_frame.setObjectName("video_frame")
        self.video_label = QLabel()
        self.video_label.setFixedSize(700, 525)
        self.video_label.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        vf_layout = QVBoxLayout(video_frame)
        vf_layout.addWidget(self.video_label)

        # inputs and buttons
        self.input_id = QLineEdit(); self.input_id.setPlaceholderText("User ID")
        self.input_name = QLineEdit(); self.input_name.setPlaceholderText("Name")

        self.btn_verify = QPushButton("Verify Face (ID + Name)")
        self.btn_verify.clicked.connect(self.verify_face)

        self.btn_register = QPushButton("Register New User (Capture Face)")
        self.btn_register.clicked.connect(self.register_user)

        self.label_email = QLineEdit(); self.label_email.setPlaceholderText("Email (autofill after verify)"); self.label_email.setEnabled(False)
        self.input_password = QLineEdit(); self.input_password.setPlaceholderText("Password"); self.input_password.setEchoMode(QLineEdit.Password); self.input_password.setEnabled(False)

        self.btn_login_create = QPushButton("Login & Create Customers")
        self.btn_login_create.setEnabled(False)
        self.btn_login_create.clicked.connect(self.login_then_create_customers)

        self.btn_choose_csv = QPushButton("Choose Customers CSV")
        self.btn_choose_csv.clicked.connect(self.choose_customers_csv)

        self.csv_label = QLineEdit(DEFAULT_CUSTOMER_CSV)
        self.csv_label.setReadOnly(True)

        # right column layout
        right = QVBoxLayout()
        right.addWidget(QLabel("Enter ID and Name for Face Verification:"))
        right.addWidget(self.input_id)
        right.addWidget(self.input_name)
        right.addWidget(self.btn_verify)
        right.addSpacing(8)
        right.addWidget(self.btn_register)
        right.addSpacing(14)
        right.addWidget(QLabel("Email (autofill):"))
        right.addWidget(self.label_email)
        right.addWidget(QLabel("Password:"))
        right.addWidget(self.input_password)
        right.addWidget(self.btn_login_create)
        right.addSpacing(14)
        right.addWidget(self.btn_choose_csv)
        right.addWidget(QLabel("Selected CSV:"))
        right.addWidget(self.csv_label)
        right.addStretch()

        # main layout
        main = QHBoxLayout()
        left_col = QVBoxLayout()
        left_col.addWidget(title)
        left_col.addWidget(video_frame)
        left_col.addStretch()
        main.addLayout(left_col, 2)
        main.addLayout(right, 1)
        self.setLayout(main)

    # ---------------- Database ----------------
    def _create_tables(self):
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

    # ---------------- Load users (CSV) ----------------
    def load_users(self):
        self.known_encodings.clear()
        self.known_ids.clear()
        self.known_names.clear()
        self.known_emails.clear()
        self.known_passwords.clear()

        csv_file = os.path.join("csv", "users.csv")
        if not os.path.exists(csv_file):
            with open(csv_file, "w", newline="") as f:
                writer = csv.writer(f)
                writer.writerow(["ID", "Name", "Email", "Password", "FaceImage"])
            return

        with open(csv_file, "r", newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                fpath = row.get("FaceImage", "")
                if fpath and os.path.exists(fpath):
                    try:
                        img = face_recognition.load_image_file(fpath)
                        encs = face_recognition.face_encodings(img)
                        if encs:
                            self.known_encodings.append(encs[0])
                            self.known_ids.append(row.get("ID", ""))
                            self.known_names.append(row.get("Name", ""))
                            self.known_emails.append(row.get("Email", ""))
                            self.known_passwords.append(row.get("Password", ""))
                    except Exception:
                        # skip problematic files but continue loading others
                        continue

    # ---------------- Camera preview ----------------
    def _update_frame(self):
        ret, frame = self.cap.read()
        if not ret:
            return
        try:
            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            h, w, ch = rgb.shape
            qimg = QImage(rgb.data, w, h, ch * w, QImage.Format_RGB888)
            pix = QPixmap.fromImage(qimg).scaled(self.video_label.size())
            self.video_label.setPixmap(pix)
        except Exception:
            # ignore occasional camera conversion errors
            pass

    # ---------------- Register user (capture face) ----------------
    def register_user(self):
        try:
            uid, ok = QInputDialog.getText(self, "Register", "User ID:")
            if not ok or not uid.strip():
                return
            name, ok = QInputDialog.getText(self, "Register", "Name:")
            if not ok or not name.strip():
                return
            email, ok = QInputDialog.getText(self, "Register", "Email:")
            if not ok or not email.strip():
                return
            password, ok = QInputDialog.getText(self, "Register", "Password:")
            if not ok:
                return

            # duplicate checks
            if uid in self.known_ids:
                QMessageBox.warning(self, "Register", "User ID already exists.")
                return
            if name in self.known_names:
                QMessageBox.warning(self, "Register", "Name already exists.")
                return
            if email in self.known_emails:
                QMessageBox.warning(self, "Register", "Email already registered.")
                return

            ret, frame = self.cap.read()
            if not ret:
                QMessageBox.warning(self, "Register", "Camera not available.")
                return

            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            encs = face_recognition.face_encodings(rgb)
            if not encs:
                QMessageBox.warning(self, "Register", "No face detected. Try again.")
                return

            # unique-face check
            new_enc = encs[0]
            for known in self.known_encodings:
                if face_recognition.compare_faces([known], new_enc, tolerance=0.5)[0]:
                    QMessageBox.warning(self, "Register", "This face is already registered for another user.")
                    return

            # save face image
            face_path = os.path.join("users", f"{uid}_{name}.jpg")
            cv2.imwrite(face_path, frame)

            # append to CSV users.csv
            csv_file = os.path.join("csv", "users.csv")
            with open(csv_file, "a", newline="", encoding="utf-8") as f:
                writer = csv.writer(f)
                writer.writerow([uid, name, email, password, face_path])

            # reload users
            self.load_users()
            QMessageBox.information(self, "Register", f"User {name} ({uid}) registered.")
        except Exception as e:
            QMessageBox.critical(self, "Register Error", f"{e}\n{traceback.format_exc()}")

    # ---------------- Face verification (ID + Name) ----------------
    def verify_face(self):
        uid = self.input_id.text().strip()
        name = self.input_name.text().strip()
        if not uid or not name:
            QMessageBox.warning(self, "Verify", "Enter User ID and Name.")
            return
        if uid not in self.known_ids:
            QMessageBox.warning(self, "Verify", "User ID not found.")
            return

        idx = self.known_ids.index(uid)
        if self.known_names[idx] != name:
            QMessageBox.warning(self, "Verify", "Name does not match the stored name for this ID.")
            return

        ret, frame = self.cap.read()
        if not ret:
            QMessageBox.warning(self, "Verify", "Camera not available.")
            return

        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        encs = face_recognition.face_encodings(rgb)
        if not encs:
            QMessageBox.warning(self, "Verify", "No face detected. Try again.")
            return

        match = face_recognition.compare_faces([self.known_encodings[idx]], encs[0], tolerance=0.5)[0]
        if not match:
            QMessageBox.critical(self, "Verify", "Face does NOT match the provided ID and Name.")
            return

        # success: save attendance (face moment)
        image_path = self._save_login_image(frame, uid, name)
        self._save_attendance(uid, name, image_path)

        # prepare for auto login
        self.verified_user_id = uid
        self.verified_name = name
        self.verified_email = self.known_emails[idx]

        self.label_email.setText(self.verified_email)
        self.label_email.setEnabled(True)
        self.input_password.setEnabled(True)
        self.btn_login_create.setEnabled(True)

        QMessageBox.information(self, "Verified", f"Face verified for {name}. Enter password and click login+create.")

    # ---------------- choose CSV ----------------
    def choose_customers_csv(self):
        fname, _ = QFileDialog.getOpenFileName(self, "Select customers CSV", ".", "CSV Files (*.csv);;All Files (*)")
        if fname:
            self.csv_label.setText(fname)

    # ---------------- Playwright: login and create customers ----------------
    def login_then_create_customers(self):
        # alias
        csv_path = self.csv_label.text().strip() or DEFAULT_CUSTOMER_CSV

        if not os.path.exists(csv_path):
            QMessageBox.critical(self, "CSV Error", f"Customers CSV not found:\n{csv_path}")
            return
        if not self.verified_user_id:
            QMessageBox.warning(self, "Login", "Face verification required first.")
            return

        email = self.label_email.text().strip()
        password = self.input_password.text().strip()
        if not email or not password:
            QMessageBox.warning(self, "Login", "Email or password missing.")
            return

        # run playwright
        try:
            with sync_playwright() as p:
                browser = p.chromium.launch(headless=False)
                context = browser.new_context()
                page = context.new_page()

                # 1) Login
                page.goto(LOGIN_URL, wait_until="networkidle")
                # fill selectors - robust attempts
                page.locator("input[type='email']").fill(email)
                # try Password selector with fallback
                try:
                    page.locator("input[type='Password']").fill(password)
                except Exception:
                    try:
                        page.locator("input[type='password']").fill(password)
                    except Exception:
                        try:
                            page.locator("input[name='password']").fill(password)
                        except Exception:
                            pass

                # click sign in and wait for navigation
                with page.expect_navigation(wait_until="networkidle", timeout=20000):
                    page.get_by_role("button", name="Sign In").click()

                # wait for dashboard using pattern (not relative navigation)
                page.wait_for_url("**/dashboard-page", timeout=20000)

                # 2) Go to customer page (absolute)
                page.goto(CUSTOMER_PAGE_URL, wait_until="networkidle")

                # 3) Read CSV and create each customer
                with open(csv_path, newline='', encoding='utf-8') as cf:
                    reader = csv.DictReader(cf)
                    for row in reader:
                        cname = row.get("customerName") or row.get("name") or row.get("customer_name")
                        cemail = row.get("customerEmail") or row.get("email") or row.get("customer_email")
                        cmobile = row.get("customerMobile") or row.get("mobile") or row.get("customer_mobile")

                        if not cname:
                            continue  # skip invalid row

                        # open create page (absolute URL)
                        page.goto(CUSTOMER_CREATE_URL, wait_until="networkidle")

                        # fill known fields
                        try:
                            page.locator("#name").fill(str(cname))
                            page.locator("#email").fill(str(cemail or ""))
                            page.locator("#mobile").fill(str(cmobile or ""))
                        except Exception:
                            # If selector not present, skip or try basic input filling
                            pass

                        # submit
                        try:
                            page.locator("button[type='submit']").click()
                        except Exception:
                            # fallback: try clicking button with role or text
                            try:
                                page.get_by_role("button", name="Save").click(timeout=3000)
                            except Exception:
                                pass

                        # small wait for server process
                        page.wait_for_timeout(1200)

                # 4) Return to dashboard (absolute)
                page.goto(DASHBOARD_URL, wait_until="networkidle")

                QMessageBox.information(self, "Done", "Customers created and returned to dashboard.")
                # keep browser open for user to inspect - do not close automatically
        except PlaywrightTimeoutError as te:
            QMessageBox.critical(self, "Playwright Timeout", str(te))
        except Exception as e:
            QMessageBox.critical(self, "Error", f"{e}\n{traceback.format_exc()}")

    # ---------------- Save attendance & images ----------------
    def _save_login_image(self, frame, user_id, name):
        now = now_bd()
        date = now.strftime("%Y-%m-%d")
        ts = now.strftime("%Y-%m-%d_%H-%M-%S")
        folder = os.path.join("logins", date)
        os.makedirs(folder, exist_ok=True)
        filename = os.path.join(folder, f"{user_id}_{name}_{ts}.jpg")
        cv2.imwrite(filename, frame)
        return filename

    def _save_attendance(self, user_id, name, image_path):
        now = now_bd()
        date = now.strftime("%Y-%m-%d")
        t = now.strftime("%H:%M:%S")

        # sqlite
        self.cursor.execute(
            "INSERT INTO attendance(user_id, name, date, time, image_path) VALUES (?, ?, ?, ?, ?)",
            (user_id, name, date, t, image_path)
        )
        self.conn.commit()

        # csv per day
        csvf = os.path.join("csv", f"attendance_{date}.csv")
        file_exists = os.path.exists(csvf)
        with open(csvf, "a", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            if not file_exists:
                writer.writerow(["ID", "Name", "Date", "Time", "ImagePath"])
            writer.writerow([user_id, name, date, t, image_path])

    # ---------------- Cleanup ----------------
    def closeEvent(self, ev):
        try:
            if self.cap and self.cap.isOpened():
                self.cap.release()
        except Exception:
            pass
        try:
            if self.conn:
                self.conn.close()
        except Exception:
            pass
        ev.accept()

# ---------------- Entry point ----------------
def main():
    app = QApplication(sys.argv)
    win = FaceAutoCreateApp()
    win.show()
    sys.exit(app.exec_())

if __name__ == "__main__":
    main()
