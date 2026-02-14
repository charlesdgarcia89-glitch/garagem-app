from flask_sqlalchemy import SQLAlchemy
from flask_login import UserMixin
from datetime import datetime

db = SQLAlchemy()

class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(128), nullable=False)
    dealership_name = db.Column(db.String(100), nullable=True)
    plan_tier = db.Column(db.String(20), default='standard') # 'standard' or 'premium'
    posts = db.relationship('Post', backref='author', lazy=True)

class Post(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    image_filename = db.Column(db.String(100), nullable=False)
    original_image_filename = db.Column(db.String(100), nullable=True)
    caption = db.Column(db.Text, nullable=True)
    hashtags = db.Column(db.Text, nullable=True)
    car_model = db.Column(db.String(100))
    car_year = db.Column(db.String(20))
    car_km = db.Column(db.String(20))
    car_price = db.Column(db.String(50))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
