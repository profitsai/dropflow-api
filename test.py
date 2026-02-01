import requests

import re

data = {
    "listing_info": {
        "sku": "testingsku9",
    "availability": {
        "shipToLocationAvailability": {
            "quantity": 1
        }
    },
    "condition": "NEW",
    "product": {
        "title": "GoPro Hero4 Helmet Cam",
        "description": "New GoPro Hero4 Helmet Cam. Unopened box.",
        "aspects": {
            "Brand": [
                "GoPro"
            ],
            "Model":[
                "GoPro Hero4"
            ],
            "Type": [
                "Helmet/Action"
            ],
            "Storage Type": [
                "Removable"
            ],
            "Recording Definition": [
                "High Definition"
            ],
            "Media Format": [
                "Flash Drive (SSD)"
            ],
            "Optical Zoom": [
                "10x"
            ]
        },
        "brand": "GoPro",
        "mpn": "CHDHX-401",
        "imageUrls":[
            "https://i.postimg.cc/N00dMDym/pngegg.png"
        ]
      
    }
    },
    "create_offer_info":{
        "marketplaceId":"EBAY_AU",
        "format": "FIXED_PRICE",
        "availableQuantity": 75,
    # removed category id to test automatic category suggestion
        "listingDescription": "New GoPro Hero4 Helmet Cam. Unopened box.",
        "listingPolicies": {
            "fulfillmentPolicyId": "246956368026",
            "paymentPolicyId": "246956357026",
            "returnPolicyId": "246956363026"
        },
        "pricingSummary": {
            "price": {
                "currency": "AUD",
                "value": "272.17"
            }
        },
        "quantityLimitPerBuyer": 2,
        "includeCatalogProductDetails": True
    }
}



with open("ebay_to_amazon_links.txt", "r") as f:
    links = f.readlines()

with open("20_batch_test.txt", "w") as f:
    for link in links[100:121]:
        f.write(link)

# print(result)