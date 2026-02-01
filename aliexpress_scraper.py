



import asyncio
from pprint import pprint
import json
import time
import hashlib
import requests
from urllib.parse import urlparse, urlencode, parse_qsl
import re
from playwright.async_api import async_playwright
from utils import make_safe_request
from dotenv import load_dotenv
from curl_cffi import requests as curl_requests
import os
load_dotenv()
proxy = {
    "server":"proxy.smartproxy.net:3120",
    "username":os.environ.get("usernamep"),
    "password":os.environ.get("password")
}

proxy['username'] = f"{proxy['username']}_area-GB_life-5_session-ali1208"

def extract_json(resp_text):
    pattern = r"mtopjsonp\d+\(({.*?})\)"
    match = re.search(pattern, resp_text, re.DOTALL)
    if match:
        json_str = match.group(1)
        return json.loads(json_str)





def increment_page_number(url, increment=1):
    original_url = url
    current_page_num = re.search(r"currentPage%22%3A(\d+)%", original_url, re.DOTALL)
    if current_page_num:
        current_page_num = int(current_page_num.group(1))
        print(f"Current page number: {current_page_num}")
        new_page_num = current_page_num + increment
        new_url = re.sub(
            r"currentPage%22%3A\d+%",
            f"currentPage%22%3A{new_page_num}%",
            original_url
        )
        
        print(f"Incremented page number from {current_page_num} to {new_page_num}")
        print(f"New URL: {new_url}")
        return new_url
    else:
        print("No currentPage parameter found in the URL.")
        return original_url
    
     
    






def query_page(original_url, cookies,headers):
    parsed = urlparse(original_url)
    token = cookies["_m_h5_tk"].split("_")[0] # get token
    t = str(int(time.time() * 1000)) # generate NEW timestamp
    pairs = parse_qsl(
        parsed.query,
        keep_blank_values=True
    )
    app_key = next(v for k, v in pairs if k == "appKey")
    data = next(v for k, v in pairs if k == "data")
    data_copy = next(v for k, v in pairs if k == "data") # to avoid modifying original data
    page_num = json.loads(data_copy).get("currentPage", "NA")
    print(  f"Querying page number: {page_num}")
    sign_src = f"{token}&{t}&{app_key}&{data}"
    sign = hashlib.md5(sign_src.encode()).hexdigest()
    new_pairs = []
    for k, v in pairs:
        if k == "t":
            new_pairs.append(("t", t))
        elif k == "sign":
            new_pairs.append(("sign", sign))
        else:
            new_pairs.append((k, v))
    new_query = urlencode(new_pairs, doseq=True)
    new_url = f"{parsed.scheme}://{parsed.netloc}{parsed.path}?{new_query}"
    resp = curl_requests.get(
        new_url,
        cookies=cookies,
        headers={
            
            "Referer": "https://www.aliexpress.com/",
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/",
            "Accept": "*/*",
            "Accept-Language": "en-GB,en;q=0.9",
        },
        timeout=60,
        impersonate="chrome110",
    )
    print(resp.status_code)
    print(resp.text[:500])
    json_data = extract_json(resp.text)
    
    pprint(json_data)
    with open(f"mtop_response_page_{page_num}.json", "w", encoding="utf-8") as f:
        json.dump(json_data, f, ensure_ascii=False, indent=2)
    return resp





async def extract_token_and_cookies(store_id):
    captured = {}
    store_url = f"https://www.aliexpress.com/store/{store_id}"
    store_items_url = f"https://aliexpress.com/store/{store_id}/pages/all-items.html?shop_sortType=bestmatch_sort"

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=False, proxy=proxy)
        context = await browser.new_context(
            locale="en-GB",
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/237.84.2.178 Safari/537.36",
            timezone_id="Europe/London",
           
            


        ) # we  will do this to AVOID getting redirected to an arabic version of the site
        context.set_default_navigation_timeout(60000)
        await context.add_cookies([
    {
        "name": "aep_usuc_f",
        "value": "site=glo&c_tp=USD&region=UK&b_locale=en_GB",
        "domain": ".aliexpress.com",
        "path": "/",
    },
    {
        "name": "aep_usuc_f",
        "value": "site=glo&c_tp=USD&region=UK&b_locale=en_GB",
        "domain": ".aliexpress.us",
        "path": "/",
    },
]) # site=glo&ga_saved=yes&c_tp=GBP&x_alimid=7123971227&isb=y&region=UK&b_locale=en_US&ae_u_p_s=2


        page = await context.new_page()
        await page.goto("https://www.aliexpress.com", wait_until="domcontentloaded", timeout=45000)
        await page.wait_for_timeout(8000)
        await page.goto(store_url, wait_until="domcontentloaded", timeout=45000)
        await page.wait_for_timeout(3097)
        async def on_response(response):
            if "mtop.ae.shop.search.product.group" in response.url:
                print(f"Found request: {response.url}")
                captured['url'] = response.url
                captured['headers'] = response.headers
                captured['cookies'] = await context.cookies()
                print("Captured request:", response.url)

        page.on("response", on_response)
        await page.goto(store_items_url, wait_until="domcontentloaded", timeout=45000)
        await page.wait_for_timeout(3918)
        redirects = 0
        retry_delay = 3
        while ("all-items" not in page.url) and 'url' not in captured and redirects < 4:
            if page.url == store_items_url:
                break
            print(f"Redirected to {page.url} instead of {store_items_url}")
            await page.goto(store_items_url, wait_until="domcontentloaded", timeout=45000)
            
            await page.wait_for_timeout(max(retry_delay * 1000, 60000))
            redirects+=1
            retry_delay *= 2
        # wait to ensure the request is captured



        await asyncio.sleep(6)
        retries = 0
        while retries < 3:
            if not captured.get('url'):
                print("Request not captured yet, reloading the page to try again...")
                await page.reload(wait_until="domcontentloaded", timeout=45000)
                await page.wait_for_timeout(2984)
            else:
                break
            retries += 1
       
        return captured



async def main():
    store_id = "1103206627"
    captured = await extract_token_and_cookies(store_id)
    print("Captured data url :", captured['url'])
    cookies = {c['name']: c['value'] for c in captured['cookies']}
    headers = captured['headers']

    resp = query_page(
        original_url=captured['url'],
        cookies=cookies,
        headers=headers
    )
    # # Increment page number and query again
    # new_url = increment_page_number(captured['url'], increment=1)
    # resp = query_page(
    #     original_url=new_url,
    #     cookies=cookies,
    #     headers=headers
    # )

asyncio.run(main())