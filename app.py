import logging
import traceback
import uuid
from flask import (render_template,Flask,request,jsonify,make_response,redirect, g)
from icecream import ic
import werkzeug
from utils import logger, log_errors, validate_amazon_url
import os
from scrapers import convert_amazon_to_ebay_format, batch_scrape_amazon, scrape_amazon_product
import time
from pymongo import MongoClient
from dotenv import load_dotenv
from services.ebay_service import EbayService 
from errors import DropflowError, ValidationError, ExternalServiceError, DatabaseError, SystemFailure, AmazonScrapeError
from services.amazon_scraper import AmazonScraper
import asyncio
from pprint import pprint
import requests
from flask_cors import CORS
load_dotenv()

database_connection_string = os.environ.get("mongodb")
client= MongoClient(database_connection_string)
db = client.get_database('autods')
amazon_products = db.get_collection('amazon_products')
events_collection = db.get_collection("events")
credentials_collection = db.get_collection("credentials")



client_id = os.environ.get("ebay_client_id")
client_secret = os.environ.get("ebay_client_secret")
ru_name = os.environ.get("ebay_ru_name")

ERROR_STATUS = {
    ValidationError: 400,
    ExternalServiceError: 502,
    DatabaseError: 500,
    SystemFailure: 500,
    DropflowError: 500
}



app = Flask(__name__)
CORS(app, supports_credentials=True)

# Register blueprints
from auth import auth_bp
from store_routes import store_bp
app.register_blueprint(auth_bp)
app.register_blueprint(store_bp)



ebay_bot = EbayService(
    client_id=client_id,
    client_secret=client_secret,
    ru_name=ru_name,
    credentials_collection=credentials_collection,
    logger=logger
)




@log_errors     
def get_amazon_products():  
    products = list(amazon_products.find({}))
    products = [{key:value for key,value in product.items() if key!="_id"} for product in products] # we don't need the mongodb genrated id
    return products
@log_errors
def get_events_from_db():
    events = list(events_collection.find({}))
    events = [{key:value for key,value in event.items() if key!="_id"} for event in events] # we don't need the mongodb genrated id
    return events


@app.get("/")
def index():
    """Serve React app for main routes"""
    return app.send_static_file("app/index.html")

@app.get("/dashboard")
@app.get("/auth")
@app.get("/products")
@app.get("/orders")
@app.get("/import")
@app.get("/scraper")
@app.get("/settings")
def serve_react_app():
    """Serve React app for all frontend routes"""
    return app.send_static_file("app/index.html")

@app.get("/old-dashboard")
def old_dashboard():
    """Keep old dashboard for reference"""
    return render_template("index.html")

@app.before_request
def add_trace_id():
    g.trace_id = request.headers.get("X-Trace-Id") or f"req-{uuid.uuid4().hex[:12]}"

def _error_response(err, status, details=None):
    payload = {
        "error": {
            "code":err.__class__.__name__,
            "message": str(err),
            "trace_id": g.get("trace_id")
        }
    }
    if details:
        payload["error"]["details"] = details
    return make_response(jsonify(payload), status)
@app.errorhandler(DropflowError)
def handle_dropflow_error(err):
    status = ERROR_STATUS.get(err.__class__, 500)
    return _error_response(err, status)

@app.errorhandler(werkzeug.exceptions.NotFound)
def handle_not_found_error(err):
    return 

@app.errorhandler(Exception)
def handle_generic_error(err):
    
    if isinstance(err, DropflowError):
        return handle_dropflow_error(err)
    
    logger.exception(f"Unhandled exception: {str(err)}", extra={"trace_id": g.get("trace_id")})
    return _error_response(SystemFailure(str(err)), 500)


@app.route('/api/import',methods=["POST"])
def import_product():

    data = request.get_json(silent=True) or {}
    urls = data.get("urls")
    errored_urls = []
    if isinstance(urls, str):
        urls = [urls]

    valid_urls = []
    errored_urls = []
    out_of_stock_urls = []

    for url in urls:

        if not isinstance(url,str) or not validate_amazon_url(url):
            errored_urls.append(url)
            continue
        valid_urls.append(url)
    if not valid_urls:
        return make_response(
            jsonify(
                {"errored_urls":errored_urls, "message":"No valid Amazon URLs provided"}
            )
        )
    
    # description_type = data.get("description_type",None)
    # if description_type == "none":
    #     description_type = None
    # description_value = data.get("description_value","")
    logger.info(f"Received import request for urls: {urls}")
    ic(f"Received import request for urls: {urls}")



    try:
        amazon_scraper = AmazonScraper(
            urls=valid_urls,
            logger=logging.getLogger("amazon_scraper")
        )
        print(f"Starting batch scrape for URLs:  len {len(valid_urls)}")
        pprint(valid_urls)
        product_data_list = asyncio.run(amazon_scraper.scrape())
        for product_data in product_data_list:
            if isinstance(product_data, Exception):
                errored_urls.append(product_data.get('amazon_url','unknown'))
        product_data_list = [pd for pd in product_data_list if not isinstance(pd, Exception)]
        ic(product_data_list)
    except AmazonScrapeError as e:
        logger.error(f"Error in while scraping product {urls}: {str(e)}")
        raise
    except Exception as e:
        logger.error(f"Unexpected error in while scraping product {urls}: {str(e)}", extra={"trace_id": g.get("trace_id")})
        logger.error(traceback.format_exc())
    
        raise AmazonScrapeError(f"Unexpected error occurred while scraping Amazon product: {str(e)}")
    
    for product_data in product_data_list:
        skip_ebay = False
        # process each product while catching exceptions to not block others
        if product_data.get("auto_list") is False or product_data.get("in_stock") is False:
            logger.info(f"Skipping listing for out of stock product: {product_data.get('amazon_url','unknown')}")
            out_of_stock_urls.append(product_data.get('amazon_url','unknown'))
            skip_ebay = True
          
        try:
            product_data['id'] = product_data.get("id") or product_data.get("sku")
            product_data['last_checked_at'] = int(time.time() * 1000)
            logger.info(f"Product data: {product_data}")
            if not skip_ebay:
                ebay_formatted_data = convert_amazon_to_ebay_format(product_data,description_type=None,description_value=None)
                # test! publish to ebay
                publish_response = ebay_bot.publish_product(ebay_formatted_data,logger)
                if publish_response:
                    ic(publish_response.status_code)

            amazon_products.insert_one(product_data)
            ic(product_data.pop("_id", None))
        except DropflowError as e:
            logger.error(f"Error in while processing product, url: {product_data.get('amazon_url','unknown')}: {str(e)}, entire traceback below", extra={"trace_id": g.get("trace_id")})
            logger.exception(traceback.format_exc())
            errored_urls.append(product_data.get('amazon_url','unknown'))

    return jsonify({"products":product_data_list, "errored_urls":errored_urls, "out_of_stock_urls": out_of_stock_urls, "message":"Products imported successfully"}), 201

@app.route("/api/sync/price-stock",methods=['POST'])
def sync_price_stock():
    logger.info("Starting price and stock sync for Amazon products")
    products = get_amazon_products()
    out_of_stock_urls = []
    for product in products:
        try:
            product_data = scrape_amazon_product(product['amazon_url'])
        except Exception as e:
            logger.error(f"Error in while scraping: {str(e)}", extra={"trace_id": g.get("trace_id")})
            return make_response(f"Error in while scraping: {str(e)}",400)
        product_data['id'] = product['id']
        product_data['last_checked_at'] = int(time.time() * 1000)
        logger.info(f"Product data: {product_data}", extra={"trace_id": g.get("trace_id")})
        amazon_products.update_one({"id":product['id']}, {"$set":product_data})
    event_id = len(get_events_from_db()) + 1
    event = {
        "id":event_id,
        "entity_type":"Amazon refresh",
        "entity_id":event_id,
        "level":"INFO",
        "message":"Sync completed successfully",
        "created_at":int(time.time() * 1000)
    }
    events_collection.insert_one(event)
    return make_response(jsonify({"message": "Sync completed successfully"}), 200)


@app.route("/api/events",methods=['GET'])
def get_events():
    events = get_events_from_db()
    return jsonify({"items":events}), 200

@app.route('/api/products',methods=["GET"])
def get_products():
    products = get_amazon_products()
    ic(products)
    return jsonify({"items":products}), 200

@app.route("/api/listings",methods=["GET"])
def get_listings():
    return jsonify({"items":[]}), 200
@app.route("/api/orders",methods=["GET"])
def get_orders():
    return jsonify({"items":[]}), 200


@app.route("/api/ebay/authorize",methods=["GET"])
def ebay_authorize_url():
    return redirect(ebay_bot.get_auth_url())


@app.route("/callback",methods=["POST","GET"])
def callback():
   
    code = request.args.get("code")
    state = request.args.get("state")
 
    access_token,refresh_token = ebay_bot.fetch_tokens_from_code(code)
    # add tokens to database
    credentials_collection.update_one(
        {"provider": "ebay"},
        {"$set":{"refresh_token":refresh_token,"created_at":int(time.time() * 1000)}},
        upsert=True
    )
    return jsonify({"token":access_token}), 200




@app.get("/api/ebay/me")
def ebay_me():
    t = ebay_bot.get_access_token()
    r = requests.get(
        "https://apiz.ebay.com/commerce/identity/v1/user/",  # <-- apiz, not api
        headers={"Authorization": f"Bearer {t}", "Accept": "application/json"},
        timeout=30
    )
    if not r.ok:
        return make_response(f"identity failed {r.status_code}: {r.text}", 500)
    return jsonify(r.json()), 200

@app.get("/api/ebay/privilege")
def ebay_privilege():
    t = ebay_bot.get_access_token()
    r = requests.get(
        "https://api.ebay.com/sell/account/v1/privilege",
        headers={"Authorization": f"Bearer {t}", "Accept": "application/json"},
        timeout=30
    )
    if not r.ok:
        return make_response(f"privilege failed {r.status_code}: {r.text}", 500)
    return jsonify(r.json())



    
if __name__ == "__main__":
    app.run(debug=True,host="0.0.0.0",port=5000) 
