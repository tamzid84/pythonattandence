import cv2
import os
import numpy as np
from insightface.app import FaceAnalysis

KNOWN_FACE_DIR = "known_faces"

# Prepare face model
app = FaceAnalysis(name="buffalo_l")
app.prepare(ctx_id=0)


def load_known_faces():
    encodings = []
    names = []

    for person in os.listdir(KNOWN_FACE_DIR):
        person_dir = os.path.join(KNOWN_FACE_DIR, person)
        if not os.path.isdir(person_dir):
            continue

        for img_file in os.listdir(person_dir):
            path = os.path.join(person_dir, img_file)
            img = cv2.imread(path)
            faces = app.get(img)

            if faces:
                encodings.append(faces[0].embedding)
                names.append(person)

    return encodings, names


def match_face(embedding, encodings, names, threshold=25):
    if len(encodings) == 0:
        return None

    distances = [np.linalg.norm(embedding - k) for k in encodings]
    idx = np.argmin(distances)

    if distances[idx] < threshold:
        return names[idx]

    return None


def start_login():
    known_encodings, known_names = load_known_faces()
    cam = cv2.VideoCapture(0)

    gui_available = True

    # Check if GUI is supported
    try:
        cv2.namedWindow("Test")
        cv2.destroyWindow("Test")
    except:
        gui_available = False
        print("⚠️ OpenCV GUI not available. Running in SAFE MODE.")

    while True:
        ret, frame = cam.read()
        if not ret:
            print("Camera read error!")
            break

        faces = app.get(frame)

        user = None
        if faces:
            embedding = faces[0].embedding
            user = match_face(embedding, known_encodings, known_names)

            if user:
                print("LOGIN SUCCESS:", user)
                break
            else:
                print("Unknown face detected")

        if gui_available:
            try:
                cv2.imshow("Login", frame)

                if cv2.waitKey(1) & 0xFF == ord('q'):
                    break

            except:
                gui_available = False
                print("⚠️ GUI crashed — switching to SAFE MODE (no window).")

    cam.release()

    # Safe destroy
    if gui_available:
        try:
            cv2.destroyAllWindows()
        except:
            pass


if __name__ == "__main__":
    start_login()
