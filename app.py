import os
import sqlite3
import struct
import re
import zipfile
import time
from io import BytesIO
from threading import Thread

from flask import Flask, render_template, request, jsonify, send_file

app = Flask(__name__)

TEMP_DB = "/tmp/shadow_library.eni"
DB_STATUS = {"ready": False, "message": "upload_needed", "last_sync": None}

# --- ONEDRIVE / AZURE CONFIG (set as Render environment variables) ---
AZURE_TENANT_ID    = os.environ.get('AZURE_TENANT_ID', '')
AZURE_CLIENT_ID    = os.environ.get('AZURE_CLIENT_ID', '')
AZURE_CLIENT_SECRET = os.environ.get('AZURE_CLIENT_SECRET', '')
ONEDRIVE_GROUP_NAME = os.environ.get('ONEDRIVE_GROUP_NAME', 'GRP-IWTSC')
ONEDRIVE_FILE_PATH  = os.environ.get('ONEDRIVE_FILE_PATH',
    'EndNote Resource Library/IWTSC Endnote Library.Data/sdb/sdb.eni')

REF_TYPE_MAP = {
    'Journal Article': 17, 'Video': 3, 'Book': 6, 'Book Section': 5,
    'Web Page': 31, 'Thesis': 32, 'Conference Paper': 47, 'Report': 27
}


# ---------------------------------------------------------------------------
# OneDrive sync via Microsoft Graph API
# ---------------------------------------------------------------------------

def get_graph_token():
    import msal
    authority = f"https://login.microsoftonline.com/{AZURE_TENANT_ID}"
    msal_app = msal.ConfidentialClientApplication(
        AZURE_CLIENT_ID,
        authority=authority,
        client_credential=AZURE_CLIENT_SECRET,
    )
    result = msal_app.acquire_token_for_client(
        scopes=["https://graph.microsoft.com/.default"]
    )
    if 'access_token' not in result:
        raise Exception(result.get('error_description', 'Token acquisition failed'))
    return result['access_token']


def sync_from_onedrive():
    global DB_STATUS
    if not all([AZURE_TENANT_ID, AZURE_CLIENT_ID, AZURE_CLIENT_SECRET]):
        DB_STATUS = {
            "ready": False,
            "message": "Azure credentials not configured. "
                       "Set AZURE_TENANT_ID, AZURE_CLIENT_ID, AZURE_CLIENT_SECRET in Render.",
            "last_sync": None,
        }
        return False

    try:
        import requests
        token = get_graph_token()
        headers = {'Authorization': f'Bearer {token}'}

        # Find the Microsoft 365 group
        resp = requests.get(
            f"https://graph.microsoft.com/v1.0/groups"
            f"?$filter=startswith(displayName,'{ONEDRIVE_GROUP_NAME}')&$select=id,displayName",
            headers=headers, timeout=30,
        )
        groups = resp.json().get('value', [])
        if not groups:
            DB_STATUS = {
                "ready": False,
                "message": f"Microsoft 365 group '{ONEDRIVE_GROUP_NAME}' not found.",
                "last_sync": None,
            }
            return False

        group_id = groups[0]['id']

        # Download the .eni database file
        file_url = (
            f"https://graph.microsoft.com/v1.0/groups/{group_id}"
            f"/drive/root:/{ONEDRIVE_FILE_PATH}:/content"
        )
        r = requests.get(file_url, headers=headers, timeout=120)
        if r.status_code != 200:
            DB_STATUS = {
                "ready": False,
                "message": f"File not found in OneDrive (HTTP {r.status_code}). "
                           f"Path: {ONEDRIVE_FILE_PATH}",
                "last_sync": None,
            }
            return False

        with open(TEMP_DB, 'wb') as f:
            f.write(r.content)

        DB_STATUS = {
            "ready": True,
            "message": "Database synced from OneDrive.",
            "last_sync": time.strftime('%Y-%m-%d %H:%M UTC'),
        }
        return True

    except Exception as e:
        DB_STATUS = {"ready": False, "message": f"Sync error: {e}", "last_sync": None}
        return False


# ---------------------------------------------------------------------------
# Reference formatting helpers (unchanged from desktop)
# ---------------------------------------------------------------------------

def format_authors(raw_author_string, format_type):
    if not raw_author_string:
        return "Unknown Author"
    authors = [a.strip() for a in raw_author_string.replace('\r', '\n').split('\n') if a.strip()]
    formatted = []
    for a in authors:
        parts = a.split(',')
        if len(parts) == 2:
            last, first = parts[0].strip(), parts[1].strip().split()
            initials = (
                "".join([n[0] + "." for n in first if n])
                if format_type == 'APA'
                else "".join([n[0] for n in first if n])
            )
            formatted.append(f"{last}, {initials}" if format_type == 'APA' else f"{last} {initials}")
        else:
            formatted.append(a)
    if format_type == 'APA':
        return (
            ", ".join(formatted[:-1]) + ", & " + formatted[-1]
            if len(formatted) > 1
            else (formatted[0] if formatted else "")
        )
    return ", ".join(formatted)


def build_search_query(filters, for_excel=False):
    cols = "id, author, year, title, reference_type, secondary_title, volume, number, pages, electronic_resource_number, url, abstract"
    if for_excel:
        cols = "author, year, title, reference_type, secondary_title, volume, number, pages, date, access_date, isbn, electronic_resource_number, notes, label, abstract, accession_number, url, author_address, publisher"
    else:
        cols = "id, " + cols
    query = f"SELECT {cols} FROM refs WHERE trash_state = 0"
    params = []

    primary_filters = [f for f in filters if f['type'] == 'Primary' and f['value'] != 'All']
    secondaries = [f for f in filters if f['type'] == 'Secondary']

    if primary_filters:
        conn = sqlite3.connect(TEMP_DB)
        cursor = conn.cursor()
        cursor.execute("SELECT members, spec FROM groups WHERE spec IS NOT NULL")
        valid_ids = set()
        target_names = [f['value'] for f in primary_filters]
        for row in cursor.fetchall():
            blob, spec = row[0], row[1]
            spec_str = spec.decode('utf-8', 'ignore') if isinstance(spec, bytes) else str(spec)
            match = re.search(r'<name>(.*?)</name>', spec_str, re.IGNORECASE)
            if match and match.group(1).strip() in target_names and blob:
                count = len(blob) // 4
                ints = struct.unpack(f'<{count}I', blob[:count * 4])
                valid_ids.update([str(i) for i in ints[1:]])
        conn.close()
        query += f" AND id IN ({','.join(valid_ids)})" if valid_ids else " AND 1=0"

    col_map = {
        'Keyword': 'keywords', 'Author': 'author', 'Primary Author': 'author',
        'Year': 'year', 'Journal': 'secondary_title', 'Title': 'title',
        'Reference Type': 'reference_type',
    }
    for f in secondaries:
        col = col_map.get(f['category'])
        if not col:
            continue
        if f['category'] == 'Reference Type':
            query += f" AND {col} = ?"
            params.append(REF_TYPE_MAP.get(f['value'], 17))
        else:
            query += f" AND {col} LIKE ?"
            params.append(f"%{f['value']}%")
    return query, params


# ---------------------------------------------------------------------------
# Flask routes
# ---------------------------------------------------------------------------

@app.route('/')
def index():
    return render_template('index.html')


@app.route('/api/status')
def status():
    return jsonify(DB_STATUS)


@app.route('/api/sync', methods=['POST'])
def manual_sync():
    Thread(target=sync_from_onedrive, daemon=True).start()
    return jsonify({"message": "Sync started..."})


@app.route('/api/upload', methods=['POST'])
def upload_library():
    if 'file' not in request.files:
        return jsonify({"error": "No file provided"}), 400
    f = request.files['file']
    if not f.filename.lower().endswith('.eni'):
        return jsonify({"error": "Please upload a .eni file (the library database file)"}), 400
    try:
        f.save(TEMP_DB)
        DB_STATUS["ready"] = True
        DB_STATUS["message"] = "Library uploaded successfully."
        DB_STATUS["last_sync"] = time.strftime('%Y-%m-%d %H:%M UTC')
        return jsonify({"success": True})
    except Exception as e:
        DB_STATUS["ready"] = False
        DB_STATUS["message"] = f"Upload error: {e}"
        return jsonify({"error": str(e)}), 500


@app.route('/api/get_filters')
def get_filters():
    if not DB_STATUS['ready']:
        return jsonify({"groups": [], "error": DB_STATUS['message']})
    try:
        conn = sqlite3.connect(TEMP_DB)
        cursor = conn.cursor()
        cursor.execute("SELECT spec FROM groups WHERE spec IS NOT NULL")
        unique_groups = set()
        blacklist = ['Found PDF', 'Found URL', 'Not Found', 'Searching',
                     'Authentication required', 'URL', 'Recent Search']
        for g in cursor.fetchall():
            raw = g[0].decode('utf-8', 'ignore') if isinstance(g[0], bytes) else str(g[0])
            match = re.search(r'<name>(.*?)</name>', raw, re.IGNORECASE)
            if match:
                name = match.group(1).strip()
                if any(b in name for b in blacklist):
                    continue
                if len(name) > 55:
                    continue
                if 'TYPE;0' in raw or 'TYPE;4' in raw:
                    unique_groups.add(name)
        conn.close()
        return jsonify({"groups": sorted(list(unique_groups))})
    except Exception as e:
        return jsonify({"groups": [], "error": str(e)})


@app.route('/api/generate', methods=['POST'])
def generate_refs():
    if not DB_STATUS['ready']:
        return jsonify({"html": f"<em>{DB_STATUS.get('message', 'Library not loaded')}</em>", "count": 0})
    data = request.json
    format_type = data.get('format', 'APA')
    filters = data.get('filters', [])
    try:
        query, params = build_search_query(filters)
        conn = sqlite3.connect(TEMP_DB)
        cursor = conn.cursor()
        cursor.execute(query, params)
        results = cursor.fetchall()
        conn.close()
        html_output = []
        for r in results:
            ref_id = r[0]
            if format_type == 'Pure Links Only':
                raw_url = r[11] or ""
                raw_doi = r[10] or ""
                links = [u.strip() for u in raw_url.replace('\r', '\n').split('\n')
                         if u.strip().startswith('http')]
                if not links and raw_doi:
                    links.append(f"https://doi.org/{raw_doi}")
                for l in links:
                    html_output.append(f"<p><a href='{l}' target='_blank'>{l}</a></p>")
            else:
                authors = format_authors(r[2], format_type)
                year = r[3] or "n.d."
                title = r[4] or "Untitled"
                journal = r[6] or ""
                download_btn = f"<button class='btn-pdf' onclick=\"downloadPdf({ref_id})\" title='Download PDF' style='margin-left:0.75rem; background:none; border:1px solid #0066cc; color:#0066cc; padding:0.3rem 0.6rem; border-radius:3px; cursor:pointer; font-size:0.85rem;'>📄 PDF</button>"
                html_output.append(
                    f"<p style='margin-bottom:12px;'>{authors} ({year}). {title}. <i>{journal}</i>. {download_btn}</p>"
                )
        return jsonify({
            "html": "".join(html_output) if html_output else "<em>No matches found.</em>",
            "count": len(html_output),
        })
    except Exception as e:
        return jsonify({"html": f"<em>Error: {e}</em>", "count": 0})


@app.route('/api/export', methods=['POST'])
def export_excel():
    if not DB_STATUS['ready']:
        return jsonify({"error": DB_STATUS['message']}), 503
    import pandas as pd
    data = request.json
    filters = data.get('filters', [])
    try:
        query, params = build_search_query(filters, for_excel=True)
        conn = sqlite3.connect(TEMP_DB)
        df = pd.read_sql_query(query, conn, params=params)
        conn.close()
        df.columns = [
            'Authors', 'Year', 'Title', 'Reference Type', 'Journal', 'Volume', 'Issue',
            'Pages', 'Date Published', 'Date Accessed', 'ISSN', 'DOI', 'Notes', 'Label',
            'Abstract', 'PMID/PMCID', 'Link', 'Affiliation', 'Publisher',
        ]
        rev_map = {v: k for k, v in REF_TYPE_MAP.items()}
        df['Reference Type'] = df['Reference Type'].map(rev_map).fillna('Other')
        output = BytesIO()
        with pd.ExcelWriter(output, engine='openpyxl') as writer:
            df.to_excel(writer, index=False, sheet_name='References')
        output.seek(0)
        return send_file(output, download_name="Lanzi_Lab_References.xlsx", as_attachment=True)
    except Exception as e:
        return jsonify({"error": f"Export failed: {e}"}), 500


@app.route('/api/download_all_pdfs', methods=['POST'])
def download_all_pdfs():
    if not DB_STATUS['ready']:
        return jsonify({"error": "Library not loaded"}), 503

    data = request.json
    filters = data.get('filters', [])

    try:
        query, params = build_search_query(filters)
        conn = sqlite3.connect(TEMP_DB)
        cursor = conn.cursor()
        cursor.execute(query, params)
        results = cursor.fetchall()
        conn.close()

        if not results:
            return jsonify({"error": "No results to download"}), 400

        import requests
        import zipfile as zf
        token = get_graph_token()
        headers = {'Authorization': f'Bearer {token}'}

        # Find the group
        resp = requests.get(
            f"https://graph.microsoft.com/v1.0/groups"
            f"?$filter=startswith(displayName,'{ONEDRIVE_GROUP_NAME}')&$select=id",
            headers=headers, timeout=30,
        )
        groups = resp.json().get('value', [])
        if not groups:
            return jsonify({"error": "Group not found"}), 500

        group_id = groups[0]['id']

        # Create zip file in memory
        zip_buffer = BytesIO()
        with zf.ZipFile(zip_buffer, 'w', zf.ZIP_DEFLATED) as zf_out:
            downloaded_count = 0
            failed_count = 0

            for r in results:
                ref_id = r[0]
                author = r[1]
                title = r[3]

                if not author or not title:
                    failed_count += 1
                    continue

                # Parse first author
                author_list = [a.strip() for a in author.replace('\r', '\n').split('\n') if a.strip()]
                if not author_list:
                    failed_count += 1
                    continue

                first_author = author_list[0]
                author_parts = first_author.split(',')
                author_last_name = author_parts[0].strip()
                clean_title = title.strip()

                # Try to download
                for pdf_path_variant in [
                    f"EndNote Resource Library/IWTSC Endnote Library.Data/PDF/{author_last_name}/{clean_title}.pdf",
                    f"Documents/EndNote Resource Library/IWTSC Endnote Library.Data/PDF/{author_last_name}/{clean_title}.pdf"
                ]:
                    file_url = (
                        f"https://graph.microsoft.com/v1.0/groups/{group_id}"
                        f"/drive/root:/{pdf_path_variant}:/content"
                    )
                    pdf_response = requests.get(file_url, headers=headers, timeout=120)

                    if pdf_response.status_code == 200 and pdf_response.content.startswith(b'%PDF'):
                        # Add to zip with author/title structure
                        zip_path = f"{author_last_name}/{clean_title}.pdf"
                        zf_out.writestr(zip_path, pdf_response.content)
                        downloaded_count += 1
                        break
                else:
                    failed_count += 1

        zip_buffer.seek(0)
        return send_file(
            zip_buffer,
            mimetype='application/zip',
            as_attachment=True,
            download_name=f"Lanzi_Lab_Publications_{downloaded_count}_PDFs.zip"
        )

    except Exception as e:
        return jsonify({"error": f"Download failed: {e}"}), 500


@app.route('/api/download_pdfs', methods=['POST'])
def download_pdfs():
    if not DB_STATUS['ready']:
        return jsonify({"error": "Library not loaded"}), 503

    data = request.json
    ref_id = data.get('ref_id')

    if not ref_id:
        return jsonify({"error": "No reference ID provided"}), 400

    try:
        # Get reference details from library
        conn = sqlite3.connect(TEMP_DB)
        cursor = conn.cursor()
        cursor.execute(
            "SELECT author, title FROM refs WHERE id = ? AND trash_state = 0",
            (ref_id,)
        )
        result = cursor.fetchone()
        conn.close()

        if not result:
            return jsonify({"error": "Reference not found"}), 404

        author, title = result
        if not author or not title:
            return jsonify({"error": "Missing author or title"}), 400

        # Parse first author (last name)
        author_list = [a.strip() for a in author.replace('\r', '\n').split('\n') if a.strip()]
        if not author_list:
            return jsonify({"error": "No valid author"}), 400

        first_author = author_list[0]
        author_parts = first_author.split(',')
        author_last_name = author_parts[0].strip() if author_parts else first_author

        # Clean title for filename
        clean_title = title.strip()

        # Try to download from OneDrive
        import requests
        token = get_graph_token()
        headers = {'Authorization': f'Bearer {token}'}

        # Find the group
        resp = requests.get(
            f"https://graph.microsoft.com/v1.0/groups"
            f"?$filter=startswith(displayName,'{ONEDRIVE_GROUP_NAME}')&$select=id",
            headers=headers, timeout=30,
        )
        groups = resp.json().get('value', [])
        if not groups:
            return jsonify({"error": "Group not found"}), 500

        group_id = groups[0]['id']

        # Build the PDF path: PDF/[Author]/[Title].pdf
        # Try without "Documents" prefix first (Microsoft Graph uses drive:root as base)
        pdf_path = f"EndNote Resource Library/IWTSC Endnote Library.Data/PDF/{author_last_name}/{clean_title}.pdf"

        # Try to download the PDF
        file_url = (
            f"https://graph.microsoft.com/v1.0/groups/{group_id}"
            f"/drive/root:/{pdf_path}:/content"
        )
        r = requests.get(file_url, headers=headers, timeout=120)

        if r.status_code == 404:
            # Try alternative path with Documents prefix
            pdf_path_alt = f"Documents/EndNote Resource Library/IWTSC Endnote Library.Data/PDF/{author_last_name}/{clean_title}.pdf"
            file_url_alt = (
                f"https://graph.microsoft.com/v1.0/groups/{group_id}"
                f"/drive/root:/{pdf_path_alt}:/content"
            )
            r = requests.get(file_url_alt, headers=headers, timeout=120)
            pdf_path = pdf_path_alt

            if r.status_code == 404:
                return jsonify({
                    "error": "PDF not found on OneDrive",
                    "author": author_last_name,
                    "title": clean_title,
                    "tried_paths": [pdf_path, pdf_path_alt]
                }), 404

        if r.status_code != 200:
            return jsonify({
                "error": f"Failed to download PDF (HTTP {r.status_code})",
                "path": pdf_path,
                "response": r.text[:200] if r.text else ""
            }), 500

        # Validate content
        if not r.content or len(r.content) < 100:
            return jsonify({
                "error": "PDF file is empty or too small",
                "size": len(r.content),
                "path": pdf_path
            }), 400

        # Verify it's actually a PDF (check magic bytes)
        if not r.content.startswith(b'%PDF'):
            return jsonify({
                "error": "File does not appear to be a valid PDF",
                "first_bytes": r.content[:20].hex() if r.content else "",
                "path": pdf_path
            }), 400

        # Return the PDF
        output = BytesIO(r.content)
        output.seek(0)
        return send_file(
            output,
            mimetype='application/pdf',
            as_attachment=True,
            download_name=f"{author_last_name}_{clean_title}.pdf"
        )

    except Exception as e:
        return jsonify({"error": f"Download failed: {e}"}), 500


# ---------------------------------------------------------------------------
# Auto-sync on startup (background thread so Flask starts immediately)
# ---------------------------------------------------------------------------

def _startup_sync():
    time.sleep(3)
    # Skip sync if Azure credentials are not real
    if AZURE_TENANT_ID in ('', 'placeholder') or AZURE_CLIENT_ID in ('', 'placeholder'):
        return  # Waiting for manual file upload
    sync_from_onedrive()

Thread(target=_startup_sync, daemon=True).start()

if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000))
    app.run(debug=False, host='0.0.0.0', port=port)
