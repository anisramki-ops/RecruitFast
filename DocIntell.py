import os
import json
from datetime import datetime
from azure.core.credentials import AzureKeyCredential
from azure.ai.documentintelligence import DocumentIntelligenceClient
from docx import Document  # if used
from docx2pdf import convert

# ========================================
# CONFIGURATION
# ========================================
endpoint = "enpoint"
api_key = "api_key"
model_id = "model_id"

input_folder = r"input-path"  # folder containing local PDFs
pdf_folder = r"pdf-path"
output_folder = r"output-path"
log_file = r"log-path\Resume_Processing_Log.txt"


# Ensure folders exist
os.makedirs(pdf_folder, exist_ok=True)
os.makedirs(output_folder, exist_ok=True)

# ========================================
# INITIALIZE CLIENT
# ========================================
client = DocumentIntelligenceClient(
    endpoint=endpoint,
    credential=AzureKeyCredential(api_key)
)

# ========================================
# LOGGING
# ========================================
def log(message):
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with open(log_file, "a", encoding="utf-8") as lf:
        lf.write(f"[{timestamp}] {message}\n")
    print(message)

# ========================================
# SAFE FIELD VALUE EXTRACTION
# ========================================
def get_field_value(field):
    """Safely extract the Python value from a DocumentField (old SDK)."""
    if field is None:
        return None

    if getattr(field, "value", None) is not None:
        return field.value
    if getattr(field, "value_array", None):
        return [get_field_value(f) for f in field.value_array if f is not None]
    if getattr(field, "value_object", None):
        return {k: get_field_value(v) for k, v in field.value_object.items() if v is not None}

    return getattr(field, "content", None)

# ========================================
# CONVERT RESULT TO JSON
# ========================================
def analyze_result_to_json(result):
    """Convert AnalyzeResult object into clean JSON."""
    documents_json = []

    if hasattr(result, "documents") and result.documents:
        for doc in result.documents:
            fields_json = {}
            if hasattr(doc, "fields") and doc.fields:
                for name, field in doc.fields.items():
                    fields_json[name] = get_field_value(field)

            documents_json.append({
                "doc_type": getattr(doc, "doc_type", None),
                "fields": fields_json
            })
    else:
        documents_json.append({
            "doc_type": None,
            "fields": {}
        })

    return {"documents": documents_json}

# ========================================
# MAIN PIPELINE
# ========================================
log("===== Starting bulk resume extraction =====")

for filename in os.listdir(input_folder):
    file_path = os.path.join(input_folder, filename)
    name, ext = os.path.splitext(filename)
    ext = ext.lower()

    try:
        # Step 1: Convert Word → PDF
        if ext in [".docx", ".doc"]:
            pdf_path = os.path.join(pdf_folder, f"{name}.pdf")
            convert(file_path, pdf_path)
            log(f"🔹 Converted {filename} → {os.path.basename(pdf_path)}")
        elif ext == ".pdf":
            pdf_path = file_path
        else:
            log(f"⚠️ Skipping unsupported file type: {filename}")
            continue

        # Step 2: Send to Document Intelligence
        with open(pdf_path, "rb") as f:
            poller = client.begin_analyze_document(model_id=model_id, body=f.read())
            result = poller.result()

        # Step 3: Convert Result → JSON
        json_result = analyze_result_to_json(result)

        # Step 4: Save JSON
        json_filename = f"{name}.json"
        json_path = os.path.join(output_folder, json_filename)
        with open(json_path, "w", encoding="utf-8") as jf:
            json.dump(json_result, jf, indent=2, ensure_ascii=False)

        if not (hasattr(result, "documents") and result.documents):
            log(f"⚠️ No documents detected in {filename}")
        else:
            log(f"✅ Processed successfully: {filename} → {json_filename}")

    except Exception as e:
        log(f"❌ Error processing {filename}: {e}")

# ========================================
# CONVERT ALL JSON → JSONL
# ========================================
log("===== Converting all JSON files to JSONL =====")

for filename in os.listdir(output_folder):
    if filename.endswith(".json"):
        json_path = os.path.join(output_folder, filename)
        jsonl_path = os.path.join(output_folder, filename.replace(".json", ".jsonl"))

        try:
            with open(json_path, "r", encoding="utf-8") as f:
                data = json.load(f)

            with open(jsonl_path, "w", encoding="utf-8") as f:
                # If the JSON contains a list of documents
                if isinstance(data, list):
                    for record in data:
                        f.write(json.dumps(record, ensure_ascii=False) + "\n")
                # Otherwise, write the whole object as one JSON line
                else:
                    f.write(json.dumps(data, ensure_ascii=False) + "\n")

            log(f"📄 Converted {filename} → {os.path.basename(jsonl_path)}")

        except Exception as e:
            log(f"❌ Error converting {filename} to JSONL: {e}")

log("===== Resume extraction and JSONL conversion completed =====")
