from restaurant_db import initialize_database
from restaurant_chatbot import RestaurantChatbot


def main() -> None:
    db_path = "restaurant.sqlite"
    initialize_database(db_path)
    bot = RestaurantChatbot(db_path)

    print("🍽️ Sunset Bistro Chatbot is ready! (Type 'exit' to quit)\n")

    while True:
        user_input = input("You: ").strip()
        if not user_input:
            continue
        if user_input.lower() in {"exit", "quit"}:
            print("Goodbye!")
            break

        response = bot.answer(user_input)
        print(f"Bot: {response}\n")


if __name__ == "__main__":
    main()