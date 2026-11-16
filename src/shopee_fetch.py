import os
import json
import requests
from utils import sign_request

APP_ID = os.environ.get("SHOPEE_APP_ID", "")
SECRET = os.environ.get("SHOPEE_APP_SECRET", "")
API_URL = "https://open-api.affiliate.shopee.com.br/graphql"

QUERY = """
query GetProducts($categoryId: Int!, $limit: Int!) {
  productOfferV2(categoryId: $categoryId, limit: $limit, sortType: 2) {
    nodes {
      itemId
      productName
      priceMin
      priceMax
      priceDiscountRate
      ratingStar
      sales
      imageUrl
      productLink
      offerLink
      freeShipping
    }
  }
}
"""


def fetch_products(category_id: int, limit: int = 50) -> list:
    """Busca produtos na Shopee Affiliate API pelo ID de categoria."""
    body = json.dumps({
        "query": QUERY,
        "variables": {"categoryId": category_id, "limit": limit}
    })
    path = "/graphql"
    headers = sign_request(APP_ID, SECRET, path, body)

    resp = requests.post(API_URL, headers=headers, data=body, timeout=30)
    resp.raise_for_status()

    data = resp.json()

    # Se a conta Shopee ainda não foi aprovada, cai no mock automaticamente
    if "data" not in data or data.get("data") is None:
        print(f"[Shopee] API retornou resposta inesperada: {data}")
        print("[Shopee] Conta afiliada pendente — usando mock como fallback")
        return fetch_products_mock(category_id)

    return data["data"]["productOfferV2"]["nodes"]


# --- Mock para testar sem aprovacao da Shopee ---
def fetch_products_mock(category_id: int, limit: int = 50) -> list:
    """Retorna dados mockados para testar o pipeline sem API real."""
    return [
        {
            "itemId": "1001",
            "productName": "Fone Bluetooth JBL Tune 510BT",
            "priceMin": 18900000,   # R$ 189,00 (em centavos x 100000)
            "priceMax": 18900000,
            "priceDiscountRate": 0.37,
            "ratingStar": 4.8,
            "sales": 15000,
            "imageUrl": "https://example.com/img1.jpg",
            "productLink": "https://shopee.com.br/produto/1001",
            "offerLink": "https://shope.ee/mock1",
            "freeShipping": True,
        },
        {
            "itemId": "1002",
            "productName": "SSD Kingston 480GB SATA III",
            "priceMin": 22000000,
            "priceMax": 22000000,
            "priceDiscountRate": 0.45,
            "ratingStar": 4.7,
            "sales": 8200,
            "imageUrl": "https://example.com/img2.jpg",
            "productLink": "https://shopee.com.br/produto/1002",
            "offerLink": "https://shope.ee/mock2",
            "freeShipping": True,
        },
        {
            "itemId": "1003",
            "productName": "Cabo USB-C 2m Anker",
            "priceMin": 4500000,
            "priceMax": 4500000,
            "priceDiscountRate": 0.25,
            "ratingStar": 4.6,
            "sales": 320,
            "imageUrl": "https://example.com/img3.jpg",
            "productLink": "https://shopee.com.br/produto/1003",
            "offerLink": "https://shope.ee/mock3",
            "freeShipping": False,
        },
    ]
