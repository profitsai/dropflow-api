import asyncio
from json import dump
from errors import AmazonScrapeError
from pprint import pprint
import random
import traceback
from bs4 import BeautifulSoup
from curl_cffi import AsyncSession
from icecream import ic
import logging
from dotenv import load_dotenv
from utils import clean, log_errors, timeit
from scrapers import scrape_html, alterlab_scrape_amazon
from jinja2 import Environment, FileSystemLoader
import re
import os
load_dotenv()




class AmazonScraper:
    def __init__(self, urls, logger=logging.getLogger("app")):
        self.urls = urls
        self.logger = logger
        self.set_proxy()
        self.set_jinja_env()

    def set_proxy(self):
        # DataImpulse residential proxy
        self.proxy = {
            "server": os.environ.get("PROXY_HOST", "gw.dataimpulse.com") + ":" + os.environ.get("PROXY_PORT", "823"),
            "username": os.environ.get("PROXY_USER"),
            "password": os.environ.get("PROXY_PASS")
        }

    def set_jinja_env(self):
        current_path = os.path.dirname(os.path.abspath(__file__))
        templates_path = os.path.join(current_path, "..", "ebay_descriptions")
        jinja_env = Environment(
            loader=FileSystemLoader(templates_path),
            autoescape=False # Disable autoescaping for HTML content
        )
        self.jinja_env = jinja_env
    
    def generate_sku_from_asin(self, asin:str, user=None):
        # Generate a SKU based on the ASIN and user information
        # This is a placeholder implementation until user logins
        return f"AMZ_{asin}"
    def generate_sku_from_title(self, title:str, user=None):
        # Generate a SKU based on the title and user information
        # This is a placeholder implementation until user logins
        sanitized_title = re.sub(r'[^A-Za-z0-9]+', '', title)  # Remove non-alphanumeric characters
        return f"AMZ_{sanitized_title[:10].upper()}"  # Use first 10 characters of sanitized title
    def extract_asin(self, url):
        """
        Extracts the 10-character ASIN from a variety of Amazon URL formats.
        """
        # Regex looks for /dp/ OR /gp/product/ followed by exactly 10 alphanumeric chars
        match = re.search(r"(?:/dp/|/gp/product/)([A-Z0-9]{10})", url)
        if match:
            return match.group(1)
        return None
    
    def _scrape_html(self, html,url):

        return scrape_html(html, url, logger=self.logger)
    
    async def _apply_html_description(self,res, store_name, title, item_specifics, description, main_image_link, logger=logging.getLogger(__name__)):
        jinja_template = self.jinja_env.get_template("1.html")
        item_specifics_li = "\n".join([
            f"<li><strong>{spec_name}:</strong> {spec_value}</li>"
            for spec_name, spec_value in item_specifics.items()
        ])
        item_sepcifics_html = f"""
        <ul>
          {item_specifics_li}
        </ul>
        

"""
        pprint(item_sepcifics_html)
        formatted_html = jinja_template.render(
            store_name=store_name,
            title=title,
            item_specifics=item_sepcifics_html  ,
            description=description,
            main_image_with_tag=f"<img src='{main_image_link}' class='img-responsive' alt='Main Image' />",
             
        )
        res['description'] = clean(formatted_html)
        return res


    @log_errors
    @timeit
    async def _curl_scrape(self, url:str,session:AsyncSession, semaphore, logger=logging.getLogger(__name__) , **kwargs):

        # DataImpulse format: username-country-au for Australia targeting
        session_id = f"{random.randint(100000, 999999)}"
        current_username = f"{self.proxy['username']}-country-au-session-{session_id}"
        proxy_url = f"http://{current_username}:{self.proxy['password']}@{self.proxy['server']}"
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
                    
                        return self._scrape_html(html, url)
            
                    logger.warning(f"Attempt {attempts} failed for {url} with status code {req.status_code}. Retrying...")
                except Exception as e:
                    logger.error(f"Attempt {attempts} encountered an error for {url}: {str(e)}. Retrying... (full traceback below)")
                    traceback.print_exc()
                    logger.error(traceback.format_exc())
                
                attempts += 1
                await asyncio.sleep(2 ** attempts + random.random())  # exponential backoff
            logger.error(f"All attempts failed for {url}.")
            raise AmazonScrapeError(f"Failed to scrape {url} after multiple attempts.")
    
    
    async def scrape(self):
        urls = self.urls
        self.logger.info(f"Starting scrape for {len(urls)} URLs.")
        # Stage 1: Curl Scrape with concurrency control
        semaphore = asyncio.Semaphore(7)  # limit to 7 concurrent requests
        async with AsyncSession() as session:
            tasks = [
                self._curl_scrape(url, session, semaphore, self.logger) 
                for url in urls
            ]
            results = await asyncio.gather(*tasks, return_exceptions=True)
            



        # Stage 2: External API scrape for failed URLs
        errored_urls = [self.urls[idx] for idx, res in enumerate(results) if isinstance(res, Exception)]
        self.logger.info(f"External API scrape needed for {len(errored_urls)} URLs.")
        

    
        if errored_urls:
            for err_url in errored_urls:
                try:
                    self.logger.info(f"Retrying failed scrape with external API (Alterlab): {err_url}")
                    ic(f"Retrying failed scrape with external API (Alterlab): {err_url}")
                    results.append(alterlab_scrape_amazon(
                        err_url,
                        self.logger
                    ))
                except Exception as e:
                    self.logger.error(f"External API scrape also failed for {err_url}: {str(e)}", extra={"trace_id": None})
                    self.logger.error(traceback.format_exc())
                    results.append(e)

        results = [res for res in results] # we will return the erorrs since it gets filtered upstream at app.py
        self.logger.info(f"Scraping completed for all URLs.")
        pprint(results)

        # Stage 3: Apply HTML Descriptions
        description_tasks = [
            self._apply_html_description(
                res=res,
                store_name=res.get("seller_name","eBay Seller"), # we should later retreive this from user profile
                title=res.get("title",""),
                item_specifics=res.get("specifications",[]),
                description=res.get("description",""),
                main_image_link=res.get("image_urls", [None])[0] if res.get("image_urls") else None,
                logger=self.logger
            )
            for res in results if not isinstance(res, Exception)
        ]

        # These are the final results with descriptions applied, ONLY for successful scrapes
        description_results = await asyncio.gather(*description_tasks, return_exceptions=True) 

        return description_results

        


       

        


if __name__ == "__main__":
    urls = [
"https://www.amazon.com.au/Trout-Magnet-Original-152-Piece-Kit/dp/B000ZKZD5M/"
      
    ]
    az_sc = AmazonScraper(
        urls=urls,
        logger=logging.getLogger("amazon_scraper")
    )
    product_data_list = asyncio.run(az_sc.scrape())
    with open("alterlab.json","w") as f:
        dump(product_data_list, f, indent=4)   