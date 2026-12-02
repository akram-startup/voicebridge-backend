import sys
import os
import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from typing import Optional, List, Any
import csv

app = FastAPI(title="Bob Fruitlet Mock API", version="1.0.0")

# Add CORS middleware to allow frontend to call this API
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

BOB_CSV = r"C:\Users\skakr\Downloads\VoiceBridge\resources\EXP. BOB+FRUITLET.xlsx (Converted - 2026-11-20 11_50) - EXPENSES BOB.csv"
FRUITLET_CSV = r"C:\Users\skakr\Downloads\VoiceBridge\resources\EXP. BOB+FRUITLET.xlsx (Converted - 2026-11-20 11_50) - EXPENSES FRUITLET.csv"

def load_csv_data(filepath, source_name):
    records = []
    if os.path.exists(filepath):
        try:
            with open(filepath, mode="r", encoding="utf-8") as f:
                reader = csv.DictReader(f)
                for row in reader:
                    row["source_file"] = source_name
                    records.append(row)
        except Exception as e:
            print(f"Error reading {filepath}: {e}")
    return records

all_records = load_csv_data(BOB_CSV, "BOB") + load_csv_data(FRUITLET_CSV, "FRUITLET")

@app.get("/.skill-card")
def get_skill_card():
    return {
        "api_name": "Bob Fruitlet Internal Expense & Procurement API",
        "version": "1.0.0",
        "description": "Internal REST service for managing daily market purchases, vendor bills, and operational expenses.",
        "skills": [
            {
                "path": "/procurement/expenses",
                "method": "GET",
                "summary": "Get expense records",
                "description": "Retrieve a list of logged procurement items and expenses with optional date and category filters.",
                "parameters": ["date", "category", "flag", "limit"]
            },
            {
                "path": "/procurement/expenses",
                "method": "POST",
                "summary": "Add an expense entry",
                "description": "Record a new market procurement entry, vendor payment, or staff provision.",
                "parameters": []
            },
            {
                "path": "/procurement/expenses/{id}",
                "method": "GET",
                "summary": "Get expense by ID",
                "description": "Retrieve specific expense details by record ID.",
                "parameters": ["id"]
            },
            {
                "path": "/procurement/expenses/search-by-item",
                "method": "GET",
                "summary": "Search expenses by item name",
                "description": "Search historical purchase logs by item name (e.g., Apple, Pineapple, Wrap Box).",
                "parameters": ["item_name"]
            },
            {
                "path": "/reports/category-summary",
                "method": "GET",
                "summary": "Category summary report",
                "description": "Get monthly or categorical expense totals and summaries.",
                "parameters": ["month"]
            }
        ]
    }

@app.get("/procurement/expenses")
def get_expenses(
    date: Optional[str] = None,
    category: Optional[str] = None,
    flag: Optional[str] = None,
    limit: int = 20
):
    filtered = all_records
    if date:
        filtered = [r for r in filtered if r.get("date") == date]
    if category:
        filtered = [r for r in filtered if r.get("category") == category]
    if flag:
        filtered = [r for r in filtered if r.get("flag") == flag]
    return filtered[:limit]

@app.get("/procurement/expenses/{id}")
def get_expense_by_id(id: int):
    record = next((r for r in all_records if r.get("id") == str(id) or r.get("id") == id), None)
    if not record:
        raise HTTPException(status_code=404, detail="Expense not found")
    return record

@app.get("/procurement/expenses/search-by-item")
def search_expenses_by_item(item_name: str):
    filtered = [r for r in all_records if item_name.lower() in r.get("items", "").lower()]
    return filtered

@app.get("/reports/category-summary")
def category_summary(month: Optional[str] = None):
    return {
        "status": "success",
        "summary": "Category summary report generated successfully from database.",
        "total_records": len(all_records)
    }

@app.get("/health")
def health():
    return {"status": "healthy", "records": len(all_records)}

if __name__ == "__main__":
    print("[+] Mock API starting on port 8001...", flush=True)
    uvicorn.run(app, host="0.0.0.0", port=8001)
