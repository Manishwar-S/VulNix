# import smtplib

# from flask import Flask, jsonify
# from email.mime.text import MIMEText
# from email.mime.multipart import MIMEMultipart
# from datetime import datetime as dt
# import asyncio
# import aiohttp
# import re
# from bs4 import BeautifulSoup
# from urllib.parse import quote
# import csv

# async def fetch(session, url):
#     try:
#         async with session.get(url) as response:
#             return await response.text() if response.status == 200 else None
#     except Exception as e:
#         return None

# async def main(socketio):
#     date = dt.now().strftime("%m/%d/%Y")
#     url = f"https://nvd.nist.gov/vuln/search/results?form_type=Advanced&results_type=overview&search_type=all&isCpeNameSearch=false&pub_start_date=01%2F01%2F2025&pub_end_date=01%2F31%2F2025"

#     csv_file = '../data/vulnerabilities.csv'
#     fieldnames = ['Unique ID', 'Product Name', 'OEM Name', 'Description', 'Security Score', 'Severity Level', 'Published Date']

#     new_vul = []
#     async with aiohttp.ClientSession() as session:
#         main_page_html = await fetch(session, url)
#         if main_page_html:
#             soup = BeautifulSoup(main_page_html, 'html.parser')
#             cve_elements = soup.find_all('a', href=re.compile(r'/vuln/detail/CVE-\d{4}-\d+'))
#             cve_ids = [cve.get_text(strip=True) for cve in cve_elements]

#             for cve_id in cve_ids:
#                 url1 = f"https://nvd.nist.gov/vuln/detail/{cve_id}"
#                 cve_detail_html = await fetch(session, url1)

#                 if cve_detail_html:
#                     soup1 = BeautifulSoup(cve_detail_html, 'html.parser')

#                     try:
#                         source_element = soup1.find('span', {'data-testid': 'vuln-current-description-source'})
#                         source = source_element.get_text(strip=True) if source_element else "N/A"

#                         description_element = soup1.find('p', {'data-testid': 'vuln-description'})
#                         description = description_element.get_text(strip=True) if description_element else "N/A"

#                         severity_element = soup1.find('a', {'data-testid': 'vuln-cvss3-cna-panel-score'})
#                         severity_vuln = severity_element.get_text(strip=True) if severity_element else "N/A"

#                         publish_element = soup1.find('span', {'data-testid': 'vuln-published-on'})
#                         published = publish_element.get_text(strip=True) if publish_element else "N/A"

#                         new_vul.append(f"{cve_id}:{source}\nDescription :{description} \nSecurity_score: {severity_vuln} \nPublished: {published} \n\n")

#                         # Send real-time update to frontend
#                         socketio.emit('update', {"cve_id": cve_id, "description": description, "severity": severity_vuln})

#                     except AttributeError as e:
#                         print("Error extracting data:", e)

#     # Send email notification
#     if new_vul:
#         send_email(new_vul)

# def send_email(new_vul):
#     sender_email = "manishwar.s27@gmail.com"
#     sender_password = "ztzc yhyb ejyd bpkp"
#     recipient_email = "manishwar.s27@gmail.com"
#     subject = "New Vulnerability Found"
#     body = "\n".join(new_vul)

#     msg = MIMEMultipart()
#     msg['From'] = sender_email
#     msg['To'] = recipient_email
#     msg['Subject'] = subject
#     msg.attach(MIMEText(body, 'plain'))

#     try:
#         server = smtplib.SMTP('smtp.gmail.com', 587)
#         server.starttls()
#         server.login(sender_email, sender_password)
#         server.send_message(msg)
#         print("Email sent successfully!")
#         # return jsonify({"message": "Email sent Successfully !"})

#     except Exception as e:
#         print(f"Failed to send email: {e}")
#         #  return jsonify({"emailFailed": "Failed to send email!"})

#     finally:
#         server.quit()



# scraper.py
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from datetime import datetime as dt
import asyncio
import aiohttp
import re
from bs4 import BeautifulSoup
from urllib.parse import quote
import csv
import os
import sys
import traceback

# ----- configuration -----
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                  "AppleWebKit/537.36 (KHTML, like Gecko) "
                  "Chrome/120.0 Safari/537.36"
}
CSV_PATH = os.path.join(os.path.dirname(__file__), '../data/vulnerabilities.csv')
CONCURRENT_REQUESTS = 6
# --------------------------

async def fetch(session, url):
    try:
        async with session.get(url, timeout=30) as response:
            text = await response.text()
            # Debug: return status and text for caller to inspect if needed
            return response.status, text
    except Exception as e:
        print(f"[fetch] Exception fetching {url}: {e}")
        return None, None

async def fetch_detail(session, url, sem):
    async with sem:
        status, text = await fetch(session, url)
        return url, status, text

def parse_cve_ids_from_main(html):
    soup = BeautifulSoup(html, 'html.parser')
    # find links that contain '/vuln/detail/CVE-YYYY-N'
    cve_elements = soup.find_all('a', href=re.compile(r'/vuln/detail/CVE-\d{4}-\d+'))
    cve_ids = [el.get_text(strip=True) for el in cve_elements if el.get_text(strip=True)]
    # dedupe and preserve order
    seen = set()
    deduped = []
    for c in cve_ids:
        if c not in seen:
            seen.add(c)
            deduped.append(c)
    return deduped

def extract_fields_from_detail(html):
    soup = BeautifulSoup(html, 'html.parser')

    # description
    description_element = soup.select_one('p[data-testid="vuln-description"]')
    if not description_element:
        # fallback: first <p> inside description block
        description_element = soup.find('p')
    description = description_element.get_text(strip=True) if description_element else "N/A"

    # source
    source_element = soup.select_one('span[data-testid="vuln-current-description-source"]')
    source = source_element.get_text(strip=True) if source_element else "N/A"

    # published date
    publish_element = soup.select_one('span[data-testid="vuln-published-on"]')
    if not publish_element:
        # fallback: try to find text like "Published: <date>"
        publish_element = soup.find('time')
    published = publish_element.get_text(strip=True) if publish_element else "N/A"

    # severity / CVSS score - try multiple possible selectors
    severity_vuln = "N/A"
    candidates = [
        ('a', 'data-testid', 'vuln-cvss3-cna-panel-score'),
        ('span', 'data-testid', 'vuln-cvss3-panel-score'),
        ('span', 'class', 'severityDetail'),  # fallback heuristic
    ]
    for tag, attr_name, attr_value in candidates:
        sel = f'{tag}[{attr_name}="{attr_value}"]'
        el = soup.select_one(sel)
        if el and el.get_text(strip=True):
            severity_vuln = el.get_text(strip=True)
            break

    return {
        "source": source,
        "description": description,
        "severity": severity_vuln,
        "published": published
    }

def write_csv(entries):
    fieldnames = ['Unique ID', 'Product Name', 'OEM Name', 'Description', 'Security Score', 'Severity Level', 'Published Date']
    os.makedirs(os.path.dirname(CSV_PATH), exist_ok=True)
    write_header = not os.path.exists(CSV_PATH)
    with open(CSV_PATH, 'a', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        if write_header:
            writer.writeheader()
        for e in entries:
            # map fields to your CSV columns (adjust if needed)
            writer.writerow({
                'Unique ID': e.get('cve_id'),
                'Product Name': e.get('source'),
                'OEM Name': '',
                'Description': e.get('description'),
                'Security Score': e.get('severity'),
                'Severity Level': '',  # derive from score if needed
                'Published Date': e.get('published')
            })

async def main(socketio):
    try:
        date = dt.now().strftime("%m/%d/%Y")
        url = ("https://nvd.nist.gov/vuln/search/results?"
               "form_type=Advanced&results_type=overview&search_type=all&isCpeNameSearch=false"
               "&pub_start_date=01%2F01%2F2025&pub_end_date=01%2F31%2F2025")

        new_vul = []
        sem = asyncio.Semaphore(CONCURRENT_REQUESTS)

        async with aiohttp.ClientSession(headers=HEADERS) as session:
            status, main_page_html = await fetch(session, url)
            print(f"[main] GET {url} => status {status}; html length = {len(main_page_html) if main_page_html else 0}")

            if not main_page_html:
                print("[main] No HTML from main page; aborting.")
                return

            cve_ids = parse_cve_ids_from_main(main_page_html)
            print(f"[main] Found {len(cve_ids)} CVE links (sample: {cve_ids[:5]})")

            # limit for testing if you want quick runs: cve_ids = cve_ids[:10]

            # prepare tasks for details
            tasks = []
            for cve_id in cve_ids:
                url1 = f"https://nvd.nist.gov/vuln/detail/{quote(cve_id)}"
                tasks.append(fetch_detail(session, url1, sem))

            results = await asyncio.gather(*tasks, return_exceptions=True)

            for (url1, status1, detail_html) in results:
                if isinstance(url1, Exception):
                    print(f"[detail] exception in gather: {url1}")
                    continue
                if not detail_html:
                    print(f"[detail] empty html for {url1}, status {status1}")
                    continue

                # parse CVE id back from url
                m = re.search(r'/vuln/detail/(CVE-\d{4}-\d+)', url1)
                cve_id = m.group(1) if m else url1

                parsed = extract_fields_from_detail(detail_html)
                # debug print a short summary
                print(f"[parse] {cve_id} | score={parsed['severity']} | published={parsed['published']}")

                # store
                new_vul.append({
                    "cve_id": cve_id,
                    "source": parsed['source'],
                    "description": parsed['description'],
                    "severity": parsed['severity'],
                    "published": parsed['published']
                })

                # send realtime update
                try:
                    socketio.emit('update', {"cve_id": cve_id, "description": parsed['description'], "severity": parsed['severity']})
                except Exception as e:
                    print(f"[socketio] emit failed: {e}")

        # optionally write CSV
        if new_vul:
            write_csv(new_vul)
            send_email(new_vul)  # only send if there are new entries
            try:
                socketio.emit('done', {"count": len(new_vul)})
            except Exception:
                pass

    except Exception as e:
        print("[main] Unhandled exception:")
        traceback.print_exc()

def send_email(new_vul):
    sender_email = "manishwar.s27@gmail.com"
    sender_password = "YOUR_APP_PASSWORD"   # replace with a proper app password (do NOT commit)
    recipient_email = "manishwar.s27@gmail.com"
    subject = "New Vulnerability Found"
    body = "\n\n".join([f"{v['cve_id']}:\n{v['description']}\nScore: {v['severity']}\nPublished: {v['published']}" for v in new_vul])

    msg = MIMEMultipart()
    msg['From'] = sender_email
    msg['To'] = recipient_email
    msg['Subject'] = subject
    msg.attach(MIMEText(body, 'plain'))

    try:
        server = smtplib.SMTP('smtp.gmail.com', 587)
        server.starttls()
        server.login(sender_email, sender_password)
        server.send_message(msg)
        print("Email sent successfully!")
    except Exception as e:
        print(f"Failed to send email: {e}")
    finally:
        try:
            server.quit()
        except Exception:
            pass

# Optional: allow running scraper directly for debugging
if __name__ == '__main__':
    import socketio as sio_stub
    class DummySocket:
        def emit(self, *a, **k): print("[dummy socket emit]", a, k)
    asyncio.run(main(DummySocket()))
