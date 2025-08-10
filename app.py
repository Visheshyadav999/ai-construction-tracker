import os
import sqlite3
from datetime import datetime
from flask import Flask, request, render_template
import google.generativeai as genai
from dotenv import load_dotenv

# ---------------------- CONFIG ---------------------- #
load_dotenv()
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")

app = Flask(__name__)
BASE_UPLOAD_FOLDER = "static/uploads"
app.config["UPLOAD_FOLDER"] = BASE_UPLOAD_FOLDER

genai.configure(api_key=GEMINI_API_KEY)
model = genai.GenerativeModel("gemini-1.5-flash")

DB_FILE = "projects.db"

# ---------------------- DB INIT ---------------------- #
def init_db():
    with sqlite3.connect(DB_FILE) as conn:
        c = conn.cursor()
        c.execute("""
            CREATE TABLE IF NOT EXISTS projects (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT UNIQUE NOT NULL,
                created_at TEXT NOT NULL
            )
        """)
        c.execute("""
            CREATE TABLE IF NOT EXISTS images (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                project_id INTEGER,
                image_path TEXT NOT NULL,
                uploaded_at TEXT NOT NULL,
                FOREIGN KEY (project_id) REFERENCES projects(id)
            )
        """)
        c.execute("""
            CREATE TABLE IF NOT EXISTS reports (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                project_id INTEGER,
                report_text TEXT NOT NULL,
                analysed_at TEXT NOT NULL,
                FOREIGN KEY (project_id) REFERENCES projects(id)
            )
        """)
        conn.commit()

def get_or_create_project(project_name):
    with sqlite3.connect(DB_FILE) as conn:
        c = conn.cursor()
        c.execute("SELECT id FROM projects WHERE name=?", (project_name,))
        row = c.fetchone()
        if row:
            return row[0]
        c.execute("INSERT INTO projects (name, created_at) VALUES (?, ?)",
                  (project_name, datetime.now().isoformat()))
        conn.commit()
        return c.lastrowid

def save_image(project_id, image_path):
    with sqlite3.connect(DB_FILE) as conn:
        c = conn.cursor()
        c.execute("INSERT INTO images (project_id, image_path, uploaded_at) VALUES (?, ?, ?)",
                  (project_id, image_path, datetime.now().isoformat()))
        conn.commit()

def get_images_for_project(project_id):
    with sqlite3.connect(DB_FILE) as conn:
        c = conn.cursor()
        c.execute("SELECT image_path FROM images WHERE project_id=? ORDER BY uploaded_at ASC", (project_id,))
        return [row[0] for row in c.fetchall()]

def save_report(project_id, report_text):
    with sqlite3.connect(DB_FILE) as conn:
        c = conn.cursor()
        c.execute("INSERT INTO reports (project_id, report_text, analysed_at) VALUES (?, ?, ?)",
                  (project_id, report_text, datetime.now().isoformat()))
        conn.commit()

# ---------------------- AI ANALYSIS ---------------------- #
def get_progress_report_multi(image_paths, current_image_path=None):
    if not image_paths:
        return None

    if current_image_path:
        filtered_images = [p for p in image_paths if os.path.basename(p) != os.path.basename(current_image_path)]
        selected_images = filtered_images[-3:] + [current_image_path]
    else:
        selected_images = image_paths

    prompt = """
    You are an AI construction progress analyzer.
    Analyze the images chronologically, describe visible changes,
    estimate current progress %, and compare with past state.
    Be concise but informative.
    """

    gemini_inputs = [prompt]
    for img_path in selected_images:
        with open(img_path, "rb") as f:
            image_data = f.read()
        gemini_inputs.append({"mime_type": "image/jpeg", "data": image_data})

    response = model.generate_content(gemini_inputs)
    return response.text

# ---------------------- ROUTES ---------------------- #
@app.route("/", methods=["GET", "POST"])
def index():
    if request.method == "POST":
        action = request.form.get("action")
        project_name = request.form.get("project_name", "").strip()
        if not project_name:
            return "Project name is required"

        # Ensure DB entry exists
        project_id = get_or_create_project(project_name)

        if action == "upload":
            if "image" not in request.files:
                return "No image uploaded"
            file = request.files["image"]
            if file.filename == "":
                return "No file selected"

            # Save file to folder
            project_folder = os.path.join(app.config["UPLOAD_FOLDER"], project_name)
            os.makedirs(project_folder, exist_ok=True)
            image_path = os.path.join(project_folder, file.filename)
            file.save(image_path)

            # Save in DB
            save_image(project_id, image_path)

            # Get report with last 3 + current
            image_paths = get_images_for_project(project_id)
            report = get_progress_report_multi(image_paths, current_image_path=image_path)
            save_report(project_id, report)

            return render_template("result.html", report=report, img=file.filename, project=project_name)

        elif action == "analyze":
            image_paths = get_images_for_project(project_id)
            if not image_paths:
                return render_template("result.html", report="No images found for this project.", img=None, project=project_name)

            report = get_progress_report_multi(image_paths)
            save_report(project_id, report)
            return render_template("result.html", report=report, img=None, project=project_name)

    return render_template("index.html")

# ---------------------- MAIN ---------------------- #
if __name__ == "__main__":
    init_db()
    app.run(debug=True)
