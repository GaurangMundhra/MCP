# core/gemini.py
import google.generativeai as genai

class Gemini:
    def __init__(self, model: str, api_key: str):
        genai.configure(api_key=api_key)
        self.model_name = model
        self.client = genai.GenerativeModel(model)

    def add_user_message(self, messages: list, message):
        messages.append({"role": "user", "content": message})

    def add_assistant_message(self, messages: list, message):
        messages.append({"role": "assistant", "content": message})

    def text_from_message(self, message):
        if hasattr(message, "text"):
            return message.text
        return str(message)

    def chat(
        self,
        messages,
        system=None,
        temperature=1.0,
        stop_sequences=[],
        tools=None,
        thinking=False,  # not supported in Gemini
        thinking_budget=1024,
    ):
        # Convert messages into format Gemini expects
        history = []
        for msg in messages:
            role = "user" if msg["role"] == "user" else "model"
            history.append({"role": role, "parts": [msg["content"]]})

        chat_session = self.client.start_chat(history=history)
        response = chat_session.send_message(
            messages[-1]["content"], generation_config={"temperature": temperature}
        )
        return response
