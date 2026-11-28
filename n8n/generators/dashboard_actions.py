"""Generates n8n/workflows/dashboard_actions.json.

    python n8n/generators/dashboard_actions.py            # rewrites the committed workflow
    python n8n/generators/dashboard_actions.py out.json   # writes somewhere else

Why a generator: seven endpoints share one shape (authenticate, call admin_api() in the database,
relay its JSON as HTTP 200 or 400), and a script keeps them identical. The other workflows are
hand-built and exported from the n8n editor, so their JSON is the source of truth. A test checks
that this script's output matches the committed file, so the two cannot drift apart.

Answering a question also indexes the question and answer into the knowledge base, so the
assistant can use the owner's answer from then on.
"""

import json
import sys
from pathlib import Path

PG = {"postgres": {"id": "pg-clinic", "name": "Clinic Postgres"}}
AUTH = {"httpHeaderAuth": {"id": "dashboard-header", "name": "Dashboard access key"}}
OLLAMA = {"ollamaApi": {"id": "ollama-local", "name": "Local Ollama"}}

# (admin_api action, HTTP method, webhook path, where the arguments come from in the request)
ENDPOINTS = [
    ("slots", "GET", "dashboard-slots", "query"),
    ("book", "POST", "dashboard-book", "body"),
    ("cancel", "POST", "dashboard-cancel", "body"),
    ("block", "POST", "dashboard-block", "body"),
    ("unblock", "POST", "dashboard-unblock", "body"),
    ("callback_done", "POST", "dashboard-callback-done", "body"),
    ("answer", "POST", "dashboard-answer", "body"),
]

BODY = "={{ $json.data.ok ? $json.data.data : { error: $json.data.error } }}"
CODE = "={{ $json.data.ok ? 200 : 400 }}"


def build() -> dict:
    nodes, conns = [], {}
    y = 0
    for action, method, path, source in ENDPOINTS:
        nodes.append({
            "id": f"{action}-in", "name": f"{action} request", "type": "n8n-nodes-base.webhook", "typeVersion": 2.2,
            "position": [0, y], "webhookId": path, "credentials": AUTH,
            "parameters": {"httpMethod": method, "path": path, "authentication": "headerAuth",
                           "responseMode": "responseNode", "options": {"allowedOrigins": "*"}},
        })
        nodes.append({
            "id": f"{action}-db", "name": f"{action} database", "type": "n8n-nodes-base.postgres", "typeVersion": 2.6,
            "position": [300, y], "credentials": PG,
            "parameters": {"resource": "database", "operation": "executeQuery",
                           "query": f"SELECT admin_api('{action}', $1::jsonb) AS data",
                           "options": {"queryReplacement": "={{ [ JSON.stringify($json." + source + " || {}) ] }}"}},
        })
        nodes.append({
            "id": f"{action}-out", "name": f"{action} response", "type": "n8n-nodes-base.respondToWebhook", "typeVersion": 1.4,
            "position": [600, y],
            "parameters": {"respondWith": "json", "responseBody": BODY, "options": {"responseCode": CODE}},
        })
        conns[f"{action} request"] = {"main": [[{"node": f"{action} database", "type": "main", "index": 0}]]}
        conns[f"{action} database"] = {"main": [[{"node": f"{action} response", "type": "main", "index": 0}]]}
        y += 200

    # Answering a question also teaches the assistant: index "Question / Answer" into the knowledge base.
    conns["answer database"]["main"][0].append({"node": "only answered", "type": "main", "index": 0})
    base_y = y
    nodes += [
        {"id": "faq-filter", "name": "only answered", "type": "n8n-nodes-base.filter", "typeVersion": 2.4,
         "position": [900, base_y - 200],
         "parameters": {"conditions": {"options": {"caseSensitive": True, "leftValue": "", "typeValidation": "loose", "version": 2},
                                       "conditions": [{"id": "is-answered", "leftValue": "={{ $json.data.ok && $json.data.data.status }}",
                                                       "rightValue": "answered", "operator": {"type": "string", "operation": "equals"}}],
                                       "combinator": "and"}, "options": {}}},
        {"id": "faq-prepare", "name": "prepare faq text", "type": "n8n-nodes-base.postgres", "typeVersion": 2.6,
         "position": [1150, base_y - 200], "credentials": PG,
         "parameters": {"resource": "database", "operation": "executeQuery",
                        "query": "WITH d AS (DELETE FROM doc_chunks WHERE metadata->>'filename' = $1::text RETURNING 1) "
                                 "SELECT ('Question: ' || $2::text || E'\\nAnswer: ' || $3::text) AS text, $1::text AS filename, "
                                 "md5($2::text || $3::text) AS hash",
                        "options": {"queryReplacement": "={{ [ 'faq-' + $json.data.data.id, $json.data.data.question, $json.data.data.answer ] }}"}}},
        {"id": "faq-index", "name": "index faq", "type": "@n8n/n8n-nodes-langchain.vectorStorePGVector", "typeVersion": 1.4,
         "position": [1400, base_y - 200], "credentials": PG,
         "parameters": {"mode": "insert", "tableName": "doc_chunks", "embeddingBatchSize": 10,
                        "options": {"skipInitializationCheck": True}}},
        {"id": "faq-emb", "name": "faq embeddings", "type": "@n8n/n8n-nodes-langchain.embeddingsOllama", "typeVersion": 1,
         "position": [1350, base_y + 40], "credentials": OLLAMA, "parameters": {"model": "nomic-embed-text:latest"}},
        {"id": "faq-loader", "name": "faq loader", "type": "@n8n/n8n-nodes-langchain.documentDefaultDataLoader", "typeVersion": 1.1,
         "position": [1550, base_y + 40],
         "parameters": {"dataType": "json", "jsonMode": "expressionData", "jsonData": "={{ $json.text }}", "textSplittingMode": "custom",
                        "options": {"metadata": {"metadataValues": [{"name": "filename", "value": "={{ $json.filename }}"},
                                                                      {"name": "source_hash", "value": "={{ $json.hash }}"}]}}}},
        {"id": "faq-split", "name": "faq splitter", "type": "@n8n/n8n-nodes-langchain.textSplitterRecursiveCharacterTextSplitter",
         "typeVersion": 1, "position": [1550, base_y + 240],
         # large enough that a question and its answer stay in one chunk
         "parameters": {"chunkSize": 3000, "chunkOverlap": 0}},
    ]
    conns["only answered"] = {"main": [[{"node": "prepare faq text", "type": "main", "index": 0}]]}
    conns["prepare faq text"] = {"main": [[{"node": "index faq", "type": "main", "index": 0}]]}
    conns["faq embeddings"] = {"ai_embedding": [[{"node": "index faq", "type": "ai_embedding", "index": 0}]]}
    conns["faq loader"] = {"ai_document": [[{"node": "index faq", "type": "ai_document", "index": 0}]]}
    conns["faq splitter"] = {"ai_textSplitter": [[{"node": "faq loader", "type": "ai_textSplitter", "index": 0}]]}

    return {"id": "clinic-dashboard-actions", "name": "Dashboard Actions", "nodes": nodes, "connections": conns,
            "settings": {"executionOrder": "v1", "timezone": "Asia/Kolkata"}, "active": False}


if __name__ == "__main__":
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent / "workflows" / "dashboard_actions.json"
    wf = build()
    out.write_text(json.dumps(wf, indent=2), encoding="utf-8")
    print(f"wrote {out} ({len(wf['nodes'])} nodes)")
