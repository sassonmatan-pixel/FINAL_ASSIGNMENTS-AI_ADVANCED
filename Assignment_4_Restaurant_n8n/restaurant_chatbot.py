"""LangChain chatbot that routes questions to menu/details/other."""

import os
from datetime import date
from typing import List
import json
import re
import requests
from dotenv import load_dotenv
from langchain_google_genai import ChatGoogleGenerativeAI
from restaurant_db import get_restaurant_details_and_hours, search_menu_items, book_reservation, cancel_reservation
from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import ChatPromptTemplate

# Load GOOGLE_API_KEY and N8N_WEBHOOK_URL from the .env file.
load_dotenv()


class RestaurantChatbot:
    """RAG-style restaurant assistant backed by SQLite tables."""

    def __init__(self, db_path: str, model_name: str = "gemini-3.5-flash-lite") -> None:
        self.db_path = db_path
        self.llm = None

        if os.getenv("GOOGLE_API_KEY"):
            self.llm = ChatGoogleGenerativeAI(model=model_name)

        # ── CLASSIFIER PROMPT ────────────────────────────────────────────
        # This prompt instructs the LLM to return exactly one word:
        # "menu", "details", or "other". The | pipe syntax chains the
        # prompt → LLM → parser together into a reusable "chain".
        self.classifier_prompt = ChatPromptTemplate.from_messages(
            [
                (
                    "system",
                    "You are a router. Classify each question as exactly one label: "
                    "menu, details, or other. Return only the label.",
                ),
                ("human", "Question: {question}"),
            ]
        )

        # ── ANSWER PROMPT ────────────────────────────────────────────────
        # The {context} placeholder will be filled with the SQLite rows we
        # retrieved. Grounding the LLM in real data prevents hallucination.
        self.answer_prompt = ChatPromptTemplate.from_messages(
            [
                (
                    "system",
                    "You are a helpful restaurant assistant. Use only the provided context. "
                    "If context does not contain the answer, say you are not sure and ask a clarifying question. "
                    "Never ask which restaurant the user means.",
                ),
                ("human", "Question: {question}\n\nContext:\n{context}"),
            ]
        )

    def classify_question(self, question: str) -> str:
        """Use the LLM to classify the user's intent."""
        if not self.llm:
            return "general"

        classify_prompt = ChatPromptTemplate.from_messages([
            ("system",
             "You are a router for a restaurant chatbot. "
             "Classify the user message into exactly one of these categories:\n"
             "  reservation   — user wants to book a table\n"
             "  cancellation  — user wants to cancel an existing booking\n"
             "  menu          — questions about food, drinks, or prices\n"
             "  hours         — questions about opening hours or location\n"
             "  general       — anything else\n"
             "Return ONLY the single category word. No punctuation, no explanation."),
            ("human", "{question}")
        ])

        chain = classify_prompt | self.llm | StrOutputParser()
        result = chain.invoke({"question": question}).strip().lower()
        valid = {"reservation", "cancellation", "menu", "hours", "general"}
        return result if result in valid else "general"

    def _build_menu_context(self, question: str) -> tuple[str, bool]:
        # Search the database for items matching the question's keywords.
        rows = search_menu_items(self.db_path, question)
        if not rows:
            return "No menu records matched the question.", False

        lines: List[str] = []
        for row in rows:
            # Convert SQLite integers (0/1) to human-readable labels.
            veg    = "vegetarian"        if row["is_vegetarian"] else "non-vegetarian"
            spicy  = "spicy"              if row["is_spicy"]      else "not spicy"
            status = "available"          if row["is_available"]  else "currently unavailable"
            lines.append(
                f"- {row['item_name']} ({row['category']}): {row['description']} | "
                f"${row['price']:.2f} | {veg}, {spicy}, {status}"
            )
        return "\n".join(lines), True

    def _build_details_context(self) -> str:
        details, hours = get_restaurant_details_and_hours(self.db_path)
        if not details:
            return "No restaurant details found."

        # Format the single restaurant row as readable key-value text.
        details_text = (
            f"Name: {details['name']}\n"
            f"Address: {details['address']}\n"
            f"Phone: {details['phone']}\n"
            f"Email: {details['email']}\n"
            f"Website: {details['website']}"
        )

        # Build one line per weekday, appending any notes in parentheses.
        hours_lines = [
            f"- {h['day_of_week']}: {h['open_time']} to {h['close_time']}"
            + (f" ({h['notes']})" if h.get("notes") else "")
            for h in hours
        ]
        return details_text + "\n\nOpening Hours:\n" + "\n".join(hours_lines)

    def answer(self, question: str) -> str:
        """Route question, retrieve matching SQLite data, and generate an answer."""
        # Step 1: find out which data source we need.
        route = self.classify_question(question)

        # Step 2: fetch the relevant rows from the database.
        if route == "menu":
            context, has_match = self._build_menu_context(question)
            if not has_match:
                return (
                    "I could not find that item in the current menu. "
                    "Ask me to list available mains, starters, desserts, or drinks."
                )
        elif route == "hours":
            context = self._build_details_context()
        elif route == "reservation":
            return self._handle_reservation(question)
        elif route == "cancellation":
            return self._handle_cancellation(question)
        else:
            # Off-topic — no database access needed, return a polite refusal.
            return (
                "I can help with menu items, prices, ingredients, and restaurant details "
                "like opening hours, phone, and address."
            )

        # Step 3: if no LLM, return the raw context directly (free fallback mode).
        if not self.llm:
            return f"(Local fallback, no Google API key configured)\n{context}"

        # Step 4: hand the context to the LLM and let it write a friendly answer.
        chain = self.answer_prompt | self.llm | StrOutputParser()
        return chain.invoke({"question": question, "context": context})

    def _handle_reservation(self, question: str) -> str:
        """Extract structured reservation details, save to SQLite, and notify n8n."""
        if not self.llm:
            return "Please call us directly to make a reservation!"

        extract_prompt = ChatPromptTemplate.from_messages([
            ("system",
             "Extract reservation details from the message. "
             "Return ONLY valid JSON with keys: "
             "customer_name, date, time, party_size, contact. "
             "Today is {today}. Convert relative dates such as 'tomorrow' to YYYY-MM-DD "
             "and times to 24-hour HH:MM. "
             "Use null for missing fields. No explanation, no markdown."),
            ("human", "{question}")
        ])

        chain = extract_prompt | self.llm | StrOutputParser()
        raw = chain.invoke({
            "question": question,
            "today": date.today().strftime("%A, %Y-%m-%d"),
        }).strip()
        raw = re.sub(r"^```(?:json)?|```$", "", raw, flags=re.MULTILINE).strip()

        try:
            details = json.loads(raw)
            required = ["customer_name", "date", "time", "party_size"]
            if not all(details.get(k) for k in required):
                return ("I need your name, date, time, and party size. "
                        "Example: 'Table for 2 on Friday at 7pm, name is Sara'")

            res_id = book_reservation(
                self.db_path,
                details["customer_name"],
                str(details["date"]),
                str(details["time"]),
                int(details["party_size"]),
                details.get("contact")
            )
            self._notify_n8n({**details, "id": res_id}, event="reservation")

            return (f"✅ Reservation confirmed!\n"
                    f"Name: {details['customer_name']}\n"
                    f"Date: {details['date']} at {details['time']}\n"
                    f"Party of {details['party_size']} · Booking #{res_id}")
        except (json.JSONDecodeError, ValueError):
            return "Sorry, I couldn't process that. Please try again."

    def _handle_cancellation(self, question: str) -> str:
        """Extract booking ID, cancel in SQLite, and notify n8n."""
        match = re.search(r'\b(\d+)\b', question)
        if match:
            res_id = int(match.group(1))
            # Only notify n8n if a confirmed booking was really cancelled.
            if not cancel_reservation(self.db_path, res_id):
                return f"I could not find an active reservation #{res_id}."
            self._notify_n8n({"id": res_id}, event="cancellation")
            return f"Reservation #{res_id} has been cancelled."
        return "Please provide your booking ID number to cancel."

    def _notify_n8n(self, data: dict, event: str) -> None:
        """Fire-and-forget webhook to n8n. Never crashes the chatbot."""
        webhook_url = os.getenv("N8N_WEBHOOK_URL")
        if not webhook_url:
            return
        try:
            requests.post(
                webhook_url,
                json={**data, "event": event},
                timeout=5
            )
        except Exception:
            pass