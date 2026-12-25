"""Gradio chat UI for the restaurant chatbot."""

import gradio as gr

from restaurant_chatbot import RestaurantChatbot
from restaurant_db import initialize_database

DB_PATH = "restaurant.sqlite"

initialize_database(DB_PATH)
bot = RestaurantChatbot(DB_PATH)


def respond(message, history):
    """Gradio calls this function for every message the user sends."""
    return bot.answer(message)


demo = gr.ChatInterface(
    fn=respond,
    title="Sunset Bistro Chatbot",
    description="Ask about the menu or opening hours, book a table, or cancel a booking.",
)

if __name__ == "__main__":
    demo.launch()
