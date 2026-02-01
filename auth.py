# auth.py - Authentication routes and JWT handling
from flask import Blueprint, request, jsonify, make_response, g
from functools import wraps
import jwt
import os
from datetime import datetime, timedelta
from models import User

auth_bp = Blueprint('auth', __name__, url_prefix='/api/auth')

# JWT secret - in production, use a secure random key from env
JWT_SECRET = os.environ.get('JWT_SECRET', 'dropflow-secret-change-in-production')
JWT_EXPIRY_HOURS = 24 * 7  # 7 days


def create_token(user_id, email):
    """Create a JWT token for authenticated user"""
    payload = {
        'user_id': str(user_id),
        'email': email,
        'exp': datetime.utcnow() + timedelta(hours=JWT_EXPIRY_HOURS),
        'iat': datetime.utcnow()
    }
    return jwt.encode(payload, JWT_SECRET, algorithm='HS256')


def token_required(f):
    """Decorator to require valid JWT token"""
    @wraps(f)
    def decorated(*args, **kwargs):
        token = None
        
        # Check Authorization header
        if 'Authorization' in request.headers:
            auth_header = request.headers['Authorization']
            if auth_header.startswith('Bearer '):
                token = auth_header.split(' ')[1]
        
        # Check cookie as fallback
        if not token:
            token = request.cookies.get('token')
        
        if not token:
            return jsonify({'error': 'Authentication required'}), 401
        
        try:
            payload = jwt.decode(token, JWT_SECRET, algorithms=['HS256'])
            g.user_id = payload['user_id']
            g.user_email = payload['email']
        except jwt.ExpiredSignatureError:
            return jsonify({'error': 'Token expired'}), 401
        except jwt.InvalidTokenError:
            return jsonify({'error': 'Invalid token'}), 401
        
        return f(*args, **kwargs)
    return decorated


def get_current_user(db):
    """Get current user from g.user_id (must be called after token_required)"""
    if hasattr(g, 'user_id'):
        return User.find_by_id(db, g.user_id)
    return None


@auth_bp.route('/signup', methods=['POST'])
def signup():
    """Register a new user"""
    from app import db  # Import here to avoid circular imports
    
    data = request.get_json()
    if not data:
        return jsonify({'error': 'No data provided'}), 400
    
    email = data.get('email', '').strip().lower()
    password = data.get('password', '')
    name = data.get('name', '')
    
    # Validation
    if not email or '@' not in email:
        return jsonify({'error': 'Valid email required'}), 400
    if not password or len(password) < 6:
        return jsonify({'error': 'Password must be at least 6 characters'}), 400
    
    # Check if user exists
    existing = User.find_by_email(db, email)
    if existing:
        return jsonify({'error': 'Email already registered'}), 409
    
    # Create user
    user = User.create(db, email, password, name)
    
    # Create token
    token = create_token(user['_id'], email)
    
    response = make_response(jsonify({
        'message': 'Account created successfully',
        'user': {
            'id': str(user['_id']),
            'email': user['email'],
            'name': user['name']
        },
        'token': token
    }))
    
    # Set cookie for browser
    response.set_cookie('token', token, httponly=True, secure=True, samesite='Lax', max_age=JWT_EXPIRY_HOURS*3600)
    
    return response, 201


@auth_bp.route('/login', methods=['POST'])
def login():
    """Login existing user"""
    from app import db
    
    data = request.get_json()
    if not data:
        return jsonify({'error': 'No data provided'}), 400
    
    email = data.get('email', '').strip().lower()
    password = data.get('password', '')
    
    if not email or not password:
        return jsonify({'error': 'Email and password required'}), 400
    
    # Find user
    user = User.find_by_email(db, email)
    if not user or not User.verify_password(user, password):
        return jsonify({'error': 'Invalid email or password'}), 401
    
    # Create token
    token = create_token(user['_id'], email)
    
    response = make_response(jsonify({
        'message': 'Login successful',
        'user': {
            'id': str(user['_id']),
            'email': user['email'],
            'name': user['name']
        },
        'token': token
    }))
    
    response.set_cookie('token', token, httponly=True, secure=True, samesite='Lax', max_age=JWT_EXPIRY_HOURS*3600)
    
    return response, 200


@auth_bp.route('/logout', methods=['POST'])
def logout():
    """Logout user (clear cookie)"""
    response = make_response(jsonify({'message': 'Logged out'}))
    response.delete_cookie('token')
    return response, 200


@auth_bp.route('/me', methods=['GET'])
@token_required
def get_me():
    """Get current user info"""
    from app import db
    
    user = get_current_user(db)
    if not user:
        return jsonify({'error': 'User not found'}), 404
    
    return jsonify({
        'user': {
            'id': str(user['_id']),
            'email': user['email'],
            'name': user['name'],
            'subscription': user.get('subscription', {}),
            'stores_count': len(user.get('stores', []))
        }
    }), 200
