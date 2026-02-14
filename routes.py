from flask import Blueprint, render_template, redirect, url_for, flash, request, current_app
import re
from flask_login import login_user, logout_user, login_required, current_user
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from models import db, User, Post
from services import ImageService, TextService
import os
import uuid

main = Blueprint('main', __name__)

@main.route('/')
def index():
    if current_user.is_authenticated:
        return redirect(url_for('main.dashboard'))
    return redirect(url_for('main.login'))

@main.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        email = request.form.get('email')
        password = request.form.get('password')
        user = User.query.filter_by(email=email).first()
        if user and check_password_hash(user.password_hash, password):
            login_user(user)
            return redirect(url_for('main.dashboard'))
        flash('Invalid email or password', 'error')
    return render_template('login.html')

@main.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        email = request.form.get('email')
        password = request.form.get('password')
        dealership_name = request.form.get('dealership_name')
        
        if User.query.filter_by(email=email).first():
            flash('Email already exists', 'error')
        else:
            hashed_pw = generate_password_hash(password) # Note: method deprecated in newer werkzeug/flask versions, defaulting usually better but explicit for now
            # Actually, standard werkzeug generate_password_hash defaults to scrypt or pbkdf2
            hashed_pw = generate_password_hash(password)
            
            new_user = User(email=email, password_hash=hashed_pw, dealership_name=dealership_name)
            db.session.add(new_user)
            db.session.commit()
            login_user(new_user)
            return redirect(url_for('main.dashboard'))
    return render_template('register.html')

@main.route('/dashboard')
@login_required
def dashboard():
    return render_template('home.html', user=current_user)

@main.route('/new_post', methods=['GET', 'POST'])
@login_required
def new_post_step1():
    # Step 1: Camera/Upload
    if request.method == 'POST':
        if 'file' not in request.files:
            flash('No file part')
            return redirect(request.url)
        file = request.files['file']
        if file.filename == '':
            flash('No selected file')
            return redirect(request.url)
        if file:
            filename = secure_filename(file.filename)
            unique_filename = f"{uuid.uuid4().hex}_{filename}"
            filepath = os.path.join(current_app.config['UPLOAD_FOLDER'], unique_filename)
            file.save(filepath)
            
            # Store temp info in session (simple approach) or URL param
            # Better: Create a pending generic Post entry? 
            # Or just pass filename to next step via URL
            return redirect(url_for('main.new_post_step2', image=unique_filename))
            
    return render_template('create_post_step1.html')

@main.route('/new_post/background')
@login_required
def new_post_step2():
    image = request.args.get('image')
    if not image:
        return redirect(url_for('main.new_post_step1'))
    return render_template('create_post_step2.html', image=image)

@main.route('/new_post/details', methods=['GET', 'POST'])
@login_required
def new_post_step3():
    image = request.args.get('image')
    background = request.args.get('background', 'blur') # default
    
    if request.method == 'POST':
        # Process and Generate
        car_model = request.form.get('model')
        year = request.form.get('year')
        km = request.form.get('km')
        price = request.form.get('price')
        whatsapp = request.form.get('whatsapp')
        notes = request.form.get('notes')
        
        # AI Processing
        # 1. Image
        final_image_path = ImageService.process_image(image, background, current_user.plan_tier)
        
        # 2. Text
        caption = TextService.generate_caption(car_model, year, km, price, notes, whatsapp)
        hashtags = TextService.generate_hashtags(caption, car_model)

        # Remover hashtags que possam ter sido inseridas na legenda (por segurança)
        try:
            # remove tokens iniciando com # (mantendo o resto da frase)
            caption = re.sub(r"(?iu)\s*#\w[\wÀ-ú-]*", "", caption)
            # normaliza espaços
            caption = re.sub(r"\s{2,}", " ", caption).strip()
        except Exception:
            pass
        
        # Save Post
        new_post = Post(
            image_filename=final_image_path,
            original_image_filename=image,
            caption=caption,
            hashtags=hashtags,
            car_model=car_model,
            car_year=year,
            car_km=km,
            car_price=price,
            user_id=current_user.id
        )
        db.session.add(new_post)
        db.session.commit()
        
        return redirect(url_for('main.result', post_id=new_post.id))
        
    return render_template('create_post_step3.html', image=image, background=background)

@main.route('/result/<int:post_id>')
@login_required
def result(post_id):
    post = Post.query.get_or_404(post_id)
    if post.user_id != current_user.id:
        return "Unauthorized", 403
    return render_template('result.html', post=post)

@main.route('/plans')
@login_required
def plans():
    return render_template('plans.html')

@main.route('/upgrade/<plan_type>')
@login_required
def upgrade(plan_type):
    if plan_type in ['standard', 'premium']:
        current_user.plan_tier = plan_type
        db.session.commit()
        flash(f'Upgraded to {plan_type} plan!', 'success')
    return redirect(url_for('main.plans'))

@main.route('/logout')
@login_required
def logout():
    logout_user()
    return redirect(url_for('main.login'))
