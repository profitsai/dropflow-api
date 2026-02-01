# store_routes.py - eBay store connection routes
from flask import Blueprint, request, jsonify, redirect, g, session
import os
import base64
from datetime import datetime
import requests
from auth import token_required, get_current_user
from models import Store

store_bp = Blueprint('stores', __name__, url_prefix='/api/stores')

# eBay OAuth config
EBAY_CLIENT_ID = os.environ.get('ebay_client_id')
EBAY_CLIENT_SECRET = os.environ.get('ebay_client_secret')
EBAY_RU_NAME = os.environ.get('ebay_ru_name')
EBAY_SCOPES = " ".join([
    "https://api.ebay.com/oauth/api_scope/sell.inventory",
    "https://api.ebay.com/oauth/api_scope/sell.account",
    "https://api.ebay.com/oauth/api_scope/sell.account.readonly",
    "https://api.ebay.com/oauth/api_scope/sell.fulfillment",
    "https://api.ebay.com/oauth/api_scope/commerce.identity.readonly",
    "https://api.ebay.com/oauth/api_scope/sell.stores.readonly",
    "https://api.ebay.com/oauth/api_scope"
])


@store_bp.route('/connect', methods=['GET'])
@token_required
def connect_ebay():
    """Redirect user to eBay OAuth - must be logged in first"""
    # Store user_id in session for callback
    # We'll pass it in the state parameter
    state = g.user_id
    
    auth_url = (
        f"https://auth.ebay.com/oauth2/authorize?"
        f"client_id={EBAY_CLIENT_ID}&"
        f"response_type=code&"
        f"redirect_uri={EBAY_RU_NAME}&"
        f"scope={EBAY_SCOPES}&"
        f"state={state}"
    )
    
    return redirect(auth_url)


@store_bp.route('/callback', methods=['GET'])
def ebay_callback():
    """Handle eBay OAuth callback"""
    from app import db
    
    code = request.args.get('code')
    state = request.args.get('state')  # This is the user_id
    error = request.args.get('error')
    
    if error:
        return redirect(f'/dashboard?error=ebay_denied&message={error}')
    
    if not code or not state:
        return redirect('/dashboard?error=missing_params')
    
    user_id = state
    
    # Exchange code for tokens
    try:
        basic = base64.b64encode(f"{EBAY_CLIENT_ID}:{EBAY_CLIENT_SECRET}".encode()).decode()
        
        r = requests.post(
            "https://api.ebay.com/identity/v1/oauth2/token",
            headers={
                "Authorization": f"Basic {basic}",
                "Content-Type": "application/x-www-form-urlencoded"
            },
            data={
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": EBAY_RU_NAME
            },
            timeout=30
        )
        
        if not r.ok:
            return redirect(f'/dashboard?error=token_exchange&message={r.text[:100]}')
        
        token_data = r.json()
        access_token = token_data.get('access_token')
        refresh_token = token_data.get('refresh_token')
        expires_in = token_data.get('expires_in', 7200)
        
        # Get eBay user info
        identity_r = requests.get(
            "https://apiz.ebay.com/commerce/identity/v1/user/",
            headers={
                "Authorization": f"Bearer {access_token}",
                "Accept": "application/json"
            },
            timeout=30
        )
        
        ebay_username = "Unknown"
        if identity_r.ok:
            user_info = identity_r.json()
            ebay_username = user_info.get('username', 'Unknown')
        
        # Check if this store already exists for this user
        existing_stores = Store.find_by_user(db, user_id)
        for store in existing_stores:
            if store.get('ebay_username') == ebay_username:
                # Update tokens for existing store
                Store.update_tokens(db, store['_id'], access_token, refresh_token)
                return redirect(f'/dashboard?success=store_reconnected&store={ebay_username}')
        
        # Create new store
        token_expiry = datetime.utcnow().timestamp() + expires_in
        Store.create(
            db=db,
            user_id=user_id,
            ebay_username=ebay_username,
            access_token=access_token,
            refresh_token=refresh_token,
            token_expiry=token_expiry
        )
        
        return redirect(f'/dashboard?success=store_connected&store={ebay_username}')
        
    except Exception as e:
        return redirect(f'/dashboard?error=exception&message={str(e)[:100]}')


@store_bp.route('/list', methods=['GET'])
@token_required
def list_stores():
    """List all connected stores for current user"""
    from app import db
    
    stores = Store.find_by_user(db, g.user_id)
    
    return jsonify({
        'stores': [{
            'id': str(s['_id']),
            'ebay_username': s['ebay_username'],
            'marketplace': s.get('marketplace', 'EBAY_AU'),
            'is_active': s.get('is_active', True),
            'created_at': s['created_at'].isoformat() if s.get('created_at') else None,
            'stats': s.get('stats', {})
        } for s in stores]
    }), 200


@store_bp.route('/<store_id>/disconnect', methods=['POST'])
@token_required
def disconnect_store(store_id):
    """Disconnect (deactivate) a store"""
    from app import db
    from bson import ObjectId
    
    # Verify store belongs to user
    store = Store.find_by_id(db, store_id)
    if not store or str(store.get('user_id')) != g.user_id:
        return jsonify({'error': 'Store not found'}), 404
    
    # Deactivate instead of delete
    db.stores.update_one(
        {"_id": ObjectId(store_id)},
        {"$set": {"is_active": False, "updated_at": datetime.utcnow()}}
    )
    
    return jsonify({'message': 'Store disconnected'}), 200
