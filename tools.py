"""
tools.py
========
Modular tool functions for the Leads Scraping & Cold Emailing Agent.

Responsibilities:
  - scrape_leads()        : DuckDuckGo search + BeautifulSoup to find businesses
  - analyze_website()     : Visit a business URL and detect design/tech loopholes
  - find_email()          : Attempt to extract a contact email from a website
  - send_email()          : smtplib-based sender with Demo Mode support
  - save_to_excel()       : Persist/update lead data in scraped_data.xlsx

All heavy LLM calls live in graph.py (nodes).  These tools are pure utility.
"""

import os
import re
import time
import smtplib
import logging
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from typing import Optional

import requests
import pandas as pd
from bs4 import BeautifulSoup
from ddgs import DDGS
from urllib.parse import urlsplit, urljoin
from pathlib import Path
from filelock import FileLock
from io import BytesIO
import tempfile, shutil, ssl, socket, ipaddress
from dotenv import load_dotenv

load_dotenv()
logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
EXCEL_PATH = str(Path(__file__).with_name("scraped_data.xlsx"))
REQUEST_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    )
}
REQUEST_TIMEOUT = 10  # seconds

DIRECTORY_KEYWORDS = (
    "best ",
    "top ",
    "reviews",
    "list of",
    "restaurants in ",
    "menu with prices",
    "restaurant guru",
    "tripadvisor",
    "kfoods",
    "foodpanda",
    "opentable",
    "marham",
    "lawzana",
    "hg.org",
    "directory",
    "guide",
    "listicle",
    "jobs",
    "blog",
    "blogs",
    "news",
    "archives",
    "tag",
    "tags",
    "article",
    "articles",
    "opens up",
    "cracks down",
    "mustakbil",
    "trendinginsocial",
    "mmnews",
    "telecoalert",
    "food of pakistan",
    "reviews & ratings",
)


def _lead_search_queries(niche: str, location: str) -> list[str]:
    """Return a small set of query variants to improve lead coverage."""
    return [
        f"{niche} {location} contact",
        f"{niche} {location} official website",
        f"{niche} in {location}",
        f"{niche} {location}",
        f"{niche} near {location}",
    ]


# ---------------------------------------------------------------------------
# 1. Lead Scraping Tool
# ---------------------------------------------------------------------------
def scrape_leads(niche: str, location: str, max_results: int = 10) -> list[dict]:
    """
    Search DuckDuckGo for businesses matching `niche` in `location`.

    Returns a list of dicts with keys:
        name, address, website, phone, email, has_website
    """
    leads: list[dict] = []
    seen_urls: set[str] = set()
    seen_titles: set[str] = set()

    try:
        ddgs = DDGS()
    except Exception as exc:
        logger.error(f"[scrape_leads] Search client init failed: {exc}")
        return leads

    skip_domains = [
        "facebook.com",
        "instagram.com",
        "twitter.com",
        "linkedin.com",
        "youtube.com",
        "tiktok.com",
        "google.com",
        "wikipedia.org",
        "tripadvisor.com",
        "kfoods.com",
        "restaurantguru.com",
        "foodpanda.pk",
        "opentable.com",
        "marham.pk",
        "lawzana.com",
        "hg.org",
        "b2c.com.pk",
        "humarazarya.com",
    ]

    for query in _lead_search_queries(niche, location):
        logger.info(f"[scrape_leads] Searching: '{query}'")

        try:
            search_limit = max(max_results * 8, 15)
            results = list(ddgs.text(query, max_results=search_limit))
        except Exception as exc:
            logger.error(f"[scrape_leads] Search failed for '{query}': {exc}")
            continue

        for result in results:
            if len(leads) >= max_results:
                break

            title: str = (result.get("title") or "").strip()
            href: str = (result.get("href") or result.get("url") or "").strip()
            body: str = (result.get("body") or result.get("snippet") or "").strip()

            if not href or not title:
                continue

            if any(domain in href.lower() for domain in skip_domains):
                continue

            haystack = f"{title} {body}"
            if any(keyword in haystack.lower() for keyword in DIRECTORY_KEYWORDS):
                continue

            host = domain(href)
            if not host or host in seen_urls or title.lower() in seen_titles:
                continue
            seen_urls.add(host)
            seen_titles.add(title.lower())

            phone_match = re.search(r"(\+?[\d\s\-\(\)]{7,16})", body)
            phone = phone_match.group(0).strip() if phone_match else "N/A"

            lead = {
                "name": title[:80],
                "address": _extract_address(body) or location,
                "website": href,
                "phone": phone,
                "email": "",  # filled later
                "has_website": True,
                "website_issues": "",  # filled by WebsiteAnalysisNode
                "email_draft": "",  # filled by EmailDraftNode
                "email_sent": False,
            }
            leads.append(lead)
            time.sleep(0.2)  # polite delay

        if len(leads) >= max_results:
            break

    logger.info(f"[scrape_leads] Found {len(leads)} leads.")
    return leads


def _extract_address(text: str) -> Optional[str]:
    """Heuristic: grab a street-like pattern from snippet text."""
    pattern = r"\d{1,5}\s[\w\s]{3,30}(?:Street|St|Avenue|Ave|Road|Rd|Blvd|Lane|Ln|Drive|Dr|Plaza|Sq)"
    match = re.search(pattern, text, re.IGNORECASE)
    return match.group(0) if match else None


# ---------------------------------------------------------------------------
# 2. Website Analysis Tool
# ---------------------------------------------------------------------------
def fetch_website_text(url: str) -> dict:
    """
    Fetch a business website and return structured content for LLM analysis.

    Returns:
        {
          "url": str,
          "title": str,
          "meta_description": str,
          "headings": list[str],
          "body_text": str (truncated),
          "has_contact_form": bool,
          "has_social_links": bool,
          "is_mobile_meta": bool,
          "page_load_ok": bool,
          "error": str | None
        }
    """
    result = {
        "url": url,
        "title": "",
        "meta_description": "",
        "headings": [],
        "body_text": "",
        "has_contact_form": False,
        "has_social_links": False,
        "is_mobile_meta": False,
        "page_load_ok": False,
        "error": None,
    }

    try:
        response = public_page(url)
        response.raise_for_status()
        result["page_load_ok"] = True

        soup = BeautifulSoup(response.text, "lxml")

        # Title
        title_tag = soup.find("title")
        result["title"] = title_tag.get_text(strip=True) if title_tag else ""

        # Meta description
        meta = soup.find("meta", attrs={"name": re.compile("description", re.I)})
        result["meta_description"] = meta.get("content", "") if meta else ""

        # Headings (h1–h3)
        result["headings"] = [
            h.get_text(strip=True) for h in soup.find_all(["h1", "h2", "h3"])
        ][:10]

        # Body text (first 2000 chars)
        body = soup.find("body")
        result["body_text"] = (
            body.get_text(separator=" ", strip=True)[:2000] if body else ""
        )

        # Contact form presence
        forms = soup.find_all("form")
        result["has_contact_form"] = any(
            "contact" in str(f).lower() or "email" in str(f).lower() for f in forms
        )

        # Social media links
        social_keywords = ["facebook", "instagram", "twitter", "linkedin", "youtube"]
        links = [a.get("href", "") for a in soup.find_all("a", href=True)]
        result["has_social_links"] = any(
            kw in link.lower() for kw in social_keywords for link in links
        )

        # Mobile viewport meta
        viewport = soup.find("meta", attrs={"name": re.compile("viewport", re.I)})
        result["is_mobile_meta"] = viewport is not None

    except Exception as exc:
        result["error"] = str(exc)
        logger.warning(f"[fetch_website_text] Failed for {url}: {exc}")

    return result


# ---------------------------------------------------------------------------
# 3. Email Finder Tool
# ---------------------------------------------------------------------------
def find_email_on_website(url: str) -> Optional[str]:
    """
    Attempt to find a contact email address on a business website.
    Checks the homepage and /contact page.

    Returns the first valid email found, or None.
    """
    email_pattern = re.compile(r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}")

    pages_to_check = [url, urljoin(url, "/contact"), urljoin(url, "/about")]

    for page_url in pages_to_check:
        try:
            response = public_page(page_url)
            # Search raw HTML (catches obfuscated mailto: links too)
            emails_found = email_pattern.findall(response.text)

            # Filter out common false positives
            blacklist = [
                "@example.com",
                "@sentry.io",
                "@w3.org",
                "@schema.org",
                ".png",
                ".jpg",
            ]
            clean_emails = [
                e for e in emails_found if not any(b in e.lower() for b in blacklist)
            ]

            if clean_emails:
                logger.info("[find_email] Contact found")
                return clean_emails[0]

        except Exception:
            continue

    # Fallback: DuckDuckGo search for email
    try:
        domain = re.sub(r"https?://(www\.)?", "", url).split("/")[0]
        with DDGS() as ddgs:
            results = list(ddgs.text(f"contact email {domain}", max_results=3))
        for r in results:
            matches = email_pattern.findall(r.get("body", ""))
            if matches:
                return matches[0]
    except Exception:
        pass

    return None


# ---------------------------------------------------------------------------
# 4. Email Sending Tool
# ---------------------------------------------------------------------------
def send_cold_email(
    recipient_email: str,
    subject: str,
    body: str,
    demo_mode: bool = True,
) -> dict:
    """
    Send a cold email using smtplib (Gmail SMTP).

    Args:
        recipient_email: Target email address.
        subject:         Email subject line.
        body:            HTML or plain-text email body.
        demo_mode:       If True, redirects all emails to DEMO_TEST_EMAIL.

    Returns:
        {"success": bool, "message": str, "sent_to": str}
    """
    sender_email = os.getenv("SENDER_EMAIL", "")
    sender_password = os.getenv("SENDER_APP_PASSWORD", "")
    demo_email = os.getenv("DEMO_TEST_EMAIL", "").strip()

    if not sender_email or not sender_password:
        return {
            "success": False,
            "message": "SENDER_EMAIL or SENDER_APP_PASSWORD not set in .env",
            "sent_to": "N/A",
        }

    actual_recipient = demo_email if demo_mode else recipient_email

    if not re.fullmatch(r"[^@,;\s<>]+@[^@,;\s<>]+[.][^@,;\s<>]+", actual_recipient):
        return {"success": False, "message": "Invalid mailbox", "sent_to": ""}
    subject = " ".join(subject.splitlines())
    msg = MIMEMultipart("alternative")
    msg["From"] = sender_email
    msg["To"] = actual_recipient
    msg["Subject"] = f"[DEMO] {subject}" if demo_mode else subject

    part = MIMEText(body, "html" if "<html>" in body.lower() else "plain")
    msg.attach(part)

    try:
        with smtplib.SMTP_SSL(
            "smtp.gmail.com", 465, timeout=20, context=ssl.create_default_context()
        ) as server:
            server.login(sender_email, sender_password)
            server.sendmail(sender_email, actual_recipient, msg.as_string())

        mode_label = "(Demo Mode)" if demo_mode else "(Live)"
        logger.info(f"[send_cold_email] Email sent {mode_label}")
        return {
            "success": True,
            "message": f"Email sent successfully {mode_label}",
            "sent_to": actual_recipient,
        }

    except smtplib.SMTPAuthenticationError:
        return {
            "success": False,
            "message": "SMTP Authentication failed. Check App Password in .env.",
            "sent_to": "N/A",
        }
    except Exception as exc:
        logger.error(f"[send_cold_email] Failed: {exc}")
        return {"success": False, "message": str(exc), "sent_to": "N/A"}


# ---------------------------------------------------------------------------
# 5. Excel / Data Persistence Tool
# ---------------------------------------------------------------------------
def clean(value):
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return ""
    if isinstance(value, str) and value.strip().lower() in {
        "nan",
        "none",
        "<na>",
        "n/a",
        "null",
    }:
        return ""
    return value


def domain(url):
    try:
        url = str(clean(url)).strip()
        if not url:
            return ""
        host = urlsplit(url if "://" in url else "//" + url).hostname or ""
        return host.lower().removeprefix("www.").rstrip(".")
    except ValueError:
        return ""


def public_page(url):
    for _ in range(5):
        parts = urlsplit(url)
        if (
            parts.scheme not in ("http", "https")
            or not parts.hostname
            or parts.username
            or parts.port not in (None, 80, 443)
        ):
            raise ValueError("Invalid URL")
        addresses = socket.getaddrinfo(parts.hostname, None)
        if not addresses or any(
            not ipaddress.ip_address(a[4][0]).is_global for a in addresses
        ):
            raise ValueError("Nonpublic address")
        r = requests.get(
            url, headers=REQUEST_HEADERS, timeout=REQUEST_TIMEOUT, allow_redirects=False
        )
        if not r.is_redirect:
            r.raise_for_status()
            return r
        url = urljoin(url, r.headers["Location"])
    raise ValueError("Too many redirects")


def identity(row):
    host = domain(row.get("website"))
    if host:
        return "web:" + host
    phone = re.sub(r"\D", "", str(clean(row.get("phone"))))
    if len(phone) >= 7:
        return "phone:" + phone
    return "local:" + "|".join(
        str(clean(row.get(k))).strip().casefold() for k in ("name", "address")
    )


def load_from_excel(path=EXCEL_PATH):
    if not Path(path).exists():
        return []
    frame = pd.read_excel(path, keep_default_na=False, dtype=object, engine="openpyxl")
    return [{k: clean(v) for k, v in row.items()} for row in frame.to_dict("records")]


def excel_bytes(rows):
    out = BytesIO()
    frame = pd.DataFrame(rows)
    with pd.ExcelWriter(out, engine="openpyxl") as writer:
        frame.to_excel(writer, index=False, sheet_name="Leads")
        for line in writer.sheets["Leads"]:
            for cell in line:
                if cell.data_type == "f":
                    cell.data_type = "s"
    return out.getvalue()


def save_to_excel(leads, path=EXCEL_PATH):
    """Latest result per hostname. Count new keys independently of historical duplicates."""
    dest = Path(path)
    with FileLock(str(dest) + ".lock", timeout=10):
        records = {}
        for row in load_from_excel(dest):
            old = records.setdefault(identity(row), {})
            old.update({k: v for k, v in row.items() if v != "" or k not in old})
        before = set(records)
        for row in leads:
            records.setdefault(identity(row), {}).update(row)
        if not leads:
            return 0, len(records)
        data = excel_bytes(list(records.values()))
        backup = dest.with_suffix(".original.xlsx")
        if dest.exists() and not backup.exists():
            shutil.copy2(dest, backup)
        with tempfile.NamedTemporaryFile(dir=dest.parent, delete=False) as tmp:
            tmp.write(data)
        try:
            os.replace(tmp.name, dest)
        finally:
            Path(tmp.name).unlink(missing_ok=True)
        return len(records.keys() - before), len(records)
