import sys
import cv2
import face_recognition
import os
from datetime import datetime
import pytz

from PyQt5.QtWidgets import QApplication, QWidget, QLabel, QPushButton, QVBoxLayout, QMessageBox
from PyQt5.QtGui import QImage, QPixmap
from PyQt5.QtCore import QTimer


class FaceLogin(QWidget):
    def __init__(self):
        super().__init__()

        self.setWindowTitle("Face Login")
        self.setGeometry(300, 200, 500, 500)

        self.video_label = QLabel(self)

        self.btn_login = QPushButton("Start Face Login")
        self.btn_login.clicked.connect(self.check_login)

        layout = QVBoxLayout(self)
        layout.addWidget(self.video_label)
        layout.addWidget(self.btn_login)

        # Load known face
        self.known_image = face_recognition.load_image_file("tamim.jpg")
        self.known_encoding = face_recognition.face_encodings(self.known_image)[0]

        self.cap = cv2.VideoCapture(0)

        # Timer for video streaming
        self.timer = QTimer()
        self.timer.timeout.connect(self.update_frame)
        self.timer.start(20)

        # Create login folder
        if not os.path.exists("logins"):
            os.makedirs("logins")

    def update_frame(self):
        ret, frame = self.cap.read()
        if not ret:
            return

        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        h, w, ch = rgb.shape
        img = QImage(rgb.data, w, h, ch * w, QImage.Format_RGB888)
        self.video_label.setPixmap(QPixmap.fromImage(img))

    def save_picture(self, frame):
        # Timezone (Bangladesh)
        tz = pytz.timezone("Asia/Dhaka")
        timestamp = datetime.now(tz).strftime("%Y-%m-%d_%H-%M-%S")

        filename = f"logins/login_{timestamp}.jpg"
        cv2.imwrite(filename, frame)
        print("Saved:", filename)

    def check_login(self):
        ret, frame = self.cap.read()
        if not ret:
            return

        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        encodings = face_recognition.face_encodings(rgb)

        if not encodings:
            QMessageBox.warning(self, "Error", "No face detected!")
            return

        match = face_recognition.compare_faces([self.known_encoding], encodings[0])[0]

        if match:
            self.save_picture(frame)
            QMessageBox.information(self, "Success", "Login Successful! Welcome Tamim")
        else:
            QMessageBox.critical(self, "Failed", "Face Not Recognized")

    def closeEvent(self, event):
        self.cap.release()
        event.accept()


if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = FaceLogin()
    window.show()
    sys.exit(app.exec_())
