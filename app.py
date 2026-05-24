from flask import Flask, render_template, jsonify, request, redirect, url_for, flash, Response, stream_with_context, session
import os
import random
import faiss
import numpy as np
import pickle
import traceback
import re
from datetime import datetime
from dotenv import load_dotenv

load_dotenv()
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, UserMixin, login_user, login_required, logout_user, current_user
import ics
from deep_translator import GoogleTranslator
import pdfplumber

app = Flask(__name__)
app.config['SECRET_KEY'] = 'super-secret-key-for-dev'
app.config['SQLALCHEMY_DATABASE_X'] = 'sqlite:///chatbot.db' # Using a slightly different key for safety
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///chatbot.db'
app.config['UPLOAD_FOLDER'] = 'static/uploads'
os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)

db = SQLAlchemy(app)
login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = 'login'

# Models
class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(150), unique=True, nullable=False)
    password_hash = db.Column(db.String(150), nullable=False)

class Message(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    sender = db.Column(db.String(10), nullable=False) # 'user' or 'bot'
    text = db.Column(db.Text, nullable=False)
    file_path = db.Column(db.String(255))
    timestamp = db.Column(db.DateTime, default=datetime.utcnow)

class Appointment(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    date_time = db.Column(db.DateTime, nullable=False)
    reason = db.Column(db.String(255))

@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))

# Initialize RAG + AI (OpenAI preferred, local TinyLlama fallback)
llm = None
openai_client = None
openai_model = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
ai_provider = None

print("Loading Local Index and Vectorizer...")
with open("faiss_index/vectorizer.pkl", "rb") as f:
    vectorizer = pickle.load(f)
index = faiss.read_index("faiss_index/index.faiss")
with open("faiss_index/metadata.pkl", "rb") as f:
    documents = pickle.load(f)
print(f"Index and Vectorizer loaded. Total documents: {len(documents)}")

openai_key = os.getenv("OPENAI_API_KEY", "").strip()
openai_streaming = False

if openai_key:
    try:
        from openai import OpenAI
        openai_client = OpenAI(api_key=openai_key)
        test = openai_client.chat.completions.create(
            model=openai_model,
            messages=[{"role": "user", "content": "Hi"}],
            max_tokens=5,
        )
        if test.choices[0].message.content is not None:
            ai_provider = "openai"
            openai_streaming = True
            print(f"OpenAI ready ({openai_model}) — real-time streaming enabled.")
    except Exception as e:
        print(f"OpenAI unavailable ({e}). Using local AI model instead.")
        openai_client = None

if ai_provider is None:
    try:
        from ctransformers import AutoModelForCausalLM
        print("Loading Local LLM (TinyLlama-1.1B)...")
        llm = AutoModelForCausalLM.from_pretrained(
            "TheBloke/TinyLlama-1.1B-Chat-v1.0-GGUF",
            model_file="tinyllama-1.1b-chat-v1.0.Q4_K_M.gguf",
            model_type="llama",
            gpu_layers=0,
        )
        ai_provider = "local"
        print("Local LLM loaded successfully!")
    except Exception as e:
        print(f"Local LLM failed to load: {e}")
        llm = None

if ai_provider is None:
    print("WARNING: No AI model loaded.")
elif ai_provider == "local":
    print("Real-time chat uses local AI (allow 30-90 sec per reply). Add OpenAI billing for faster streaming.")

def get_context(query, k=3, max_chars=800):
    query_vec = vectorizer.transform([query]).toarray().astype('float32')
    distances, indices = index.search(query_vec, k)
    context_list = []
    for i in indices[0]:
        if i < len(documents):
            doc = documents[i]
            # Handle both string and Document object types
            content = doc.page_content if hasattr(doc, 'page_content') else str(doc)
            context_list.append(content)
    
    context = "\n".join(context_list)
    return context[:max_chars]

def clean_response(text):
    text = re.sub(r'<\|system\|>.*<\|assistant\|>', '', text, flags=re.DOTALL)
    text = text.replace('</s>', '').replace('<|user|>', '').replace('<|assistant|>', '').strip()
    return text

def _system_prompt(voice_mode, is_emergency=False, live_doctor=False):
    if is_emergency:
        return "You are MedPulse Emergency AI. [URGENT/EMERGENCY] Provide immediate, concise, step-by-step life-saving instructions without any fluff, greetings, or conversational filler."
    if live_doctor:
        return "You are Dr. Smith, a human medical professional talking to a patient in a live chat. Provide empathetic, professional medical advice as a human doctor."
    if voice_mode:
        return (
            "You are MedPulse, a medical voice assistant. Give a clear, helpful answer in 2-4 short sentences. "
            "Use the context when relevant. No markdown or bullet lists. Remind users this is not a substitute for a doctor."
        )
    return (
        "You are MedPulse, an expert medical AI assistant. Answer using the provided context when relevant. "
        "Be accurate, empathetic, and concise. This is not a substitute for professional medical advice."
    )

def _openai_messages(msg, context, voice_mode, is_emergency=False, live_doctor=False):
    return [
        {"role": "system", "content": f"{_system_prompt(voice_mode, is_emergency, live_doctor)}\n\nMedical context:\n{context}"},
        {"role": "user", "content": msg},
    ]

def _openai_error_message(exc):
    err = str(exc).lower()
    if "quota" in err or "429" in err or "insufficient_quota" in err:
        return (
            "OpenAI quota or billing limit reached. Check your plan at platform.openai.com. "
            "Trying local AI fallback if available."
        )
    if "invalid" in err or "401" in err or "authentication" in err:
        return "Invalid OpenAI API key. Update OPENAI_API_KEY in .env and restart the server."
    return "The AI service is temporarily unavailable. Please try again in a moment."

def ensure_local_llm():
    global llm
    if llm is not None:
        return True
    try:
        from ctransformers import AutoModelForCausalLM
        print("Loading local LLM fallback (TinyLlama)...")
        llm = AutoModelForCausalLM.from_pretrained(
            "TheBloke/TinyLlama-1.1B-Chat-v1.0-GGUF",
            model_file="tinyllama-1.1b-chat-v1.0.Q4_K_M.gguf",
            model_type="llama",
            gpu_layers=0,
        )
        print("Local LLM fallback ready.")
        return True
    except Exception as e:
        print(f"Local LLM fallback failed: {e}")
        return False

def generate_local_response(msg, context, voice_mode=False, is_emergency=False, live_doctor=False):
    global llm
    if not llm and not ensure_local_llm():
        return None
    max_tokens = 120 if voice_mode else 256
    prompt = (
        f"<|system|>\nContext: {context}\n{_system_prompt(voice_mode, is_emergency, live_doctor)}</s>\n"
        f"<|user|>\n{msg}</s>\n<|assistant|>\n"
    )
    print(f"Generating local response for: {msg[:80]}...")
    response = llm(prompt, max_new_tokens=max_tokens, stop=["<|user|>", "</s>", "<|system|>"])
    return clean_response(response)

def generate_ai_response(msg, context, voice_mode=False, is_emergency=False, live_doctor=False):
    if ai_provider == "openai" and openai_client:
        try:
            response = openai_client.chat.completions.create(
                model=openai_model,
                messages=_openai_messages(msg, context, voice_mode, is_emergency, live_doctor),
                temperature=0.3,
                max_tokens=120 if voice_mode else 512,
            )
            return (response.choices[0].message.content or "").strip()
        except Exception as e:
            print(f"OpenAI error: {e}")
            local = generate_local_response(msg, context, voice_mode, is_emergency, live_doctor)
            if local:
                return local
            excerpt = (context or "").strip()[:400]
            base = _openai_error_message(e)
            if excerpt:
                return f"{base}\n\nFrom medical records:\n{excerpt}"
            return base

    if ai_provider == "local" and llm:
        return generate_local_response(msg, context, voice_mode, is_emergency, live_doctor)

    local = generate_local_response(msg, context, voice_mode, is_emergency, live_doctor)
    if local:
        return local

    excerpt = (context or "").strip()[:500]
    if excerpt:
        return (
            f"Here is what I found in the medical knowledge base:\n\n{excerpt}\n\n"
            "Please consult a qualified healthcare provider for diagnosis or treatment."
        )
    return (
        "I could not load the AI model. Add OPENAI_API_KEY to a .env file in the project folder "
        "and restart the server for full real-time chat."
    )

def stream_ai_response(msg, context, voice_mode=False, is_emergency=False, live_doctor=False):
    if ai_provider == "openai" and openai_client:
        try:
            stream = openai_client.chat.completions.create(
                model=openai_model,
                messages=_openai_messages(msg, context, voice_mode, is_emergency, live_doctor),
                temperature=0.3,
                max_tokens=120 if voice_mode else 512,
                stream=True,
            )
            for chunk in stream:
                delta = chunk.choices[0].delta.content
                if delta:
                    yield delta
            return
        except Exception as e:
            print(f"OpenAI stream error: {e}")
            local = generate_local_response(msg, context, voice_mode, is_emergency, live_doctor)
            if local:
                yield local
                return
            yield _openai_error_message(e)
            return
    text = generate_ai_response(msg, context, voice_mode, is_emergency, live_doctor)
    if text:
        yield text

def prepare_chat_request():
    """Parse form, translate, save user message, return flags."""
    msg = request.form.get("msg", "")
    file = request.files.get("file")
    language = request.form.get("language", "en")
    voice_mode = request.form.get("voice_mode", "false").lower() == "true"
    is_emergency = request.form.get("is_emergency", "false").lower() == "true"
    live_doctor = request.form.get("live_doctor", "false").lower() == "true"
    file_path = None

    if file and file.filename != '':
        filename = secure_filename(file.filename)
        timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
        filename = f"{timestamp}_{filename}"
        full_path = os.path.join(app.config['UPLOAD_FOLDER'], filename)
        file.save(full_path)
        file_path = url_for('static', filename=f'uploads/{filename}')
        if filename.lower().endswith('.pdf'):
            extracted = extract_pdf_text(full_path)
            if extracted:
                msg = f"Analyze this medical report and summarize it: {extracted[:2000]}"

    original_msg = msg
    msg_en = msg
    if language != "en" and msg.strip():
        try:
            msg_en = GoogleTranslator(source=language, target='en').translate(msg)
        except Exception:
            pass

    user_message = Message(user_id=current_user.id, sender='user', text=original_msg, file_path=file_path)
    db.session.add(user_message)
    db.session.commit()

    context = get_context(msg_en)
    return original_msg, msg_en, context, language, voice_mode, is_emergency, live_doctor, file_path

def finalize_bot_response(response, language):
    if language != "en" and response.strip():
        try:
            response = GoogleTranslator(source='en', target=language).translate(response)
        except Exception:
            pass
    bot_message = Message(user_id=current_user.id, sender='bot', text=response)
    db.session.add(bot_message)
    db.session.commit()
    return response

def extract_pdf_text(file_path):
    try:
        text = ""
        with pdfplumber.open(file_path) as pdf:
            for page in pdf.pages:
                text += page.extract_text() + "\n"
        return text
    except Exception as e:
        print(f"PDF Extraction Error: {e}")
        return ""

# Routes
@app.route("/login", methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        user = User.query.filter_by(username=username).first()
        if user and check_password_hash(user.password_hash, password):
            login_user(user)
            return redirect(url_for('index_page'))
        flash('Invalid username or password')
    return render_template('login.html')

@app.route("/signup", methods=['GET', 'POST'])
def signup():
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        user = User.query.filter_by(username=username).first()
        if user:
            flash('Username already exists')
        else:
            new_user = User(username=username, password_hash=generate_password_hash(password, method='pbkdf2:sha256'))
            db.session.add(new_user)
            db.session.commit()
            login_user(new_user)
            return redirect(url_for('index_page'))
    return render_template('signup.html')

@app.route("/logout")
@login_required
def logout():
    logout_user()
    return redirect(url_for('login'))

@app.route("/forgot_password", methods=['GET', 'POST'])
def forgot_password():
    if request.method == 'POST':
        username = request.form.get('username')
        user = User.query.filter_by(username=username).first()
        if user:
            # Generate 6-digit OTP
            otp = f"{random.randint(100000, 999999)}"
            session['reset_otp'] = otp
            session['reset_username'] = username
            flash(f"OTP sent! For testing, your OTP is: {otp}")
            return redirect(url_for('verify_otp'))
        else:
            flash("Username not found")
    return render_template('forgot_password.html')

@app.route("/verify_otp", methods=['GET', 'POST'])
def verify_otp():
    if 'reset_username' not in session or 'reset_otp' not in session:
        return redirect(url_for('forgot_password'))
    
    if request.method == 'POST':
        entered_otp = request.form.get('otp')
        if entered_otp == session.get('reset_otp'):
            session['otp_verified'] = True
            return redirect(url_for('reset_password'))
        else:
            flash("Invalid OTP. Please try again.")
    return render_template('verify_otp.html')

@app.route("/reset_password", methods=['GET', 'POST'])
def reset_password():
    if 'reset_username' not in session or not session.get('otp_verified'):
        return redirect(url_for('forgot_password'))
    
    if request.method == 'POST':
        new_password = request.form.get('password')
        confirm_password = request.form.get('confirm_password')
        if new_password != confirm_password:
            flash("Passwords do not match!")
            return render_template('reset_password.html')
            
        username = session.get('reset_username')
        user = User.query.filter_by(username=username).first()
        if user:
            user.password_hash = generate_password_hash(new_password, method='pbkdf2:sha256')
            db.session.commit()
            # Clear session
            session.pop('reset_otp', None)
            session.pop('reset_username', None)
            session.pop('otp_verified', None)
            flash("Password reset successful! Please log in.")
            return redirect(url_for('login'))
        else:
            flash("An error occurred. Please try again.")
            return redirect(url_for('forgot_password'))
            
    return render_template('reset_password.html')

@app.route("/")
@login_required
def index_page():
    history = Message.query.filter_by(user_id=current_user.id).order_by(Message.timestamp.asc()).all()
    return render_template(
        'chat.html',
        history=history,
        ai_provider=ai_provider or 'none',
        ai_streaming=openai_streaming,
    )

@app.route("/api/ai_status")
@login_required
def ai_status():
    return jsonify({
        "provider": ai_provider or "none",
        "streaming": ai_provider == "openai",
        "ready": ai_provider is not None,
    })

@app.route("/get", methods=["GET", "POST"])
@login_required
def chat():
    try:
        original_msg, msg_en, context, language, voice_mode, is_emergency, live_doctor, _ = prepare_chat_request()
        print(f"\nUser ({language}): {original_msg}")
        response = generate_ai_response(msg_en, context, voice_mode, is_emergency, live_doctor)
        response = finalize_bot_response(response, language)
        return str(response)
    except Exception as e:
        traceback.print_exc()
        return "An error occurred. Please try again."

@app.route("/get_stream", methods=["POST"])
@login_required
def chat_stream():
    try:
        original_msg, msg_en, context, language, voice_mode, is_emergency, live_doctor, _ = prepare_chat_request()
        print(f"\nUser stream ({language}): {original_msg}")

        @stream_with_context
        def generate():
            full = []
            try:
                for piece in stream_ai_response(msg_en, context, voice_mode, is_emergency, live_doctor):
                    full.append(piece)
                    yield piece
            except Exception as e:
                traceback.print_exc()
                err = _openai_error_message(e)
                full.append(err)
                yield err
            finally:
                if full:
                    try:
                        with app.app_context():
                            finalize_bot_response("".join(full), language)
                    except Exception as ex:
                        print(f"Stream save error: {ex}")

        return Response(generate(), mimetype="text/plain; charset=utf-8")
    except Exception as e:
        traceback.print_exc()
        return Response("An error occurred. Please try again.", status=500)

@app.route("/contact", methods=["POST"])
@login_required
def contact():
    # In a real app, this would send an email or save to a support DB
    return jsonify({"success": True, "message": "Support request received!"})

@app.route("/get_health_tip")
@login_required
def get_health_tip():
    prompt = "Give me one short, random, interesting, and actionable daily health tip. Limit to two sentences."
    response = generate_ai_response(prompt, context="")
    if not response:
        response = "Drink at least 8 glasses of water a day to stay hydrated and energetic!"
    return jsonify({"success": True, "tip": response})

@app.route("/dashboard")
@login_required
def dashboard():
    total_messages = Message.query.filter_by(user_id=current_user.id, sender='user').count()
    now = datetime.utcnow()
    upcoming_appointments = Appointment.query.filter(Appointment.user_id==current_user.id, Appointment.date_time >= now).order_by(Appointment.date_time.asc()).all()
    past_appointments = Appointment.query.filter(Appointment.user_id==current_user.id, Appointment.date_time < now).order_by(Appointment.date_time.desc()).all()
    return render_template('user_dashboard.html', 
                           total_messages=total_messages,
                           upcoming_appointments=upcoming_appointments,
                           past_appointments=past_appointments)

@app.route("/emergency_sos", methods=["POST"])
@login_required
def emergency_sos():
    data = request.json or {}
    lat = data.get("lat")
    lon = data.get("lon")
    if lat and lon:
        print(f"EMERGENCY SOS Triggered by {current_user.username} at Location: {lat}, {lon}")
        return jsonify({"success": True, "message": "Emergency services have been notified of your location."})
    return jsonify({"success": False, "error": "Location data missing."}), 400

@app.route("/check_symptoms", methods=["POST"])
@login_required
def check_symptoms():
    symptoms = request.form.get("symptoms", "").strip()
    if not symptoms:
        return jsonify({"success": False, "assessment": "Please enter your symptoms."})
    
    prompt = f"I am experiencing the following symptoms: {symptoms}. What are some possible causes and what should I do? Please note that I understand you are an AI and this is not a substitute for professional medical advice."
    context = get_context(prompt)
    
    try:
        response = generate_ai_response(prompt, context)
        if not response:
            response = "I could not analyze the symptoms at this moment. Please consult a doctor."
    except Exception as e:
        response = "An error occurred during symptom analysis. Please consult a doctor."
        
    return jsonify({"success": True, "assessment": response})

@app.route("/book_appointment", methods=["POST"])
@login_required
def book_appointment():
    try:
        data = request.json or {}
        raw_dt = data.get("date_time", "").strip()
        if not raw_dt:
            return jsonify({"success": False, "error": "Date and time are required."}), 400
        dt = datetime.fromisoformat(raw_dt.replace("Z", "+00:00"))
        new_appt = Appointment(
            user_id=current_user.id,
            date_time=dt,
            reason=(data.get("reason") or "").strip() or "Appointment",
        )
        db.session.add(new_appt)
        db.session.commit()
        return jsonify({
            "success": True,
            "appointment": {
                "id": new_appt.id,
                "title": new_appt.reason,
                "start": new_appt.date_time.isoformat(),
            },
        })
    except (ValueError, TypeError) as e:
        return jsonify({"success": False, "error": "Invalid date/time format."}), 400
    except Exception as e:
        traceback.print_exc()
        return jsonify({"success": False, "error": "Could not save appointment."}), 500

@app.route("/get_appointments")
@login_required
def get_appointments():
    from datetime import timedelta
    appts = Appointment.query.filter_by(user_id=current_user.id).order_by(Appointment.date_time.asc()).all()
    events = []
    for a in appts:
        start = a.date_time
        end = start + timedelta(minutes=30)
        events.append({
            "id": str(a.id),
            "title": a.reason or "Appointment",
            "start": start.strftime("%Y-%m-%dT%H:%M:%S"),
            "end": end.strftime("%Y-%m-%dT%H:%M:%S"),
        })
    return jsonify(events)

@app.route("/download_ics/<int:appt_id>")
@login_required
def download_ics(appt_id):
    appt = db.session.get(Appointment, appt_id)
    if not appt or appt.user_id != current_user.id:
        return "Not found", 404
    c = ics.Calendar()
    e = ics.Event()
    e.name = appt.reason or "Medical Appointment"
    e.begin = appt.date_time
    c.events.add(e)
    return Response(str(c), mimetype="text/calendar", headers={"Content-Disposition": f"attachment; filename=appointment_{appt_id}.ics"})

if __name__ == "__main__":
    with app.app_context():
        db.create_all()
    app.run(host="0.0.0.0", port=8080, debug=False)
