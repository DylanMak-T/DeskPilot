"""Private Mac pairing window. Trust only this instance's leaf key."""

import base64
import hashlib

from cryptography import x509
from cryptography.hazmat.primitives import serialization
from playwright.async_api import async_playwright


async def show(cert, port):
    leaf = x509.load_pem_x509_certificate(cert.read_bytes())
    pub = leaf.public_key().public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    pin = base64.b64encode(hashlib.sha256(pub).digest()).decode()
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(
            channel="chrome",
            headless=False,
            args=["--ignore-certificate-errors-spki-list=" + pin],
        )
        try:
            page = await browser.new_page(viewport=None, no_viewport=True)
            await page.goto("https://127.0.0.1:" + port, wait_until="domcontentloaded")
            await page.wait_for_event("close", timeout=0)
        finally:
            await browser.close()
