# models.py - User and Store models for DropFlow SaaS
from datetime import datetime
from bson import ObjectId
import bcrypt

class User:
    """User model for authentication and store management"""
    
    collection_name = "users"
    
    @staticmethod
    def create(db, email, password, name=None):
        """Create a new user with hashed password"""
        # Hash password
        salt = bcrypt.gensalt()
        hashed = bcrypt.hashpw(password.encode('utf-8'), salt)
        
        user_doc = {
            "email": email.lower().strip(),
            "password_hash": hashed,
            "name": name or email.split('@')[0],
            "created_at": datetime.utcnow(),
            "updated_at": datetime.utcnow(),
            "stores": [],  # List of connected eBay store IDs
            "subscription": {
                "plan": "free",
                "status": "active",
                "products_limit": 100,
                "products_used": 0
            }
        }
        
        result = db.users.insert_one(user_doc)
        user_doc["_id"] = result.inserted_id
        return user_doc
    
    @staticmethod
    def find_by_email(db, email):
        """Find user by email"""
        return db.users.find_one({"email": email.lower().strip()})
    
    @staticmethod
    def find_by_id(db, user_id):
        """Find user by ID"""
        if isinstance(user_id, str):
            user_id = ObjectId(user_id)
        return db.users.find_one({"_id": user_id})
    
    @staticmethod
    def verify_password(user, password):
        """Verify password against stored hash"""
        if not user or not user.get("password_hash"):
            return False
        return bcrypt.checkpw(password.encode('utf-8'), user["password_hash"])
    
    @staticmethod
    def add_store(db, user_id, store_id):
        """Add a store to user's connected stores"""
        if isinstance(user_id, str):
            user_id = ObjectId(user_id)
        db.users.update_one(
            {"_id": user_id},
            {
                "$addToSet": {"stores": store_id},
                "$set": {"updated_at": datetime.utcnow()}
            }
        )


class Store:
    """eBay Store model for multi-store support"""
    
    collection_name = "stores"
    
    @staticmethod
    def create(db, user_id, ebay_username, access_token, refresh_token, token_expiry=None):
        """Create a new connected eBay store"""
        if isinstance(user_id, str):
            user_id = ObjectId(user_id)
            
        store_doc = {
            "user_id": user_id,
            "ebay_username": ebay_username,
            "marketplace": "EBAY_AU",  # Default to Australia
            "access_token": access_token,
            "refresh_token": refresh_token,
            "token_expiry": token_expiry,
            "created_at": datetime.utcnow(),
            "updated_at": datetime.utcnow(),
            "is_active": True,
            "stats": {
                "products_listed": 0,
                "total_sales": 0,
                "last_sync": None
            }
        }
        
        result = db.stores.insert_one(store_doc)
        store_doc["_id"] = result.inserted_id
        
        # Add store to user's stores list
        User.add_store(db, user_id, result.inserted_id)
        
        return store_doc
    
    @staticmethod
    def find_by_user(db, user_id):
        """Find all stores for a user"""
        if isinstance(user_id, str):
            user_id = ObjectId(user_id)
        return list(db.stores.find({"user_id": user_id, "is_active": True}))
    
    @staticmethod
    def find_by_id(db, store_id):
        """Find store by ID"""
        if isinstance(store_id, str):
            store_id = ObjectId(store_id)
        return db.stores.find_one({"_id": store_id})
    
    @staticmethod
    def update_tokens(db, store_id, access_token, refresh_token=None, token_expiry=None):
        """Update OAuth tokens for a store"""
        if isinstance(store_id, str):
            store_id = ObjectId(store_id)
        
        update = {
            "access_token": access_token,
            "updated_at": datetime.utcnow()
        }
        if refresh_token:
            update["refresh_token"] = refresh_token
        if token_expiry:
            update["token_expiry"] = token_expiry
            
        db.stores.update_one(
            {"_id": store_id},
            {"$set": update}
        )
