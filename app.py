from collections import defaultdict
from io import BytesIO
from flask import Flask, request, render_template, send_file, session, redirect, url_for, jsonify
from pymongo import MongoClient
import pdfplumber
import os
import re
import datetime
from werkzeug.utils import secure_filename
from reportlab.lib.units import mm
from reportlab.lib.pagesizes import inch
from reportlab.lib.pagesizes import letter
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer, Image
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.enums import TA_LEFT, TA_CENTER, TA_RIGHT
from reportlab.platypus import PageBreak
from bson.objectid import ObjectId

app = Flask(__name__)
app.secret_key = "your_secret_key"

# MongoDB configuration
client = MongoClient('mongodb://localhost:27017/')
db = client['exam_management']
halls_collection = db['exam_halls']
students_collection = db['students']
seating_collection = db['seating_arrangements']

UPLOAD_FOLDER = "uploads"
if not os.path.exists(UPLOAD_FOLDER):
    os.makedirs(UPLOAD_FOLDER)

DEPARTMENT_SHORT_NAMES = {
    "Computer Science and Engineering": "B.E. CSE",
    "Electronics and Communication Engineering": "B.E. ECE",
    "Electrical and Electronics Engineering": "B.E. EEE",
    "Mechanical Engineering": "B.E. Mech",
    "Civil Engineering": "B.E. Civil",
    "Information Technology": "B.Tech IT",
    "Artificial Intelligence and Data Science": "B.Tech AIDS",
    "Computer Science and Engineering (AI & ML)": "B.E. CSE(AI&ML)"
}

USER_CREDENTIALS = {
    "admin": "1"
}

# ==================== HELPER FUNCTIONS ====================

def clean_exam_date(date_str):
    """Extract clean date like '01-Jun-2026' from any string"""
    if not date_str:
        return "Unknown"
    patterns = [
        r'(\d{1,2}-\w{3}-\d{4})',
        r'(\d{1,2}-\w{3}-\d{2})'
    ]
    for pattern in patterns:
        match = re.search(pattern, date_str)
        if match:
            date_part = match.group(1)
            if len(date_part.split('-')[-1]) == 2:
                parts = date_part.split('-')
                return f"{parts[0]}-{parts[1]}-20{parts[2]}"
            return date_part
    return date_str.strip()[:20] if date_str else "Unknown"

def clean_branch_name(branch_str):
    if not branch_str:
        return "Unknown"
    if "Session" in branch_str:
        branch_str = branch_str.split("Session")[0].strip()
    branch_str = branch_str.replace("FN", "").replace("AN", "").strip()
    branch_str = branch_str.rstrip(":-").strip()
    if "Computer Science and Engineering" in branch_str:
        branch_str = "B.E. Computer Science and Engineering"
    elif "Electronics and Communication Engineering" in branch_str:
        branch_str = "B.E. Electronics and Communication Engineering"
    elif "Mechanical Engineering" in branch_str:
        branch_str = "B.E. Mechanical Engineering"
    elif "Information Technology" in branch_str:
        branch_str = "B.Tech Information Technology"
    elif "Artificial Intelligence and Data Science" in branch_str:
        branch_str = "B.Tech Artificial Intelligence and Data Science"
    return branch_str if branch_str else "Unknown"

def clean_session(session_str, branch_str=None):
    if session_str:
        session_upper = session_str.upper()
        if "FN" in session_upper:
            return "FN"
        if "AN" in session_upper:
            return "AN"
    if branch_str:
        branch_upper = branch_str.upper()
        if "SESSION : FN" in branch_upper or "SESSION:FN" in branch_upper:
            return "FN"
        if "SESSION : AN" in branch_upper or "SESSION:AN" in branch_upper:
            return "AN"
    return "Unknown"

def clean_subject_name(subject_str):
    if not subject_str:
        return "Unknown"
    if "Branch" in subject_str:
        subject_str = subject_str.split("Branch")[0].strip()
    if "Session" in subject_str:
        subject_str = subject_str.split("Session")[0].strip()
    return subject_str

# ==================== ROUTES ====================

@app.route("/", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form["username"]
        password = request.form["password"]
        if username in USER_CREDENTIALS and USER_CREDENTIALS[username] == password:
            session["user"] = username
            return redirect(url_for("dashboard"))
        return render_template("login.html", error="Invalid Credentials. Try Again.")
    return render_template("login.html")

@app.route("/dashboard")
def dashboard():
    if "user" not in session:
        return redirect(url_for("login"))
    return render_template("dashboard.html")

@app.route("/logout")
def logout():
    session.pop("user", None)
    return redirect(url_for("login"))

# ==================== EXAM HALL ROUTES ====================

@app.route("/add_hall", methods=["POST"])
def add_hall():
    if "user" not in session:
        return jsonify({"status": "error", "message": "Unauthorized"}), 401
    
    data = request.get_json()
    if not data or not all(key in data for key in ['name', 'floor', 'rows', 'columns']):
        return jsonify({"status": "error", "message": "Missing required fields"}), 400
    
    try:
        existing_hall = halls_collection.find_one({"name": data['name']})
        if existing_hall:
            return jsonify({
                "status": "error",
                "message": f"Exam hall with name '{data['name']}' already exists"
            }), 400
        
        halls_collection.insert_one({
            "name": data['name'],
            "floor": data['floor'],
            "rows": int(data['rows']),
            "columns": int(data['columns'])
        })
        
        return jsonify({
            "status": "success",
            "message": "Exam hall added successfully"
        })
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500

@app.route("/get_halls", methods=["GET"])
def get_halls():
    if "user" not in session:
        return jsonify([])
    
    try:
        halls = list(halls_collection.find({}))
        for hall in halls:
            hall['_id'] = str(hall['_id'])
        return jsonify(halls)
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500

@app.route("/delete_hall/<hall_id>", methods=["DELETE"])
def delete_hall(hall_id):
    if "user" not in session:
        return jsonify({"status": "error", "message": "Unauthorized"}), 401
    
    try:
        result = halls_collection.delete_one({"_id": ObjectId(hall_id)})
        if result.deleted_count == 1:
            return jsonify({"status": "success", "message": "Hall deleted successfully"})
        return jsonify({"status": "error", "message": "Hall not found"}), 404
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500

# ==================== STUDENT ROUTES ====================

@app.route("/upload", methods=["POST"])
def upload_file():
    if "user" not in session:
        return redirect(url_for("login"))

    if "file" not in request.files:
        return jsonify({"status": "error", "message": "No file uploaded"})
    
    file = request.files["file"]
    if file.filename == "":
        return jsonify({"status": "error", "message": "No selected file"})
    
    try:
        filename = secure_filename(file.filename)
        file_path = os.path.join(UPLOAD_FOLDER, filename)
        file.save(file_path)

        register_numbers = []
        subjects = []
        branches = []
        sessions = []
        exam_dates = []
        exam_date = None
        subject = None
        branch = None
        session_value = None

        with pdfplumber.open(file_path) as pdf: 
            for page in pdf.pages:
                text = page.extract_text()
                if text:
                    lines = text.split("\n")

                    if exam_date is None:
                        for line in lines:
                            if "Date of Examination" in line:
                                exam_date = clean_exam_date(line.split(":")[-1].strip())
                                break  

                    for line in lines:
                        if "Subject Code/Name" in line:
                            subject = clean_subject_name(line.split(":", 1)[-1].strip())
                        if "Branch Code/Name" in line:
                            branch = clean_branch_name(line.split(":", 1)[-1].split("Session")[0].strip())
                        if "Session" in line:
                            session_value = clean_session(line.split(":")[-1].strip())

                    for line in lines:
                        parts = line.split()
                        if len(parts) > 1 and parts[0].isdigit():
                            register_no = parts[1]
                            register_numbers.append(register_no)
                            subjects.append(subject)
                            branches.append(branch)
                            sessions.append(session_value)
                            exam_dates.append(exam_date)

        for i in range(len(register_numbers)):
            student = {
                "register_number": register_numbers[i],
                "subject_name": subjects[i] if subjects[i] else "Unknown",
                "branch_name": branches[i] if branches[i] else "Unknown",
                "session": sessions[i] if sessions[i] else "Unknown",
                "exam_date": exam_dates[i] if exam_dates[i] else "Unknown",
                "date_added": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            }
            students_collection.insert_one(student)

        return jsonify({"status": "success", "message": "PDF processed successfully", "exam_date": exam_date})
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500

@app.route("/get_student_data")
def get_student_data():
    if "user" not in session:
        return jsonify([])
    students = list(students_collection.find({}, {'_id': 0}))
    return jsonify(students)

@app.route("/get_exam_dates", methods=["GET"])
def get_exam_dates():
    if "user" not in session:
        return jsonify({"status": "error", "message": "Unauthorized"}), 401
    try:
        dates = students_collection.distinct("exam_date")
        dates = [d for d in dates if d and d != "Unknown"]
        return jsonify({"status": "success", "dates": dates})
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500

@app.route("/get_students_by_date/<date>", methods=["GET"])
def get_students_by_date(date):
    if "user" not in session:
        return jsonify({"status": "error", "message": "Unauthorized"}), 401
    try:
        students = list(students_collection.find({"exam_date": date}, {'_id': 0}))
        return jsonify({"status": "success", "students": students})
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500

@app.route("/get_all_student_uploads", methods=["GET"])
def get_all_student_uploads():
    if "user" not in session:
        return jsonify({"status": "error", "message": "Unauthorized"}), 401
    
    try:
        pipeline = [
            {"$match": {"exam_date": {"$nin": [None, "", "Unknown"]}}},
            {"$group": {"_id": "$exam_date", "student_count": {"$sum": 1}}},
            {"$sort": {"_id": 1}}
        ]
        
        uploads = list(students_collection.aggregate(pipeline))
        formatted_uploads = [{
            "exam_date": upload["_id"],
            "student_count": upload["student_count"]
        } for upload in uploads if upload["_id"]]
        
        return jsonify({"status": "success", "uploads": formatted_uploads})
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500

@app.route("/delete_student_upload/<exam_date>", methods=["DELETE"])
def delete_student_upload(exam_date):
    if "user" not in session:
        return jsonify({"status": "error", "message": "Unauthorized"}), 401
    
    try:
        result = students_collection.delete_many({"exam_date": exam_date})
        return jsonify({
            "status": "success",
            "message": f"Deleted {result.deleted_count} student records for exam date {exam_date}",
            "deleted_count": result.deleted_count
        })
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500

# ==================== SEATING ARRANGEMENT ROUTES ====================

@app.route("/get_seating_data", methods=["GET"])
def get_seating_data():
    if "user" not in session:
        return jsonify([])
    try:
        arrangements = list(seating_collection.find({}, {'_id': 0}))
        return jsonify(arrangements)
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500

@app.route("/save_seating", methods=["POST"])
def save_seating():
    if "user" not in session:
        return redirect(url_for("login"))

    data = request.get_json()
    if not data:
        return jsonify({"status": "error", "message": "No data provided"}), 400
    
    try:
        seating_collection.delete_many({})
        for arrangement in data:
            if 'exam_date' not in arrangement or not arrangement['exam_date']:
                arrangement['exam_date'] = "Unknown"
        seating_collection.insert_many(data)
        return jsonify({"status": "success", "message": "Seating arrangements saved"})
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500

@app.route("/download_seating/<int:arrangement_index>")
def download_seating(arrangement_index):
    if "user" not in session:
        return redirect(url_for("login"))

    exam_period = request.args.get("period", "NOV/DEC")
    exam_year = request.args.get("year", "2025")
    exam_text = f"{exam_period} {exam_year}"

    try:
        all_arrangements = list(seating_collection.find({}, {'_id': 0}))
        if arrangement_index >= len(all_arrangements):
            return "Invalid arrangement index", 400
        arrangement = all_arrangements[arrangement_index]

        pdf_filename = f"{arrangement['hallName']}_seating_arrangement.pdf"
        pdf_path = os.path.join(UPLOAD_FOLDER, pdf_filename)
        doc = SimpleDocTemplate(pdf_path, pagesize=letter)
        elements = []
        styles = getSampleStyleSheet()
        
        left_style = ParagraphStyle(
            name='Left',
            parent=styles['Normal'],
            alignment=TA_LEFT,
            spaceAfter=6,
            fontSize=10,
            fontName='Helvetica'
        )

        logo_path = "static/logo.png"
        if os.path.exists(logo_path):
            header_table_data = [
                [
                    Image(logo_path, width=0.75*inch, height=0.90*inch),
                    Paragraph(f"ANNA UNIVERSITY CHENNAI, {exam_text}", 
                            ParagraphStyle(
                                name='HeaderText',
                                parent=styles['Normal'],
                                alignment=TA_LEFT,
                                spaceAfter=6,
                                fontSize=12,
                                fontName='Helvetica-Bold',
                                leftIndent=12
                            ))
                ]
            ]
        
            logo_col_width = 1*inch + 12
            text_col_width = doc.width - logo_col_width
        
            header_table = Table(header_table_data, colWidths=[logo_col_width, text_col_width])
            header_table.setStyle(TableStyle([
                ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
                ('ALIGN', (0,0), (-1,-1), 'LEFT'),
                ('BOTTOMPADDING', (0,0), (-1,-1), 6),
                ('LEFTPADDING', (0,0), (-1,-1), 0),
            ]))
        
            elements.append(header_table)

        elements.append(Paragraph("<b>SEATING ARRANGEMENT</b>", 
                        ParagraphStyle(
                            name='TitleStyle',
                            parent=styles['Normal'],
                            alignment=TA_CENTER,
                            spaceAfter=6,
                            fontSize=14,
                            fontName='Helvetica-Bold'
                        )))

        elements.append(Paragraph(f"<b>{arrangement['hallName']}</b>", 
                        ParagraphStyle(
                            name='HallNameStyle',
                            parent=styles['Normal'],
                            alignment=TA_CENTER,
                            spaceAfter=12,
                            fontSize=12,
                            fontName='Helvetica-Bold'
                        )))

        elements.append(Paragraph("Centre : 9513 - Jayaraj Annapackiam C.S.I. College of Engineering", left_style))
        elements.append(Spacer(1, 12))
        elements.append(Paragraph(f"<b>Date: {arrangement.get('exam_date', '19.12.2024')}</b>", left_style))
        elements.append(Paragraph(f"<b>Session : {arrangement.get('session', 'Fore noon')}</b>", left_style))
        elements.append(Spacer(1, 12))

        table_data = []
        rows = arrangement['rows']
        cols = arrangement['columns']
        
        student_style = ParagraphStyle(
            name='StudentStyle',
            parent=styles['Normal'],
            alignment=TA_CENTER,
            fontSize=8,
            fontName='Helvetica',
            leading=10,
            spaceBefore=2,
            spaceAfter=2
        )
        
        for row in range(rows):
            row_letter = chr(65 + row)
            row_data = [Paragraph(f"<b>Row {row_letter}</b>", student_style)]
            
            for col in range(cols):
                seat_index = row * cols + col
                student = arrangement['students'][seat_index]
                seat_id = f"{row_letter}{col+1}"
                
                if student:
                    cell_value = Paragraph(
                        f"<b>{seat_id}</b><br/>{student['regNo'].replace(' ', '&nbsp;')}", 
                        student_style
                    )
                else:
                    cell_value = Paragraph(f"<b>{seat_id}</b><br/>-", student_style)
                    
                row_data.append(cell_value)
            
            table_data.append(row_data)
        
        first_col_width = 0.8 * inch
        other_col_width = (doc.width - first_col_width) / cols
        
        table = Table(
            table_data, 
            colWidths=[first_col_width] + [other_col_width] * cols,
            rowHeights=[0.4 * inch] * rows
        )
        
        style = TableStyle([
            ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('GRID', (0, 0), (-1, -1), 0.5, colors.black),
            ('FONTNAME', (0, 0), (0, -1), 'Helvetica-Bold'),
            ('FONTSIZE', (0, 0), (-1, -1), 8),
            ('LEADING', (0, 0), (-1, -1), 10),
            ('TOPPADDING', (0, 0), (-1, -1), 2),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 2),
        ])
        table.setStyle(style)
        
        elements.append(table)
        
        dept_counts = {
            'CSE': 0,
            'ECE': 0,
            'MECH': 0,
            'IT': 0,
            'AIDS': 0,
            'M.E. CSE': 0,
            'M.B.A.': 0
        }
        total = 0
        
        for student in arrangement['students']:
            if student:
                total += 1
                reg_no = student['regNo']
                if len(reg_no) >= 9:
                    dept_code = reg_no[6:9]
                    
                    if dept_code == '104':
                        dept_counts['CSE'] += 1
                    elif dept_code == '106':
                        dept_counts['ECE'] += 1
                    elif dept_code == '114':
                        dept_counts['MECH'] += 1
                    elif dept_code == '205':
                        dept_counts['IT'] += 1
                    elif dept_code == '243':
                        dept_counts['AIDS'] += 1
                    elif dept_code == '405':
                        dept_counts['M.E. CSE'] += 1
                    elif dept_code == '631':
                        dept_counts['M.B.A.'] += 1
        
        elements.append(Spacer(1, 12))
        
        for dept, count in dept_counts.items():
            if count > 0:
                elements.append(Paragraph(f"<b>{dept} : {count}</b>", left_style))
        
        elements.append(Paragraph(f"<b>Total: {total}</b>", left_style))
        elements.append(Spacer(1, 100))
        
        signature_table = Table([
            [
                Paragraph("<b>Signature of</b><br/>Hall Superintendent", left_style),
                Paragraph("<b>Signature of</b><br/>Chief Superintendent <br/>with College seal", left_style)
            ]
        ], colWidths=[doc.width/2, doc.width/2])
        signature_table.setStyle(TableStyle([
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('ALIGN', (0, 0), (0, 0), 'LEFT'),
            ('ALIGN', (1, 0), (1, 0), 'RIGHT'),
        ]))
        
        elements.append(signature_table)
        
        doc.build(elements)
        return send_file(pdf_path, as_attachment=True)
    except Exception as e:
        return f"Error retrieving arrangement: {str(e)}", 500

@app.route("/download_session_arrangements", methods=["GET"])
def download_session_arrangements():
    if "user" not in session:
        return redirect(url_for("login"))

    exam_period = request.args.get("period", "NOV/DEC")
    exam_year = request.args.get("year", "2025")
    exam_text = f"{exam_period} {exam_year}"

    indices = request.args.get("indices", "").split(",")
    try:
        indices = [int(i) for i in indices if i.isdigit()]
    except ValueError:
        return "Invalid indices", 400
    
    try:
        all_arrangements = list(seating_collection.find({}, {'_id': 0}))
        arrangements = []
        for idx in indices:
            if idx < len(all_arrangements):
                arrangements.append(all_arrangements[idx])
    except Exception as e:
        return f"Error retrieving arrangements: {str(e)}", 500
    
    if not arrangements:
        return "No valid arrangements found", 404

    pdf_filename = f"seating_{arrangements[0].get('exam_date', '19.12.2024')}.pdf"
    pdf_path = os.path.join(UPLOAD_FOLDER, pdf_filename)
    
    doc = SimpleDocTemplate(pdf_path, pagesize=letter)
    elements = []
    styles = getSampleStyleSheet()
    
    left_style = ParagraphStyle(
        name='Left',
        parent=styles['Normal'],
        alignment=TA_LEFT,
        spaceAfter=6,
        fontSize=10,
        fontName='Helvetica'
    )

    for idx, arrangement in enumerate(arrangements):
        logo_path = "static/logo.png"
        if os.path.exists(logo_path):
            header_table_data = [
                [
                    Image(logo_path, width=0.75*inch, height=0.90*inch),
                    Paragraph(f"ANNA UNIVERSITY CHENNAI, {exam_text}", 
                            ParagraphStyle(
                                name='HeaderText',
                                parent=styles['Normal'],
                                alignment=TA_LEFT,
                                spaceAfter=6,
                                fontSize=12,
                                fontName='Helvetica-Bold',
                                leftIndent=12
                            ))
                ]
            ]
        
            logo_col_width = 1*inch + 12
            text_col_width = doc.width - logo_col_width
        
            header_table = Table(header_table_data, colWidths=[logo_col_width, text_col_width])
            header_table.setStyle(TableStyle([
                ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
                ('ALIGN', (0,0), (-1,-1), 'LEFT'),
                ('BOTTOMPADDING', (0,0), (-1,-1), 6),
                ('LEFTPADDING', (0,0), (-1,-1), 0),
            ]))
        
            elements.append(header_table)

        elements.append(Paragraph("<b>SEATING ARRANGEMENT</b>", 
                        ParagraphStyle(
                            name='TitleStyle',
                            parent=styles['Normal'],
                            alignment=TA_CENTER,
                            spaceAfter=6,
                            fontSize=14,
                            fontName='Helvetica-Bold'
                        )))

        elements.append(Paragraph(f"<b>{arrangement['hallName']}</b>", 
                        ParagraphStyle(
                            name='HallNameStyle',
                            parent=styles['Normal'],
                            alignment=TA_CENTER,
                            spaceAfter=12,
                            fontSize=12,
                            fontName='Helvetica-Bold'
                        )))

        elements.append(Paragraph("Centre : 9513 - Jayaraj Annapackiam C.S.I. College of Engineering", left_style))
        elements.append(Spacer(1, 12))
        elements.append(Paragraph(f"<b>Date: {arrangement.get('exam_date', '19.12.2024')}</b>", left_style))
        elements.append(Paragraph(f"<b>Session : {arrangement.get('session', 'Fore noon')}</b>", left_style))
        elements.append(Spacer(1, 12))

        table_data = []
        rows = arrangement['rows']
        cols = arrangement['columns']
        
        student_style = ParagraphStyle(
            name='StudentStyle',
            parent=styles['Normal'],
            alignment=TA_CENTER,
            fontSize=8,
            fontName='Helvetica',
            leading=10,
            spaceBefore=2,
            spaceAfter=2
        )
        
        for row in range(rows):
            row_letter = chr(65 + row)
            row_data = [Paragraph(f"<b>Row {row_letter}</b>", student_style)]
            
            for col in range(cols):
                seat_index = row * cols + col
                student = arrangement['students'][seat_index]
                seat_id = f"{row_letter}{col+1}"
                
                if student:
                    cell_value = Paragraph(
                        f"<b>{seat_id}</b><br/>{student['regNo'].replace(' ', '&nbsp;')}", 
                        student_style
                    )
                else:
                    cell_value = Paragraph(f"<b>{seat_id}</b><br/>-", student_style)
                    
                row_data.append(cell_value)
            
            table_data.append(row_data)
        
        first_col_width = 0.8 * inch
        other_col_width = (doc.width - first_col_width) / cols
        
        table = Table(
            table_data, 
            colWidths=[first_col_width] + [other_col_width] * cols,
            rowHeights=[0.4 * inch] * rows
        )
        
        style = TableStyle([
            ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('GRID', (0, 0), (-1, -1), 0.5, colors.black),
            ('FONTNAME', (0, 0), (0, -1), 'Helvetica-Bold'),
            ('FONTSIZE', (0, 0), (-1, -1), 8),
            ('LEADING', (0, 0), (-1, -1), 10),
            ('TOPPADDING', (0, 0), (-1, -1), 2),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 2),
        ])
        table.setStyle(style)
        
        elements.append(table)
        
        dept_counts = {
            'CSE': 0,
            'ECE': 0,
            'MECH': 0,
            'IT': 0,
            'AIDS': 0,
            'M.E. CSE': 0,
            'M.B.A.': 0
        }
        total = 0
        
        for student in arrangement['students']:
            if student:
                total += 1
                reg_no = student['regNo']
                if len(reg_no) >= 9:
                    dept_code = reg_no[6:9]
                    
                    if dept_code == '104':
                        dept_counts['CSE'] += 1
                    elif dept_code == '106':
                        dept_counts['ECE'] += 1
                    elif dept_code == '114':
                        dept_counts['MECH'] += 1
                    elif dept_code == '205':
                        dept_counts['IT'] += 1
                    elif dept_code == '243':
                        dept_counts['AIDS'] += 1
                    elif dept_code == '405':
                        dept_counts['M.E. CSE'] += 1
                    elif dept_code == '631':
                        dept_counts['M.B.A.'] += 1
        
        elements.append(Spacer(1, 12))
        
        for dept, count in dept_counts.items():
            if count > 0:
                elements.append(Paragraph(f"<b>{dept} : {count}</b>", left_style))
        
        elements.append(Paragraph(f"<b>Total: {total}</b>", left_style))
        elements.append(Spacer(1, 100))
        
        signature_table = Table([
            [
                Paragraph("<b>Signature of</b><br/>Hall Superintendent", left_style),
                Paragraph("<b>Signature of</b><br/>Chief Superintendent <br/>with College seal", left_style)
            ]
        ], colWidths=[doc.width/2, doc.width/2])
        signature_table.setStyle(TableStyle([
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('ALIGN', (0, 0), (0, 0), 'LEFT'),
            ('ALIGN', (1, 0), (1, 0), 'RIGHT'),
        ]))
        
        elements.append(signature_table)
        
        if idx != len(arrangements) - 1:
            elements.append(PageBreak())
    
    doc.build(elements)
    return send_file(pdf_path, as_attachment=True)

@app.route("/delete_seating_arrangement", methods=["DELETE"])
def delete_seating_arrangement():
    if "user" not in session:
        return jsonify({"status": "error", "message": "Unauthorized"}), 401
    
    try:
        hall_name = request.args.get("hall_name", "")
        exam_date = request.args.get("exam_date", "")
        session_val = request.args.get("session", "")
        
        if not hall_name:
            return jsonify({"status": "error", "message": "Hall name required"}), 400
        
        query = {"hallName": hall_name}
        if exam_date:
            query["exam_date"] = exam_date
        if session_val:
            query["session"] = session_val
        
        result = seating_collection.delete_many(query)
        
        if result.deleted_count > 0:
            return jsonify({
                "status": "success",
                "message": f"Deleted {result.deleted_count} arrangement(s)",
                "deleted_count": result.deleted_count
            })
        return jsonify({"status": "error", "message": "No arrangements found"}), 404
            
    except Exception as e:
        return jsonify({
            "status": "error",
            "message": f"Server error: {str(e)}"
        }), 500

# ==================== PDF GENERATION ROUTES ====================

@app.route("/generate-invigilation-pdf", methods=["POST"])
def generate_invigilators_sheet():
    try:
        data = request.get_json()
        exam_period = data.get('period', 'NOV/DEC')
        exam_year = data.get('year', '2025')
        exam_text = f"{exam_period} {exam_year}"

        exam_date = data.get('exam_date')
        session = data.get('session')
        if not exam_date or not session:
            return jsonify({"success": False, "message": "Exam date and session are required"}), 400
        
        arrangements = list(seating_collection.find({
            "exam_date": exam_date,
            "session": session
        }))
        
        if not arrangements:
            return jsonify({"success": False, "message": "No seating arrangements found for this date and session"}), 404
        
        invigilation_data = []
        
        for hall in arrangements:
            hall_name = hall['hallName']
            for student in hall.get('students', []):
                if student:
                    reg_no = student['regNo']
                    dept_code = reg_no[6:9] if len(reg_no) >= 9 else '000'
                    
                    if dept_code == '104':
                        department_code = "B.E. CSE"
                    elif dept_code == '106':
                        department_code = "B.E. ECE"
                    elif dept_code == '114':
                        department_code = "B.E. MECH"
                    elif dept_code == '205':
                        department_code = "B.Tech. IT"
                    elif dept_code == '243':
                        department_code = "B.Tech. AIDS"
                    elif dept_code == '405':
                        department_code = "M.E. CSE"
                    elif dept_code == '631':
                        department_code = "M.B.A."
                    else:
                        department_code = "B.E. UNKNOWN"
                    
                    student_details = students_collection.find_one({"register_number": student['regNo']})
                    subject_name = student_details.get('subject_name', '') if student_details else ''
                    subject_code = subject_name.split()[0] if subject_name else ''
                    
                    invigilation_data.append({
                        "hall": hall_name,
                        "reg_no": student['regNo'],
                        "department": department_code,
                        "subject": subject_code,
                        "date": exam_date,
                        "session": session
                    })

        grouped = defaultdict(list)
        for item in invigilation_data:
            key = (item["hall"], item["department"], item["subject"])
            grouped[key].append(item["reg_no"])
        
        buffer = BytesIO()
        doc = SimpleDocTemplate(buffer, pagesize=letter, 
                              leftMargin=15*mm, rightMargin=15*mm,
                              topMargin=15*mm, bottomMargin=15*mm)
        styles = getSampleStyleSheet()
        elements = []
        
        logo_path = os.path.join(app.static_folder, 'logo.png')
        if os.path.exists(logo_path):
            logo = Image(logo_path, width=0.75*inch, height=0.90*inch)
            logo.hAlign = 'LEFT'
        else:
            logo = Paragraph("", styles["Normal"])

        title_style = ParagraphStyle(
            name="TitleCenter", 
            alignment=1, 
            fontSize=14, 
            fontName="Helvetica-Bold"
        )
        subtitle_style = ParagraphStyle(
            name="Subtitle", 
            fontSize=10, 
            alignment=1
        )
        subtitle_style_left = ParagraphStyle(
            name="SubtitleLeft", 
            fontSize=8, 
            alignment=TA_LEFT
        )
        right_style = ParagraphStyle(
            name="Right", 
            fontSize=10, 
            alignment=TA_RIGHT
        )

        elements.append(Table(
            [[logo, Paragraph(f"<b>ANNA UNIVERSITY CHENNAI, {exam_text}</b>", title_style)]],
            colWidths=[0.8 * inch, doc.width - 0.8 * inch],
            style=TableStyle([
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0)
            ])
        ))

        elements.append(Paragraph(
            "<b>Examination Invigilation Scheme / Hall Allocation to Candidates</b>", 
            subtitle_style
        ))
        elements.append(Spacer(1, 8))

        header_row = [
            Paragraph("<b>Centre:</b> 9513 - Jayaraj Annapackiam C.S.I. College of Engineering", subtitle_style_left),
            Paragraph(f"<b>Date:</b> {exam_date}<br/><b>Session:</b> {session}", right_style)
        ]

        elements.append(Table(
            [header_row], 
            colWidths=[doc.width / 2, doc.width / 2], 
            style=TableStyle([
                ("ALIGN", (0, 0), (0, 0), "LEFT"),
                ("ALIGN", (1, 0), (1, 0), "RIGHT"),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ])
        ))

        elements.append(Spacer(1, 12))

        header_style = ParagraphStyle(
            name="HeaderStyle", 
            textColor=colors.black, 
            fontSize=8, 
            alignment=1, 
            fontName="Helvetica-Bold"
        )

        table_data = [[
            Paragraph("Hall No", header_style),
            Paragraph("Degree-Branch", header_style),
            Paragraph("Subject Code", header_style),
            Paragraph("Count", header_style),
            Paragraph("Total", header_style),
            Paragraph("Name of the Hall Superintendent", header_style),
            Paragraph("Sign.", header_style)
        ]]

        hall_grouped = defaultdict(list)
        for (hall, dept, subject), regs in grouped.items():
            hall_grouped[hall].append((dept, subject, sorted(regs)))

        style_commands = [
            ('BACKGROUND', (0,0), (-1,0), colors.HexColor("#f0f0f0")),
            ('TEXTCOLOR', (0,0), (-1,0), colors.whitesmoke),
            ('ALIGN', (0,0), (-1,-1), 'CENTER'),
            ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
            ('FONTNAME', (0,0), (-1,0), 'Helvetica-Bold'),
            ('FONTSIZE', (0,0), (-1,-1), 8),
            ('GRID', (0,0), (-1,-1), 0.25, colors.grey),
            ('BOTTOMPADDING', (0,0), (-1,-1), 3),
            ('TOPPADDING', (0,0), (-1,-1), 3),
            ('LEFTPADDING', (0,0), (-1,-1), 3),
            ('RIGHTPADDING', (0,0), (-1,-1), 3),
        ]

        row_idx = 1

        for hall, entries in hall_grouped.items():
            start_row = row_idx
            total_per_hall = sum(len(regs) for _, _, regs in entries)

            for i, (dept, subject, regs_sorted) in enumerate(entries):
                count = len(regs_sorted)
                
                table_data.append([
                    Paragraph(hall, styles["Normal"]) if i == 0 else "",
                    Paragraph(dept, styles["Normal"]),
                    Paragraph(subject, styles["Normal"]),
                    Paragraph(str(count), styles["Normal"]),
                    Paragraph(str(total_per_hall) if i == 0 else "", styles["Normal"]),
                    "" if i == 0 else "",
                    "" if i == 0 else ""
                ])
                row_idx += 1

            style_commands.extend([
                ("SPAN", (0, start_row), (0, row_idx - 1)),
                ("SPAN", (4, start_row), (4, row_idx - 1)),
                ("SPAN", (5, start_row), (5, row_idx - 1)),
                ("SPAN", (6, start_row), (6, row_idx - 1))
            ])

        grand_total = sum(len(regs) for regs in grouped.values())
        table_data.append([
            Paragraph("Grand Total", styles["Normal"]),
            "",
            "",
            "",
            Paragraph(str(grand_total), styles["Normal"]),
            "",
            ""
        ])
        style_commands.extend([
            ("BACKGROUND", (0, row_idx), (3, row_idx), colors.HexColor("#f0f0f0")),
            ("BACKGROUND", (4, row_idx), (-1, row_idx), colors.HexColor("#f0f0f0")),
            ("FONTNAME", (0, row_idx), (-1, row_idx), "Helvetica-Bold"),
            ("ALIGN", (4, row_idx), (4, row_idx), "RIGHT"),
            ("SPAN", (0, row_idx), (3, row_idx))
        ])

        table = Table(
            table_data, 
            colWidths=[20*mm, 35*mm, 25*mm, 15*mm, 15*mm, 35*mm, 35*mm]
        )
        table.setStyle(TableStyle(style_commands))
        elements.append(table)

        elements.append(Spacer(1, 70))
        elements.append(Paragraph(
            "<b>Signature of Chief Superintendent</b>", 
            ParagraphStyle(name="Sign", alignment=2, fontSize=10)
        ))

        doc.build(elements)
        buffer.seek(0)
        return send_file(
            buffer,
            as_attachment=True,
            download_name=f"Invigilators_Sheet_{exam_date.replace('/', '-')}_{session}.pdf",
            mimetype='application/pdf'
        )
    except Exception as e:
        app.logger.error(f"Error generating invigilators sheet: {str(e)}")
        return jsonify({
            "success": False,
            "message": f"Error generating PDF: {str(e)}"
        }), 500

@app.route("/generate-main-sheet", methods=["POST"])
def generate_main_sheet():
    try:
        data = request.get_json()
        exam_period = data.get('period', 'NOV/DEC')
        exam_year = data.get('year', '2025')
        exam_text = f"{exam_period} {exam_year}"

        exam_date = data.get('exam_date')
        session = data.get('session')
        if not exam_date or not session:
            return jsonify({"success": False, "message": "Exam date and session are required"}), 400
        
        arrangements = list(seating_collection.find({
            "exam_date": exam_date,
            "session": session
        }))
        
        if not arrangements:
            return jsonify({"success": False, "message": "No seating arrangements found for this date and session"}), 404

        students = list(students_collection.find({
            "exam_date": exam_date,
            "session": session
        }))

        hall_groups = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
        
        for arrangement in arrangements:
            hall_name = arrangement['hallName']
            for student in arrangement.get('students', []):
                if student:
                    student_info = next((s for s in students if s['register_number'] == student['regNo']), None)
                    if student_info:
                        reg_no = student_info['register_number']
                        dept_code = reg_no[6:9] if len(reg_no) >= 9 else '000'
                        
                        if dept_code == '104':
                            department_code = "B.E. CSE"
                        elif dept_code == '106':
                            department_code = "B.E. ECE"
                        elif dept_code == '114':
                            department_code = "B.E. MECH"
                        elif dept_code == '205':
                            department_code = "B.Tech. IT"
                        elif dept_code == '243':
                            department_code = "B.Tech. AIDS"
                        elif dept_code == '405':
                            department_code = "M.E. CSE"
                        elif dept_code == '631':
                            department_code = "M.B.A."
                        else:
                            department_code = "B.E. UNKNOWN"
                            
                        subject = student_info['subject_name'].split()[0] if student_info.get('subject_name') else ''
                        hall_groups[hall_name][department_code][subject].append(reg_no)

        buffer = BytesIO()
        doc = SimpleDocTemplate(buffer, pagesize=letter, 
                              leftMargin=15*mm, rightMargin=15*mm,
                              topMargin=15*mm, bottomMargin=15*mm)
        styles = getSampleStyleSheet()
        elements = []
        
        logo_path = os.path.join(app.static_folder, 'logo.png')
        if os.path.exists(logo_path):
            logo = Image(logo_path, width=0.75*inch, height=0.90*inch)
            logo.hAlign = 'LEFT'
        else:
            logo = Paragraph("", styles["Normal"])

        title_style = ParagraphStyle(
            name="TitleCenter", 
            alignment=1, 
            fontSize=14, 
            fontName="Helvetica-Bold"
        )
        subtitle_style = ParagraphStyle(
            name="Subtitle", 
            fontSize=10, 
            alignment=1
        )
        subtitle_style_left = ParagraphStyle(
            name="SubtitleLeft", 
            fontSize=8, 
            alignment=TA_LEFT
        )
        right_style = ParagraphStyle(
            name="Right", 
            fontSize=10, 
            alignment=TA_RIGHT
        )

        elements.append(Table(
            [[logo, Paragraph(f"<b>ANNA UNIVERSITY CHENNAI, {exam_text}</b>", title_style)]],
            colWidths=[0.8 * inch, doc.width - 0.8 * inch],
            style=TableStyle([
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0)
            ])
        ))

        elements.append(Paragraph(
            "<b>Hall Allocation to Candidates</b>", 
            subtitle_style
        ))
        elements.append(Spacer(1, 8))

        header_row = [
            Paragraph("<b>Centre:</b> 9513 - Jayaraj Annapackiam C.S.I. College of Engineering", subtitle_style_left),
            Paragraph(f"<b>Date:</b> {exam_date}<br/><b>Session:</b> {session}", right_style)
        ]

        elements.append(Table(
            [header_row], 
            colWidths=[doc.width / 2, doc.width / 2], 
            style=TableStyle([
                ("ALIGN", (0, 0), (0, 0), "LEFT"),
                ("ALIGN", (1, 0), (1, 0), "RIGHT"),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ])
        ))

        elements.append(Spacer(1, 12))

        header_style = ParagraphStyle(
            name="HeaderStyle", 
            textColor=colors.black, 
            fontSize=8, 
            alignment=1, 
            fontName="Helvetica-Bold"
        )

        table_data = [[
            Paragraph("Hall No", header_style),
            Paragraph("Degree-Branch", header_style),
            Paragraph("Subject Code", header_style),
            Paragraph("Register No. of the Candidates", header_style),
            Paragraph("Total", header_style),
            Paragraph("Hall Total", header_style)
        ]]

        style_commands = [
            ('BACKGROUND', (0,0), (-1,0), colors.HexColor("#f0f0f0")),
            ('TEXTCOLOR', (0,0), (-1,0), colors.whitesmoke),
            ('ALIGN', (0,0), (-1,-1), 'CENTER'),
            ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
            ('FONTNAME', (0,0), (-1,0), 'Helvetica-Bold'),
            ('FONTSIZE', (0,0), (-1,-1), 8),
            ('GRID', (0,0), (-1,-1), 0.25, colors.grey),
            ('BOTTOMPADDING', (0,0), (-1,-1), 3),
            ('TOPPADDING', (0,0), (-1,-1), 3),
            ('LEFTPADDING', (0,0), (-1,-1), 3),
            ('RIGHTPADDING', (0,0), (-1,-1), 3),
        ]

        row_idx = 1
        grand_total = 0

        for hall, depts in hall_groups.items():
            start_row = row_idx
            hall_total = sum(len(regs) for subjs in depts.values() for regs in subjs.values())
            
            for dept, subjs in depts.items():
                for subject, regs in subjs.items():
                    regs_sorted = sorted(regs, key=lambda x: int(x) if x.isdigit() else x)
                    count = len(regs_sorted)
                    
                    if regs_sorted:
                        formatted_regs = [regs_sorted[0]]
                        base = regs_sorted[0][:-3] if len(regs_sorted[0]) > 3 else ""
                        for reg in regs_sorted[1:]:
                            if base and reg.startswith(base):
                                formatted_regs.append(reg[-3:])
                            else:
                                formatted_regs.append(reg)
                        reg_nos_str = ", ".join(formatted_regs)
                    else:
                        reg_nos_str = ""
                    
                    table_data.append([
                        Paragraph(hall, styles["Normal"]) if row_idx == start_row else "",
                        Paragraph(dept, styles["Normal"]),
                        Paragraph(subject, styles["Normal"]),
                        Paragraph(reg_nos_str, styles["Normal"]),
                        Paragraph(str(count), styles["Normal"]),
                        Paragraph(str(hall_total) if row_idx == start_row else "", styles["Normal"])
                    ])
                    row_idx += 1

            style_commands.extend([
                ("SPAN", (0, start_row), (0, row_idx - 1)),
                ("SPAN", (5, start_row), (5, row_idx - 1))
            ])

            grand_total += hall_total

        table_data.append([
            Paragraph("Total", styles["Normal"]),
            "",
            "",
            "",
            "",
            Paragraph(str(grand_total), styles["Normal"])
        ])
        style_commands.extend([
            ("BACKGROUND", (0, row_idx), (3, row_idx), colors.HexColor("#f0f0f0")),
            ("BACKGROUND", (5, row_idx), (5, row_idx), colors.HexColor("#f0f0f0")),
            ("FONTNAME", (0, row_idx), (-1, row_idx), "Helvetica-Bold"),
            ("SPAN", (0, row_idx), (4, row_idx))
        ])

        table = Table(
            table_data, 
            colWidths=[20*mm, 35*mm, 25*mm, 70*mm, 15*mm, 15*mm]
        )
        table.setStyle(TableStyle(style_commands))
        elements.append(table)

        elements.append(Spacer(1, 70))
        elements.append(Paragraph(
            "<b>Signature of Chief Superintendent</b>", 
            ParagraphStyle(name="Sign", alignment=2, fontSize=10)
        ))

        doc.build(elements)
        buffer.seek(0)
        return send_file(
            buffer,
            as_attachment=True,
            download_name=f"Main_Sheet_{exam_date.replace('/', '-')}_{session}.pdf",
            mimetype='application/pdf'
        )
    except Exception as e:
        app.logger.error(f"Error generating main sheet: {str(e)}")
        return jsonify({
            "success": False,
            "message": f"Error generating PDF: {str(e)}"
        }), 500

@app.route('/generate_department_main', methods=['POST'])
def generate_department_main():
    try:
        data = request.get_json()
        exam_period = data.get('period', 'NOV/DEC')
        exam_year = data.get('year', '2025')
        exam_text = f"{exam_period} {exam_year}"

        exam_date = data.get('exam_date')
        session = data.get('session')
        if not exam_date or not session:
            return jsonify({"success": False, "message": "Exam date and session are required"}), 400
        
        arrangements = list(seating_collection.find({
            "exam_date": exam_date,
            "session": session
        }))
        
        if not arrangements:
            return jsonify({"success": False, "message": "No seating arrangements found for this date and session"}), 404

        students = list(students_collection.find({
            "exam_date": exam_date,
            "session": session
        }))

        department_data = defaultdict(lambda: defaultdict(list))
        
        for arrangement in arrangements:
            hall_name = arrangement['hallName']
            hall_floor = arrangement.get('floor', 'N/A')
            for student in arrangement.get('students', []):
                if student:
                    student_info = next((s for s in students if s['register_number'] == student['regNo']), None)
                    if student_info:
                        reg_no = student_info['register_number']
                        dept_code = reg_no[6:9] if len(reg_no) >= 9 else '000'
                        
                        if dept_code == '104':
                            department_name = "B.E. CSE"
                        elif dept_code == '106':
                            department_name = "B.E. ECE"
                        elif dept_code == '114':
                            department_name = "B.E. Mech"
                        elif dept_code == '205':
                            department_name = "B.Tech IT"
                        elif dept_code == '243':
                            department_name = "B.Tech AIDS"
                        elif dept_code == '405':
                            department_name = "M.E. CSE"
                        elif dept_code == '631':
                            department_name = "M.B.A."
                        else:
                            department_name = "B.E. UNKNOWN"
                            
                        department_data[department_name][hall_name].append({
                            'reg_no': reg_no,
                            'floor': hall_floor
                        })

        buffer = BytesIO()
        doc = SimpleDocTemplate(buffer, pagesize=letter, 
                              leftMargin=15*mm, rightMargin=15*mm,
                              topMargin=15*mm, bottomMargin=15*mm)
        styles = getSampleStyleSheet()
        elements = []
        
        title_style = ParagraphStyle(
            name="TitleCenter", 
            alignment=1, 
            fontSize=14, 
            fontName="Helvetica-Bold"
        )
        subtitle_style = ParagraphStyle(
            name="Subtitle", 
            fontSize=10, 
            alignment=1
        )
        table_header_style = ParagraphStyle(
            name="TableHeader", 
            fontSize=10, 
            alignment=TA_CENTER,
            fontName="Helvetica-Bold",
            textColor=colors.black
        )
        cell_style = ParagraphStyle(
            name="Cell", 
            fontSize=9, 
            alignment=TA_LEFT
        )
        
        for dept, halls in department_data.items():
            logo_path = os.path.join(app.static_folder, 'logo.png')
            if os.path.exists(logo_path):
                logo = Image(logo_path, width=0.75*inch, height=0.90*inch)
                logo.hAlign = 'LEFT'
                elements.append(Table(
                    [[logo, Paragraph(f"<b>ANNA UNIVERSITY CHENNAI, {exam_text}</b>", title_style)]],
                    colWidths=[0.8 * inch, doc.width - 0.8 * inch],
                    style=TableStyle([
                        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                        ("LEFTPADDING", (0, 0), (-1, -1), 0),
                        ("RIGHTPADDING", (0, 0), (-1, -1), 0)
                    ])
                ))
            else:
                elements.append(Paragraph(f"<b>ANNA UNIVERSITY CHENNAI, {exam_text}</b>", title_style))

            elements.append(Paragraph(
                f"<b>SEATING ARRANGEMENT DETAILS ON {exam_date} ({session})</b>", 
                subtitle_style
            ))
            
            elements.append(Spacer(1, 24))

            table_data = [
                [
                    Paragraph("Dept", table_header_style),
                    Paragraph("Register No. of the Candidates", table_header_style),
                    Paragraph("Hall No", table_header_style),
                    Paragraph("Floor", table_header_style)
                ]
            ]
            
            for hall_name, students_list in halls.items():
                hall_floor = students_list[0]['floor'] if students_list else 'N/A'
                reg_nos_sorted = sorted([s['reg_no'] for s in students_list])
                
                formatted_regs = []
                if reg_nos_sorted:
                    base = reg_nos_sorted[0][:-3] if len(reg_nos_sorted[0]) > 3 else ""
                    formatted_regs.append(reg_nos_sorted[0])
                    for reg in reg_nos_sorted[1:]:
                        if base and reg.startswith(base):
                            formatted_regs.append(reg[-3:])
                        else:
                            formatted_regs.append(reg)
                
                table_data.append([
                    Paragraph(dept, styles["Normal"]),
                    Paragraph(", ".join(formatted_regs), cell_style),
                    Paragraph(hall_name, cell_style),
                    Paragraph(hall_floor, cell_style)
                ])
            
            table = Table(
                table_data, 
                colWidths=[25*mm, 110*mm, 25*mm, 20*mm],
                repeatRows=1
            )
            
            table_style = TableStyle([
                ('TEXTCOLOR', (0,0), (-1,0), colors.white),
                ('ALIGN', (0,0), (-1,-1), 'LEFT'),
                ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
                ('FONTNAME', (0,0), (-1,0), 'Helvetica-Bold'),
                ('FONTSIZE', (0,0), (-1,-1), 9),
                ('BOTTOMPADDING', (0,0), (-1,0), 6),
                ('GRID', (0,0), (-1,-1), 0.25, colors.black),
                ('FONTNAME', (0,-1), (-1,-1), 'Helvetica-Bold'),
            ])
            
            table.setStyle(table_style)
            elements.append(table)
            
            elements.append(Spacer(1, 70))
            elements.append(Paragraph(
                "<b>Signature of Chief Superintendent</b>", 
                ParagraphStyle(name="Sign", alignment=2, fontSize=10)
            ))
            
            if dept != list(department_data.keys())[-1]:
                elements.append(PageBreak())
        
        doc.build(elements)
        buffer.seek(0)
        
        return send_file(
            buffer,
            as_attachment=True,
            download_name=f"DepartmentMain_{exam_date.replace('/', '-')}_{session}.pdf",
            mimetype='application/pdf'
        )
        
    except Exception as e:
        app.logger.error(f"Error generating department main PDF: {str(e)}")
        return jsonify({
            "success": False,
            "message": f"Error generating PDF: {str(e)}"
        }), 500

if __name__ == "__main__":
    app.run(debug=True)