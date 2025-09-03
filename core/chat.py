from typing import List, Dict, Any
import google.generativeai as genai
from mcp_client import MCPClient
from core.tools import ToolManager


class Chat:
    def __init__(self, gemini_model: str, api_key: str, clients: dict[str, MCPClient]):
        # Configure Gemini
        genai.configure(api_key=api_key)
        self.model = genai.GenerativeModel(gemini_model)
        self.clients: dict[str, MCPClient] = clients
        self.messages: List[Dict[str, Any]] = []  # conversation history

    async def _process_query(self, query: str) -> None:
        """Add user query to message history."""
        self.messages.append({"role": "user", "parts": [query]})

    async def run(self, query: str) -> str:
        """Main chat loop handling Gemini + tool calls."""
        final_text_response = ""
        await self._process_query(query)

        max_iterations = 10  # safeguard
        for _ in range(max_iterations):
            # Send conversation to Gemini
            response = self.model.generate_content(
                contents=self.messages,
                tools=await ToolManager.get_all_tools(self.clients),
            )

            # Convert Gemini response to assistant message
            assistant_text = ""
            if response.candidates and response.candidates[0].content.parts:
                for part in response.candidates[0].content.parts:
                    if "text" in part:
                        assistant_text += part.text

            self.messages.append({"role": "assistant", "parts": [assistant_text]})

            # Handle tool calls (if any)
            tool_calls = getattr(response.candidates[0], "function_calls", None)
            if tool_calls:
                print("🔧 Tool requested:", tool_calls)
                tool_result_parts = await ToolManager.execute_tool_requests(
                    self.clients, response
                )
                self.messages.append({"role": "user", "parts": tool_result_parts})
            else:
                final_text_response = assistant_text
                break

        return final_text_response
