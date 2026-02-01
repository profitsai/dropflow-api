import json
from pprint import pprint
import re
from time import time
import unicodedata
import requests
import logging
from icecream import ic
import traceback
import os
import difflib
from errors import ExternalServiceError
import inspect
import dotenv
dotenv.load_dotenv()

# Cohere is optional - only load if API key is present
co = None
try:
    import cohere
    cohere_key = os.getenv("cohere_api_key")
    if cohere_key:
        co = cohere.ClientV2(api_key=cohere_key)
except ImportError:
    pass

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

log_file = os.path.join(os.path.dirname(os.path.abspath(__file__)), "info.log")
log_file_main = os.path.join(os.path.dirname(os.path.abspath(__file__)), "main.log")
file_handler = logging.FileHandler(log_file, encoding='utf-8')
file_handler_main = logging.FileHandler(log_file_main, encoding='utf-8')

file_handler_main.setLevel(logging.WARNING)
file_handler.setFormatter(logging.Formatter("  %(asctime)s [%(levelname)s] %(message)s", datefmt="%Y-%m-%d %H:%M:%S"))
file_handler_main.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s", datefmt="%Y-%m-%d %H:%M:%S"))
logger.addHandler(file_handler)
logger.addHandler(file_handler_main)






def clean(text: str) -> str:
    """Remove all non-printable characters from a string."""
    if not isinstance(text, str):
        return text
    # remove multiples space that follow each other
    text = re.sub(r'\s+', ' ', text)
    return "".join(
        ch for ch in text
        if unicodedata.category(ch) != "Cf"
    )
def log_errors(func):
  
    def wrapper(*args, **kwargs):
        try:
            logger.info(f"Running {func.__name__}....")
         
            return func(*args, **kwargs)
        except Exception as e:
            traceback.print_exc()
            logger.error(f"Error in {func.__name__}: {str(e)}")
            logger.error(str(traceback.format_exc()))
            raise
    return wrapper


def timeit(func):
    if inspect.iscoroutinefunction(func):
        async def wrapper(*args, **kwargs):
            start_time = time()
            result = await func(*args, **kwargs)
            end_time = time()
            logger.info(f"Function {func.__name__} took {end_time - start_time:.3f} seconds to run")
            print(f"Function {func.__name__} took {end_time - start_time:.3f} seconds to run")
            return result
        return wrapper
    else:
        def wrapper(*args, **kwargs):
            start_time = time()
            result = func(*args, **kwargs)
            end_time = time()
            logger.info(f"Function {func.__name__} took {end_time - start_time:.3f} seconds to run")
            print(f"Function {func.__name__} took {end_time - start_time:.3f} seconds to run")
            return result
        return wrapper
 

def fuzzy_match(target,options,cutoff=0.75):
    matches = difflib.get_close_matches(target.lower(),[o.lower() for o in options],n=1,cutoff=cutoff)
    if matches:
        for opt in options:
            if opt.lower() == matches[0]:
                return opt
    return None

@log_errors
def query_ai(prompt,text="",scheme=""):
    if co is None:
        logger.warning("Cohere not configured - skipping AI query")
        return None
    json_only = f"Return only JSON, following this scheme format {str(scheme)}"
    try:
        resp = co.chat(
            model="command-a-03-2025",
            messages=[
                {
                "role":"user"
                ,
                "content":f"{prompt}:  {text} {json_only}"

                }
            ],
            response_format={
                "type":"json_object"
            }
        
        )
        cohere_resp = str(resp.message.content[0].text)
        json_result = json.loads(cohere_resp)
        pprint(json_result)
        return json_result
    except Exception as e:
        logger.error(f"Error in query_ai: {str(e)}")
        return None


def make_safe_request(method, url,logger=None, **kwargs):
    """
    Makes an HTTP request and handles common errors.
    """
  
    if logger is None:
        logger = logging.getLogger(__name__)
    
    timeout = kwargs.pop("timeout", None)
    if not timeout:
        if "ebay" in url.lower():
            timeout = 30
        else:
            timeout = 12



    methods = {'GET', 'POST', 'PUT', 'DELETE', 'PATCH'}
    method = method.upper()
 
    if method not in methods:
        raise ValueError(f"Invalid request type: {method}. Must be one of {methods}")
    try:
      
        logger.info(f"Making {method.upper()} request to {url} with params: {kwargs.get('params',None)} and data: {kwargs.get('data',None)}")

        response = requests.request(method,url,timeout=timeout, **kwargs, )
        response.raise_for_status()
        logger.info(f"Request successful with status code {response.status_code}")
        return response
    except requests.exceptions.HTTPError as http_err:
        logger.error(f"HTTP error occurred: {http_err}")
        if http_err.response is not None:
            tmp_kwargs = {k:v for k,v in kwargs.items() if k != 'headers'}
            logger.error(f"Data for the error below: {tmp_kwargs}")
            logger.error(f"Response content: {http_err.response.text}, data above")
        raise ExternalServiceError(f"HTTP error occurred: {http_err}")
    except Exception as err:
        logger.error(f"An error occurred: {err}")
        raise ExternalServiceError(f"An error occurred: {err}")
def validate_amazon_url(url):
    return url.startswith("https://amazon.") or url.startswith("https://www.amazon")

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
   
