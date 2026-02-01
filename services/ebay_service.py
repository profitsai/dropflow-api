import base64
from random import randint
import time
from urllib.parse import urlencode
from utils import make_safe_request,fuzzy_match
from errors import EbayAPIError
from icecream import ic
from json import dump
import logging
class EbayService:
    def __init__(self,client_id,client_secret,ru_name,credentials_collection,logger):
        self.client_id = client_id
        self.client_secret = client_secret
        self.ru_name = ru_name
        self.credentials_collection = credentials_collection
        self.logger = logger
        self.scopes = " ".join([
    "https://api.ebay.com/oauth/api_scope/sell.inventory",
    "https://api.ebay.com/oauth/api_scope/sell.account",
    "https://api.ebay.com/oauth/api_scope/sell.account.readonly",
    "https://api.ebay.com/oauth/api_scope/sell.fulfillment",
    "https://api.ebay.com/oauth/api_scope/commerce.identity.readonly",
    "https://api.ebay.com/oauth/api_scope/sell.stores.readonly",
    "https://api.ebay.com/oauth/api_scope"
])
        self._access_token = None
        self._access_token_expires_at = 0

    
    def _refresh_access_token(self):
        cred = self.credentials_collection.find_one({"provider":"ebay"})
        if not cred:
            raise RuntimeError("No eBay credentials found in database")
        refresh_token = cred['refresh_token']

        basic = base64.b64encode(f"{self.client_id}:{self.client_secret}".encode()).decode()

        r = make_safe_request(method="POST",
                              url="https://api.ebay.com/identity/v1/oauth2/token",
                              headers = {
                                  "Authorization":f"Basic {basic}",
                                    "Content-Type":"application/x-www-form-urlencoded"
                              },
                              data = {
                                  "grant_type":"refresh_token",
                                    "refresh_token":refresh_token,
                                    "scope":self.scopes
                              },
                              logger=self.logger,
                              timeout=30
                              )
        if not r or not r.ok:
            raise RuntimeError(f"Refresh failed {r.status_code}: {r.text}")
        data = r.json()

        self._access_token = data['access_token']
        expires_in = data.get('expires_in', 7200)  # default to 2 hours if not provided

        self._access_token_expires_at = time.time() + expires_in - 300  # refresh 5 minutes before expiry

        self.logger.info("eBay access token refreshed successfully")
    
    def get_access_token(self):
        now = time.time()

        if self._access_token and now < self._access_token_expires_at:
            return self._access_token
        
        self.logger.info("eBay access token expired or not found, refreshing...")
        self._refresh_access_token()
        return self._access_token
        
    def get_auth_url(self):
        
        params = {
        "client_id": self.client_id,
        "response_type": "code",
        "redirect_uri": self.ru_name,
        "scope": self.scopes,
        "state": "xyz123",
        "prompt":"login"
    }
        return f"https://auth.ebay.com/oauth2/authorize?{urlencode(params)}"


    def fetch_tokens_from_code(self, code):
        """
        Exchange authorization code for access and refresh tokens
        """
        basic = base64.b64encode(f"{self.client_id}:{self.client_secret}".encode()).decode()
        resp = make_safe_request(method="POST",
            url=
            "https://api.ebay.com/identity/v1/oauth2/token",
            logger=self.logger,
            headers={
                "Authorization": f"Basic {basic}",
                "Content-Type": "application/x-www-form-urlencoded",
            },
            data = {
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": self.ru_name
            },
            timeout=30
        )
        if not resp or not resp.ok:
            self.logger.error(f"Failed to fetch tokens: {resp.status_code} {resp.text if resp else 'No response'}")
            return None,None
        
        data = resp.json()
        return data.get("access_token"), data.get("refresh_token")
    def get_category_by_country(self,country_code):
        """
        Get eBay category ID by country code

        """
        headers = {
            "Authorization": f"Bearer {self.get_access_token()}",
            "Accept": "application/json"
        }
     
        EBAY_COUNTRY_CODES = {

    "Australia": "EBAY_AU",
    "Austria": "EBAY_AT",
    "Belgium": "EBAY_BE",
    "Canada": "EBAY_CA",
    "France": "EBAY_FR",
    "Germany": "EBAY_DE",
    "Hong Kong": "EBAY_HK",
    "Ireland": "EBAY_IE",
    "Italy": "EBAY_IT",
    "Malaysia": "EBAY_MY",
    "Netherlands": "EBAY_NL",
    "Philippines": "EBAY_PH",
    "Poland": "EBAY_PL",
    "Russia": "EBAY_RU",
    "Singapore": "EBAY_SG",
    "Spain": "EBAY_ES",
    "Switzerland": "EBAY_CH",
    "United Kingdom": "EBAY_GB",
    "United States": "EBAY_US",
}
        ic(country_code)
        if country_code.upper() in EBAY_COUNTRY_CODES.values(): # we received the country code in the correct format
            marketplace_id = country_code.upper()
        else:
            marketplace_id = EBAY_COUNTRY_CODES.get(country_code)
        if not marketplace_id:
            self.logger.error(f"Unsupported country code: {country_code}")
            raise RuntimeError(f"Unsupported country code: {country_code}")
        country_resp = make_safe_request(
            method="GET",
            url=f"https://api.ebay.com/commerce/taxonomy/v1/get_default_category_tree_id?marketplace_id={marketplace_id}",
            logger=self.logger,
            headers=headers,
            timeout=30
        )
        if not country_resp or not country_resp.ok:
            self.logger.error(f"Failed to get category tree ID: {country_resp.status_code if country_resp else 'No response'} {country_resp.text if country_resp else 'No response'}")
            raise RuntimeError("Failed to get category tree ID")
       
        return country_resp.json().get("categoryTreeId")
    def get_category_suggestions(self,category_tree_id,query):
        """
        Returns a tuple of (category_id, category_name) for a certain product. Requires category_tree_id
        
        """
        headers = {
            "Authorization": f"Bearer {self.get_access_token()}",
            "Accept": "application/json"
        }
        category_resp = make_safe_request(
            method="GET",
            url=f"https://api.ebay.com/commerce/taxonomy/v1/category_tree/{category_tree_id}/get_category_suggestions?q={query}",
            logger=self.logger,
            headers=headers,
            timeout=30
        )
        if not category_resp or not category_resp.ok:
            self.logger.error(f"Failed to get category suggestions: {category_resp.status_code} {category_resp.text if category_resp else 'No response'}")
            raise RuntimeError("Failed to get category suggestions")
        suggestions = category_resp.json().get("categorySuggestions", [])
        if not suggestions:
            self.logger.warning(f"No category suggestions found for query: {query}, defaulting to root category")
            return "99"
        # take the first suggestion
        category_id = suggestions[0].get("category", {}).get("categoryId")
        category_name = suggestions[0].get("category", {}).get("categoryName")
        self.logger.info(f"Category suggestion for query '{query}': {category_name}")

        return (str(category_id),category_name) if category_id else "99"
    
    def get_aspects_for_category(self,category_tree_id,category_id):
        """
        Get eBay aspects for a given category
        """
        self.logger.info(f"Fetching aspects for category ID: {category_id} in category tree ID: {category_tree_id}")
        headers = {
            "Authorization": f"Bearer {self.get_access_token()}",
            "Accept": "application/json"
        }
        aspects_resp = make_safe_request(
            method="GET",
            url=f"https://api.ebay.com/commerce/taxonomy/v1/category_tree/{category_tree_id}/get_item_aspects_for_category?category_id={category_id}",
            logger=self.logger,
            headers=headers,
            timeout=30
        )
        if not aspects_resp or not aspects_resp.ok:
            self.logger.error(f"Failed to get aspects for category {category_id}: {aspects_resp.status_code} {aspects_resp.text if aspects_resp else 'No response'}")
            raise RuntimeError("Failed to get aspects for category")
        # for now we are only returnign the required aspects
        aspects = aspects_resp.json().get("aspects", [])
        required_aspects = [aspect for aspect in aspects if aspect['aspectConstraint'].get("aspectRequired", False)]
        non_required_aspects = [aspect for aspect in aspects if not aspect['aspectConstraint'].get("aspectRequired", False) and aspect.get("aspectUsage","none") == "RECOMMENDED"]
        # we add the top two non-required aspects for now
        if non_required_aspects:
            required_aspects.extend(non_required_aspects[:2])


        return required_aspects

    def get_policies(self,marketplace_id,user_id=""):
        """
         Get eBay payment, fulfillment, and return policies for a given marketplace and user, if none exist, we create default ones.
         """
        policies = ["payment_policy","fulfillment_policy","return_policy"]
        ids = {}
     
        headers = {
            "Authorization": f"Bearer {self.get_access_token()}",
            "Accept": "application/json"
        }
        for policy in policies:
            policies_resp = make_safe_request(
                method="GET",
                url=f"https://api.ebay.com/sell/account/v1/{policy}?marketplace_id={marketplace_id}",
                logger=self.logger,
                headers=headers,
                timeout=30
            )
            if not policies_resp or not policies_resp.ok:
                self.logger.error(f"Failed to get payment policies for {policy}: {policies_resp.status_code} {policies_resp.text if policies_resp else 'No response'}")
                raise RuntimeError("Failed to get payment policies")
            # check the count
            policies_count = policies_resp.json().get("total", 0)
            self.logger.info(f"Found {policies_count} payment policies for marketplace {marketplace_id}")

            if policies_count == 0:
                self.logger.warning(f"No payment policies found for marketplace {marketplace_id} and user {user_id}")
                # create a default  policy here if needed, for now we return None
                # ToDo: implement policy creation
                ids[policy] = None
                
            else:
                policy_name = "".join(policy.split("_")).replace("policy","Policies") # change payment_policy to paymentPolicies
                policy_id = f"{policy_name.replace('Policies','Policy')}Id"
               
                ids[policy] = policies_resp.json().get(policy_name, [])[0].get(policy_id)
                ic(ids)
        return ids
    def get_category_id_for_product(self,marketplace_id,product_name):
        """
        Get eBay category ID and Name for a given product + category tree_id, returned as a tuple. Only needs marketplace_id and product_name
        """
        category_tree_id = self.get_category_by_country(marketplace_id)
        category_data = self.get_category_suggestions(category_tree_id,product_name)
        category_data = (category_data[0],category_data[1], category_tree_id)
        if (category_data[0] and len(category_data[0]) > 0) and (category_data[1] and len(category_data[1]) > 0):
            return category_data
    
    def check_or_generate_inventory_location(self,headers,logger=logging.getLogger("app")):
        """ Checks if there is an inventory location and if not creates one, overall returns inventory_id
        
        Keyword arguments:
        argument -- description
        Return: return_description
        """
        logger.info("Checking inventory location")
        inventory_resp = make_safe_request(
            method="GET",
        url=f"https://api.ebay.com/sell/inventory/v1/location",
        logger=logger,
        headers=headers,

        )
       
        if not inventory_resp or not inventory_resp.ok:
            logger.error(f"Failed to get inventory location: {inventory_resp.status_code} {inventory_resp.text if inventory_resp else 'No response'}")
            raise EbayAPIError(f"Failed to get inventory location: {inventory_resp.status_code if inventory_resp else 'No response'} {inventory_resp.text if inventory_resp else 'No response'}")
        random_key = randint(4,500) # TESTING DONT FORGET TO REMOVE THIS LOGIC


            
        ic(inventory_resp.json()['total'])
        logger.info(f"Found a total of : {inventory_resp.json()['total']} locations")
        if inventory_resp.json()['total'] < 1: # RETURN THIS TO ONE AFTER TESTING
            print("No locations found. Creating one.")
            logger.info("No locations found. Creating one.")
            inventory_data_create = {
            "location": {
                "address": {
                    "city": "Perth",
                    "stateOrProvince": "WA",
                    "country": "AU",
                    "postalCode": "6000"
                }
            },
            "name": f"location{random_key}",
            "merchantLocationStatus": "ENABLED",
            "merchantLocationKey": f"location{random_key}",
            "locationTypes": [
                "WAREHOUSE"
            ] # THIS IS PLACEHOLDER TEST DATA!
        }
            inventory_create_resp = make_safe_request(
                method="POST",
                url=f"https://api.ebay.com/sell/inventory/v1/location/location{random_key}",
                logger=logger,
                headers=headers,
                json=inventory_data_create
            )
            if not inventory_create_resp or not inventory_create_resp.ok:
                logger.error(f"Failed to create inventory location: {inventory_create_resp.status_code if inventory_create_resp else 'No response'} {inventory_create_resp.text if inventory_create_resp else 'No response'}")
                raise EbayAPIError("Failed to create inventory location")
            ic(inventory_create_resp.status_code)
            logger.info(f"Received back inventory creation response with code {inventory_create_resp.status_code}")
            inventory_id = f"location{random_key}" # DEFAULT PLACEHOLDER
        else: # use the first one
            logger.info(f"Found {inventory_resp.json()['total']} locations, using the first one.")
            inventory_id = inventory_resp.json()['locations'][0].get("merchantLocationKey")
        logger.info(f"Using inventory location: {inventory_id}")
        return inventory_id
    
    def publish_sku(self,sku,listing_info,headers,logger=logging.getLogger("app")):
        """
        Publish SKU to eBay inventory
        """
        for attempt in range(3):
            logger.info(f"Publishing SKU {sku}, attempt {attempt + 1}")
            sku_resp = make_safe_request(
                method="PUT",
                url=f"https://api.ebay.com/sell/inventory/v1/inventory_item/{sku}",
                logger=logger,
                headers=headers,
                json=listing_info
            )
            if sku_resp and sku_resp.ok:
                ic(sku_resp.status_code)
                logger.info(f"SKU {sku} published successfully with status code {sku_resp.status_code}")
                return sku_resp
            time.sleep(2 ** attempt)
        logger.error(f"Failed to publish SKU {sku} after 3 attempts: {sku_resp.status_code if sku_resp else 'No response'} {sku_resp.text if sku_resp else 'No response'}")
        raise EbayAPIError(f"Failed to publish SKU {sku} after 3 attempts")

    def create_offer(self,create_offer_info,headers,logger=logging.getLogger("app")):
        create_offer_response = make_safe_request(method="POST",
                                                url=f"https://api.ebay.com/sell/inventory/v1/offer", 
                                                logger=logger,
                                                headers=headers,
                                                json=create_offer_info
        )
        if not create_offer_response or not create_offer_response.ok:
            logger.error(f"Failed to create offer: {create_offer_response.status_code if create_offer_response else 'No response'} {create_offer_response.text if create_offer_response else 'No response'}")
            raise EbayAPIError("Failed to create offer")
        ic(create_offer_response.status_code)
        offer_id = create_offer_response.json().get("offerId")
        ic(offer_id)

        # verify correct offer creation
        offer_check_response = make_safe_request(method="GET",
            logger=logger,
            url=f"https://api.ebay.com/sell/inventory/v1/offer/{offer_id}", 
            headers=headers
        )
        if offer_check_response and offer_check_response.ok:
            ic("Offer exists check passed")
        else:
            logger.error(f"Error while verifying offer creation: {offer_check_response.status_code if offer_check_response else 'No response'} {offer_check_response.text if offer_check_response else 'No response'}")
            raise EbayAPIError("Error while verifying offer creation")
        if offer_check_response.status_code == 200:
            ic("Offer created successfully")
        else:
            ic(f"Error while creating offer: {offer_check_response.status_code}: {offer_check_response.text}")
            logger.error(f"Error while creating offer: {offer_check_response.status_code}: {offer_check_response.text}")
        return offer_id
    
    def fill_aspects(self,required_aspects,listing_info,specifications,logger=logging.getLogger("app")):
        specs_lower = {k.lower().strip() :v for k,v in specifications.items()}
        for aspect in required_aspects:
            aspect_name = aspect.get("localizedAspectName") # This is required, so we're filling it one way or another.
            aspect_mode = aspect.get("aspectMode","FREE_TEXT")
            aspect_required = aspect['aspectConstraint'].get("aspectRequired", False)
            logger.info(f"Aspect name: {aspect_name}, mode: {aspect_mode}, required: {aspect_required}")
            aspect_example_values = [val.get("localizedValue") for val in aspect.get("aspectValues",[])]
            
            final_choice = "Does not Apply"
            confidence = "None"

            if aspect_name in listing_info['product'].get("aspects",{}).keys():
                if listing_info['product'].get('aspects').get(aspect_name) and listing_info['product'].get('aspects').get(aspect_name) != [None]: 
                    

                    logger.info(f"Skipping {aspect_name} as it's already set with value {listing_info['product'].get('aspects').get(aspect_name)}.")
                    continue

            if aspect_name.lower() == "brand":
                final_choice = listing_info['product'].get("brand")
                ic(f"Brand specific final_choice: {final_choice}")
                listing_info['product']['aspects'][aspect_name] = [final_choice]
                logger.info(f"Set aspect {aspect_name} to value {final_choice} with confidence {confidence}")
                confidence = "high"
                continue
            if aspect_name.lower() == "model":
                final_choice = listing_info['product'].get("mpn", "Generic")
                ic(f"Model specific final_choice: {final_choice}")
                listing_info['product']['aspects'][aspect_name] = [final_choice]
                logger.info(f"Set aspect {aspect_name} to value {final_choice} with confidence {confidence}")
                confidence = "high"
                continue
           
            if aspect_name.lower() in specs_lower:
                aspect_value_to_set = specs_lower[aspect_name.lower().strip()]
                if aspect_mode == "FREE_TEXT":
                    final_choice = aspect_value_to_set
                    confidence = "high"
                elif aspect_example_values:
                    closest_value_match = fuzzy_match(aspect_value_to_set,aspect_example_values)
                    if closest_value_match:
                        final_choice = closest_value_match
                        confidence = "medium"
                    else:
                        # nothing we dk anything
                        confidence = "skip, no value match (1)"
            else:
                ic(f"Not there directly, aspect_name: {aspect_name.lower()} ------------------- {specs_lower.keys()}")
                logger.info(f"Not there directly, aspect_name: {aspect_name.lower()} ------------------- {specs_lower.keys()}")

                closest_name_match = fuzzy_match(aspect_name.lower(),specs_lower.keys())

                if closest_name_match:
                    aspect_value_to_set = specs_lower[closest_name_match]
                    if aspect_mode == "FREE_TEXT":
                        final_choice = aspect_value_to_set
                        confidence = "high"
                    elif aspect_example_values:
                        closest_value_match = fuzzy_match(aspect_value_to_set,aspect_example_values)
                        if closest_value_match:
                            final_choice = closest_value_match
                            confidence = "medium"
                        else:
                            # nothing we dk anything
                            confidence = "skip, no value match"
                    else:
                        # nothing we dk anything
                        confidence = "skip, no example values at all"
                else:
                    # no name match
                    confidence = "skip, couldn't match name"
            # if "skip" in confidence:
            #     logger.error(f"Failed to set aspect {aspect_name} to value {final_choice} with confidence {confidence}")
            #     continue
            if aspect_required and final_choice == "Does not Apply" or not final_choice:
                logger.warning("Aspect is required but not set, defaulting to generic or one of the values")
                if aspect_mode == "FREE_TEXT":
                    final_choice = "Generic"
                elif aspect_example_values:
                    final_choice = aspect_example_values[0]
                    logger.warning(f"Aspect is required but not set, defaulting (randomly) to {final_choice}")
            listing_info['product']['aspects'][aspect_name] = [final_choice]
            logger.info(f"Set aspect {aspect_name} to value {final_choice} with confidence {confidence}")


        ic(listing_info['product']['aspects'])
        return listing_info
    def publish_product(self,ebay_data,logger=logging.getLogger("app")):
        listing_info = ebay_data.get("listing_info")
        create_offer_info = ebay_data.get("create_offer_info")
        specifications = ebay_data.get("specifications",{})
        ic(create_offer_info)

        if not listing_info or not create_offer_info or not specifications:
            logger.error(f"Missing listing / create info, {listing_info, create_offer_info}")
            raise EbayAPIError("Missing listing / create info")
        
     
        # we generate it
        category = self.get_category_id_for_product(marketplace_id=create_offer_info['marketplaceId'],product_name=listing_info['product']['title'])
        if category[0] and len(category[0]) > 0:
            create_offer_info['categoryId'] = category[0]
            # set the type to the category name
            listing_info['product']['aspects']['Type'] = [category[1]] if category[1] else ["Item"]
        category_tree_id = category[2]
        logger.info(f"Final categoryId: {category[0], category[1]}")

        sku = listing_info.get("sku")
        logger.info(f"Received product with the following data: {listing_info}")
        # THIS IS JUST FOR TESTING REMOVE THIS IN PRODUCTION, IM DOING THIS TO BE ABLE TO ADD DUPS
        sku = f"{sku}"

        if not sku:
            logger.error(f"Missing sku, {listing_info}")
            raise EbayAPIError("Missing sku")
        
        listing_info.pop("sku",None)
        create_offer_info['sku'] = sku

        t = self.get_access_token()
        headers = {
        "Authorization": f"Bearer {t}",
        "Content-Language": "en-AU",
        "Content-Type": "application/json"
    }
        # Aspects
        logger.info(f"Filling aspects for category id {category[1]}")
        required_aspects = self.get_aspects_for_category(category_tree_id=category_tree_id,category_id=create_offer_info['categoryId'])
        listing_info = self.fill_aspects(required_aspects=required_aspects,listing_info=listing_info,specifications=specifications,logger=logger)

        # ToDo: Add policy logic




        # create inventory
        inventory_id = self.check_or_generate_inventory_location(headers=headers,logger=logger)
        logger.info(f"Inventory ID: {inventory_id}")
        create_offer_info['merchantLocationKey'] = inventory_id

        # create SKU
        sku_response = self.publish_sku(sku=sku,listing_info=listing_info,headers=headers,logger=logger)
        ic(sku_response.status_code)

        if not sku_response or not sku_response.ok:
            logger.error(f"Failed to create SKU: {sku_response.status_code} {sku_response.text if sku_response else 'No response'}")
            raise EbayAPIError("Failed to create SKU")
        logger.info(f"Offer payload check: marketplaceId={create_offer_info.get('marketplaceId')}, "
            f"merchantLocationKey={create_offer_info.get('merchantLocationKey')}, "
            f"categoryId={create_offer_info.get('categoryId')}")
        ic(f"Offer payload check: marketplaceId={create_offer_info.get('marketplaceId')}, "
            f"merchantLocationKey={create_offer_info.get('merchantLocationKey')}, "
            f"categoryId={create_offer_info.get('categoryId')}")


        # create offer
        offer_id = self.create_offer(create_offer_info,headers,logger)
        logger.info(f"Offer ID: {offer_id}")
        ic(f"Offer ID: {offer_id}")
        
        logger.info(f"Publishing offer now... with data: {create_offer_info}")
        # publish offer, FINAL!
        logger.info(f"Publishing offer ID: {offer_id}, ebay_data: {ebay_data}")
        try:
            publish_offer_response = make_safe_request(method="POST",
            logger=logger,
            url=f"https://api.ebay.com/sell/inventory/v1/offer/{offer_id}/publish",
            headers=headers
        )
        except Exception as e:
            logger.error(f" (offer data below) Exception while publishing offer ID {offer_id}: {str(e)}")
            ic(f" (offer data below) Exception while publishing offer ID {offer_id}: {str(e)}")
            ic(create_offer_info)
            logger.info(create_offer_info)
            logger.info(listing_info)
            raise EbayAPIError(f"Exception while publishing offer ID {offer_id}: {str(e)}")
        if publish_offer_response and publish_offer_response.json():
            if publish_offer_response.json().get("errors"):
                logger.error(f"Failed to publish offer: {publish_offer_response.json()}")
                raise EbayAPIError("Failed to publish offer: see logs for details")
        else:
            logger.error(f"Failed to publish offer: {publish_offer_response.status_code if publish_offer_response else 'No response'} {publish_offer_response.text if publish_offer_response else 'No response'}")
            raise EbayAPIError("Failed to publish offer: see logs for details")
        ic(publish_offer_response.status_code)
        ic(publish_offer_response.text)
        ic(publish_offer_response.json())
        ic(offer_id)

        return publish_offer_response

        
        
