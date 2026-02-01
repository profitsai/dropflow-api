
import random
from icecream import ic
from pprint import pprint

# Playwright is optional - only needed for some scraping methods
sync_playwright = None
playwright_timeout = TimeoutError  # fallback to built-in
try:
    from playwright.sync_api import sync_playwright, TimeoutError as playwright_timeout
except ImportError:
    pass
import logging
import os
from dotenv import load_dotenv
from curl_cffi.requests import AsyncSession
import traceback
from bs4 import BeautifulSoup
import asyncio
import time
from utils import log_errors, query_ai, timeit, clean
import re
import unicodedata
from errors import AmazonScrapeError

# Alterlab is optional backup scraper
AlterLab = None
AlterLabError = Exception
try:
    from alterlab import AlterLab, AlterLabError
except ImportError:
    pass

load_dotenv()
# TESTING PLAYGROUND


# delete the old html files (ONLY used in testing for debugging)
# user_input = input("Delete (Y/N): ")
# if "y" in user_input.lower():
#     for file in os.listdir(os.path.dirname(os.path.abspath(__file__))):
#         if file.startswith("curl") or file.startswith("play") or file.endswith(".png"):
#             os.remove(os.path.join(os.path.dirname(os.path.abspath(__file__)), file))
# #####




# logger = logging.getLogger(__name__)
# logger.setLevel("INFO")
# log_file = os.path.join(os.path.dirname(os.path.abspath(__file__)), "test_app.log")
# file_handler = logging.FileHandler(log_file)
# file_handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s", datefmt="%Y-%m-%d %H:%M:%S"))
# logger.addHandler(file_handler)
# logger.info("--------------------------------------------Start-------------------------------------------")
# logger.info("--------------------------------------------Start-------------------------------------------")
# logger.info("--------------------------------------------Start-------------------------------------------")

proxy = {
    "server":"proxy.smartproxy.net:3120",
    "username":os.environ.get("usernamep"),
    "password":os.environ.get("password")
}
alterlab_api_key = os.environ.get("alterlab_api_key")

alterlab_client = None
if AlterLab and alterlab_api_key:
    alterlab_client = AlterLab(api_key=alterlab_api_key, max_retries=4, retry_delay=2)






def generate_sku_from_asin(asin:str,user=None):
    # Generate a SKU based on the ASIN and user information
    # This is a placeholder implementation until user logins
    return f"AMZ_{asin}"
def generate_sku_from_title(title:str,user=None):
    # Generate a SKU based on the title and user information
    # This is a placeholder implementation until user logins
    sanitized_title = re.sub(r'[^A-Za-z0-9]+', '', title)  # Remove non-alphanumeric characters
    return f"AMZ_{sanitized_title[:10].upper()}"  # Use first 10 characters of sanitized title

def extract_asin(url):
    """
    Extracts the 10-character ASIN from a variety of Amazon URL formats.
    """
    # Regex looks for /dp/ OR /gp/product/ followed by exactly 10 alphanumeric chars
    match = re.search(r"(?:/dp/|/gp/product/)([A-Z0-9]{10})", url)
    if match:
        return match.group(1)
    return None


def scrape_html(html,url, logger=logging.getLogger(__name__)):
    product_data = {}
    product_data['amazon_url'] = url.split("?")[0]
    soup = BeautifulSoup(html,"lxml")
    # implement later if needed
    if not soup:
        logger.error(f"Failed to parse HTML for {url}")
        raise AmazonScrapeError(f"Failed to parse HTML for {url}")
    # get the container first so that we don't match other span tags
    container = soup.select_one("#ppd")
    if not container:
        logger.error(f"Failed to find product container for {url}")
        raise AmazonScrapeError(f"Failed to find product container for {url}")
    # product title
    title_tag = container.select_one("#productTitle")
    title = title_tag.get_text(strip=True) if title_tag else None

    page_text = soup.select_one("body").get_text(strip=True)

    # availability 
    body_text = container.get_text(" ",strip=True)
    if body_text:
        pass # we used to lowercase it but now we don't to avoid messing with brand names
    else:
        logger.warning(f"Body text is empty for {url}")

    in_stock = "currently unavailable" not in body_text.lower() and "out of stock" not in body_text.lower()
    
    if not in_stock:
        start_index = body_text.lower().find("currently unavailable") if "currently unavailable" in body_text.lower() else body_text.lower().find("out of stock")
        end_index = start_index + 150
        logger.warning(f"Product is currently unavailable: {url}, {title}. details below")
        logger.warning(f"Body text: {body_text[start_index:end_index]}")
        logger.warning(f"Product is currently unavailable: {url}, {title}. details above")


    # now price
    price_tag = container.select_one("span.a-price-whole")
    price_whole = price_tag.get_text(strip=True) if price_tag else 0
    if price_whole:
        price_whole = price_whole.rstrip(".").replace(",","") # replace commas in thousands

    price_tag_d = container.select_one("span.a-price-fraction")
    price_decimal = price_tag_d.get_text(strip=True) if price_tag_d else 0
    # currency
    currency_tag = container.select_one("span.a-price-symbol")
    currency_symbol = currency_tag.get_text(strip=True) if currency_tag else "$" # default
    # convert symbol to code
    currency_map = {
        "$":"AUD",
        "AU$":"AUD",
        "US$":"USD",
        "£":"GBP",
        "€":"EUR"
    }
    currency = currency_map.get(currency_symbol,"AUD")

    # get the image
    image_urls = []
    gallery_tag = soup.select("#altImages ul li img") or []
    ic(len(gallery_tag))

    for img in gallery_tag:

        if len(image_urls) >=6:
            break

        if img.get("src"):
            hd_src = re.sub(r'\._AC_.*?_\.', '.', img.get("src"))
            if hd_src not in image_urls and not hd_src.endswith(".gif"):
                image_urls.append(hd_src)
    
   
   


    # product description
    description_tag = soup.select_one("#productDescription") # sometimes description is outside the main container
    if not description_tag:
        description_tag = container.select_one("#feature-bullets")
        if description_tag:
            desc_text = description_tag.get_text(strip=True)
            # clean up the bullet points
            desc_text = re.sub(r'[\u2022\u00B7]', '\n- ', desc_text)  # Replace bullet characters with hyphen and space
            description_tag.string = desc_text  # Update the tag's string with cleaned text


    description = description_tag.get_text(strip=True) if description_tag else title # if there is no description, fallback to product title

    # extract ASIN and create SKU
    asin = extract_asin(url)
    if asin:
        sku = generate_sku_from_asin(asin)
       
    else:
        logger.warning(f"Could not extract ASIN from URL: {url}, {title}, generating SKU from title instead.")
        sku = generate_sku_from_title(title)

    # try to get the brand using multiple methods
    brand_pattern = r'Visit the (.*?) Store' 
    brand_match = re.search(brand_pattern, page_text)

    brand_link_tag = soup.select_one("a#bylineInfo")

    if brand_match:
        brand = brand_match.group(1).strip()
        method = "Visit Store Regex"
        logger.info(f"Extracted {brand} from {title} using {method}")
        print(f"Extracted {brand} from {title} using {method}")
    elif brand_link_tag: # try the 2nd method

        brand = brand_link_tag.get_text(strip=True)

        if "brand" in brand.lower():
            brand = brand.split("Brand:")[-1].strip()

        method = "HTML link extraction"
        logger.info(f"Extracted {brand} from {title} using {method}")
        print(f"Extracted {brand} from {title} using {method}")
    else:
        logger.warning(f"Could not extract brand from {title}, using generic brand.")

        brand = "Generic"
        method = "fallback"
    
    # MPN / model item number
    prod_details_table = soup.select_one("#prodDetails")
    prod_details_table_alt = soup.select_one("#detailBulletsWrapper_feature_div")
    mpn = None
    extra_data = {}
    if prod_details_table:
        ic("in prod_details_table main")
        rows = prod_details_table.select("tr")
        for row in rows:
            header = row.select_one("th")
            value = row.select_one("td")
            if header and value: 
                header_text = header.get_text(strip=True).lower()
                if "model" in header_text or "mpn" in header_text or "item model number" in header_text:
                    mpn = value.get_text(strip=True)
                  
                extra_data[header_text] = value.get_text(strip=True)

    elif prod_details_table_alt:
        lis = prod_details_table_alt.select("li")
        for li in lis:
            li_text = li.get_text(strip=True).lower()
            if "item model number" in li_text or "model" in li_text or "mpn" in li_text:
                parts = li_text.split(":")
                if len(parts) == 2:
                    mpn = parts[-1].strip()
            # also add all details to extra_data
            parts = li_text.split(":")
            if len(parts) == 2:
                extra_data[parts[0].strip().lower()] = parts[1].strip()






    # map the data
    product_data['title'] = (title)
    product_data['in_stock'] = (in_stock)
    product_data['auto_list'] = in_stock  # set auto_list to True if in stock
    product_data['price'] = f"{price_whole}.{price_decimal}"
    product_data['currency'] = currency
    product_data['image_urls'] = image_urls
    product_data['description'] = description
    product_data['sku'] = sku
    product_data['brand'] = brand
    product_data['brand_method'] = method
    product_data['mpn'] = mpn if mpn else asin
    product_data['specifications'] = extra_data

    for key, value in list(product_data.items()):
        if not value:
            continue
      
       
        if isinstance(value,dict):
            cleaned = {}
            for k,v in list(value.items()):
              
                cleaned[clean(k)] = clean(v) if v else v
            product_data[key] = cleaned
        else:
            product_data[key] = clean(value)

    ic(product_data)
    if product_data['price'] == "0.0" and in_stock: # product is in_stock but price is 0, probably an error while scraping, log it
        logger.warning(f"Product is in stock but price is 0: {url}, {title}.")
        
 
        raise AmazonScrapeError(f"Product is in stock but price is 0: {url}, {title}.")
   

    return product_data




@log_errors
@timeit
async def curl_scrape(url:str,session:AsyncSession, semaphore, logger=logging.getLogger(__name__) , **kwargs):

    current_username = f"{proxy['username']}_area-AU_life-5_session-ov8qrjFH7lf"
    proxy_url = f"http://{current_username}:{proxy['password']}@{proxy['server']}" # needs a different format than playwright
    formatted_proxy = {
        "http": proxy_url,
        "https": proxy_url
    }
    async with semaphore:
        attempts = 1
  
        while attempts < 4:
            try:
                req = await session.get(
                url,
                impersonate="chrome124",
                proxies=formatted_proxy,
                timeout=60
            )
                if req.status_code == 200:
                    html = req.text
                   
                    return scrape_html(html, url, logger)
        
                logger.warning(f"Attempt {attempts} failed for {url} with status code {req.status_code}. Retrying...")
            except Exception as e:
                logger.error(f"Attempt {attempts} encountered an error for {url}: {str(e)}. Retrying... (full traceback below)")
                traceback.print_exc()
                logger.error(traceback.format_exc())
            
            attempts += 1
            await asyncio.sleep(2 ** attempts + random.random())  # exponential backoff
        logger.error(f"All attempts failed for {url}.")
        raise AmazonScrapeError(f"Failed to scrape {url} after multiple attempts.")
    

async def batch_scrape_amazon(urls, logger=logging.getLogger(__name__), method="curl"):
    semaphore = asyncio.Semaphore(6)  # limit to 6 concurrent requests
    if method == "curl":
        async with AsyncSession() as session:
            tasks = [
                curl_scrape(url, session, semaphore, logger) for url in urls
            ]
            results = await asyncio.gather(*tasks, return_exceptions=True)
    
    return results


@timeit
def alterlab_scrape_amazon(url:str, logger=logging.getLogger(__name__)):
    """
    Scrapes Amazon product data using Alterlab API.
    """
    try:
        logger.info(f"Scraping Amazon product via Alterlab at {url}")
        ic(f"Scraping Amazon product via Alterlab at {url}")
        resp = alterlab_client.scrape(
            url=url,
            timeout=30,
            extraction_schema={
                "type":"object",
                "properties":{
                    "title":{"type":"string"},
                    "amazon_url":{"type":"string"},
                    "in_stock":{"type":"boolean"},
                    "price":{"type":"number"},
                    "currency":{"type":"string"},
                    "image_urls":{
                        "type":"array",
                        "items":{"type":"string"}
                    },
                    "description":{"type":"string"},
                    "sku":{"type":"string"},
                    "brand":{"type":"string"},
                    "mpn":{"type":"string"},
                    "specifications":{
                        "type":"object",
                        "items":{
                            "type":"array",
                            "items":{"type":"string"}
                        }
                    }
                }
            }
        )
        
        product_data = resp.filtered_content
        product_data = {k: v for k, v in product_data.items() if "review" not in k.lower().strip()}
        product_data['amazon_url'] = resp.url
        if product_data and product_data.get("in_stock"):
            product_data['auto_list'] = product_data.get("in_stock")
        if product_data:
            if not product_data.get("mpn"):
                asin = extract_asin(url)
                product_data['mpn'] = asin
        return product_data
      
    except AlterLabError as e:
        logger.error(f"Alterlab API error scraping Amazon product at {url}: {str(e)}")
        traceback.print_exc()
        raise AmazonScrapeError(f"Alterlab API error scraping Amazon product at {url}: {str(e)}")
    except Exception as e:
        logger.error(f"Error scraping Amazon product via Alterlab at {url}: {str(e)}")
        traceback.print_exc()
        raise AmazonScrapeError(f"Error scraping Amazon product via Alterlab at {url}: {str(e)}")


@log_errors
def scrape_amazon_product(url:str, logger=logging.getLogger(__name__)):
    """
    Scrapes Amazon product data using playwright.
    
    :param url: str, Amazon product URL
    :param logger: logging.Logger, logger to log messages
    :return: dict, scraped Amazon product data
    :raises: AmazonScrapeError, if there is an error scraping Amazon product
    """
    product_data = {}
    product_data['amazon_url'] = url.split("?")[0]
    proxy_copy = proxy.copy() # to avoid modifying the global proxy dict
    if url.startswith("https://www.amazon.com.au"): #australia so we use country code
        proxy_copy['username'] = f"{proxy_copy['username']}_area-AU_life-5_session-ov8qrjFH7lf"
   
    with sync_playwright() as p:
        try:
            browser = p.chromium.launch(
                headless=True,
                proxy=proxy_copy
            )
            browser_context = browser.new_context()
            browser_context.set_default_timeout(100000)
            page = browser_context.new_page()
            page.goto(url)
            logger.info(f"visited url {url}")
            

            page.wait_for_selector("#productTitle")
            page.wait_for_selector("#ppd")
            html = page.content()
            product_data = scrape_html(html,url, logger)
        except Exception as e:
            logger.error(f"Error scraping Amazon product at {url}: {str(e)}")
            traceback.print_exc()
        finally:
            try:
                # take screenshot for debugging
                timestamp = int(time.time())
                screenshot_path = os.path.join(os.path.dirname(os.path.abspath(__file__)),f"amazon_screenshot_{timestamp}.png")
                page.screenshot(path=screenshot_path, full_page=True)
                logger.info(f"Saved screenshot to {screenshot_path}")
                browser.close()
            except Exception as e:
                pass
    return product_data



def convert_amazon_to_ebay_format(product_data:dict,**kwargs):
    description_type = kwargs.get("description_type")
    description_value = kwargs.get("description_value")
    RENAME_TITLE_PROMPT = "Rewrite this ebay title to STRICTLY LESS than 75 charachters. Maintain brand names + features. make it ~65 characters"

    DESCRIPTION_PROMPT = """Return ONLY valid HTML (no JSON, no Markdown, no code fences).
                            Do NOT escape tags or characters. No \u003C, no \n, no backslashes.
                            Keep to simple safe tags: div, h2, h3, p, ul, li, strong, em, br.
                            Inline styles are allowed but keep them minimal and readable.
                            Use only plain ASCII characters.
                            Make it clean, concise, and sales-ready.
                            make it look SLEEK, CLEAN, PROFFESIONAL AND EFFECTIVE.
                            use bullet points and other clean formatting methods.
                            HARD LIMIT TO 3900 CHARACTERS
                            """

    #### shorten title if needed
    title = product_data.get("title","No Title") # eBay title limit is 80 characters
    if len(title) > 80:
        renamed_title = query_ai(prompt=RENAME_TITLE_PROMPT,text=title,scheme={"title":"string"})
        if isinstance(renamed_title,dict) and renamed_title.get("title") and len(renamed_title.get("title")) < 80:
            print(f"Renamed title from {title} ------> {renamed_title.get('title')}")
            title = renamed_title.get("title")
        else:
            title = title[:80]

    # turn description into nice looking HTML
    description = product_data.get("description","No Description")
    if description_type == "prompt" and description_value:
        DESCRIPTION_PROMPT += f" Generate the description HTML based on this additional info (high priority): {description_value}"
        generated_description = query_ai(prompt=DESCRIPTION_PROMPT,text=f"{title, description}",scheme={"description_html":"string"})
        if isinstance(generated_description,dict) and generated_description.get("description_html"):
            print(f"Generated new description for {title} using AI prompt.")

        
            description = generated_description.get("description_html")
    elif description_type == "html" and description_value:
        description = description_value[:3900] 
    
    if len(description) > 4000:
        description = description[:4000]
    
    if not description.strip():
        description = title

    currency_to_marketplace_map = {
        "AUD":"EBAY_AU",
        "USD":"EBAY_US",
        "GBP":"EBAY_GB",
        "EUR":"EBAY_DE"
    }
    return {
        "listing_info":{
            "sku": product_data.get("sku"),
        "availability": {
            "shipToLocationAvailability": {
                "quantity": 1
            }},
        "condition": "NEW",
        "product": {
            "title": title,
            "description": description,
            "aspects": {
                "Brand": [
                    product_data.get("brand")
                ],
                "Model":[
                    product_data.get("mpn")
                ]
            },
            "brand": product_data.get("brand"),
            "mpn": product_data.get("mpn"),
            "imageUrls":product_data.get("image_urls",[])

        }},
        "create_offer_info":{
            "marketplaceId":currency_to_marketplace_map.get(product_data.get("currency"),"EBAY_AU"),
            "format": "FIXED_PRICE",
            "availableQuantity": 100,
            "listingDescription": description,
            "country":"AU", # TESTING
            "listingPolicies": {
                "fulfillmentPolicyId": "246956368026",
                "paymentPolicyId": "246956357026",
                "returnPolicyId": "246956363026"
            }, # LEAVE THESE EMPTY IN PRODUCTION, ONLY FOR TESTING
            "pricingSummary": {
                "price": {
                    "currency": product_data.get("currency"),
                    "value": product_data.get("price")
                }
            },
            "quantityLimitPerBuyer": 1,
            "includeCatalogProductDetails": True

        },
        "specifications": {**product_data.get("specifications",{})}

    }

if __name__ == "__main__":
    urls = [
       "https://amazon.com.au/Opener-ELifeApply-Stainless-Manual-Smooth/dp/B07L2P4Z6N/"]

    res = alterlab_scrape_amazon(urls[0])


    ic(res)
    pprint(res)


    
    

  
