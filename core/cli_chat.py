# core/cli_chat.py
from typing import List, Tuple, Dict, Any
from mcp.types import Prompt, PromptMessage
from core.chat import Chat
from mcp_client import MCPClient

MessageParam = Dict[str, Any]


class CliChat(Chat):
    def __init__(
        self,
        doc_client: MCPClient,
        clients: dict[str, MCPClient],
        gemini_model: str,
        api_key: str,
    ):
        super().__init__(clients=clients, gemini_model=gemini_model, api_key=api_key)
        self.doc_client: MCPClient = doc_client
        # Full conversation history in Gemini format: [{"role": "user|model", "parts": [{"text": "..."}]}]
        self.messages: List[Dict[str, Any]] = []

    async def list_prompts(self) -> List[Prompt]:
        return await self.doc_client.list_prompts()

    async def list_docs_ids(self) -> List[str]:
        return await self.doc_client.read_resource("docs://documents")

    async def get_doc_content(self, doc_id: str) -> str:
        return await self.doc_client.read_resource(f"docs://documents/{doc_id}")

    async def get_prompt(self, command: str, doc_id: str) -> List[PromptMessage]:
        return await self.doc_client.get_prompt(command, {"doc_id": doc_id})

    async def _extract_resources(self, query: str) -> str:
        mentions = [word[1:] for word in query.split() if word.startswith("@")]
        doc_ids = await self.list_docs_ids()
        mentioned_docs: List[Tuple[str, str]] = []

        for doc_id in doc_ids:
            if doc_id in mentions:
                content = await self.get_doc_content(doc_id)
                mentioned_docs.append((doc_id, content))

        return "".join(
            f'\n<document id="{doc_id}">\n{content}\n</document>\n'
            for doc_id, content in mentioned_docs
        )

    async def _process_command(self, query: str) -> bool:
        if not query.startswith("/"):
            return False

        words = query.split()
        command = words[0].replace("/", "")
        messages = await self.doc_client.get_prompt(command, {"doc_id": words[1]})

        # Convert MCP PromptMessages to Gemini messages (role + parts)
        self.messages += self.convert_prompt_messages_to_gemini(messages)
        return True

    async def _process_query(self, query: str):
        if await self._process_command(query):
            return

        added_resources = await self._extract_resources(query)
        prompt_text = f"""
The user has a question:
<query>
{query}
</query>

The following context may be useful in answering their question:
<context>
{added_resources}
</context>

Answer the user's question directly and concisely. Start with the exact information they need.
"""
        # Append as a user message (Gemini requires role)
        self.messages.append({"role": "user", "parts": [{"text": prompt_text}]})

    def _convert_prompt_message_to_gemini(self, msg: PromptMessage) -> Dict[str, Any]:
        """Convert a PromptMessage to Gemini-compatible dict with 'role' + 'parts'."""
        # Map roles: 'assistant' -> 'model', others -> 'user'
        src_role = getattr(msg, "role", "user")
        if src_role == "assistant":
            role = "model"
        elif src_role in ("user", "model"):
            role = src_role
        else:
            role = "user"

        # Extract text from various MCP content shapes
        text = ""
        content = getattr(msg, "content", "")
        if isinstance(content, str):
            text = content
        elif isinstance(content, dict) and content.get("type") == "text":
            text = content.get("text", "")
        elif isinstance(content, list):
            texts = [
                item.get("text", "")
                for item in content
                if isinstance(item, dict) and item.get("type") == "text"
            ]
            text = "\n".join(texts)

        return {"role": role, "parts": [{"text": text}]}

    def convert_prompt_messages_to_gemini(
        self, prompt_messages: List[PromptMessage]
    ) -> List[Dict[str, Any]]:
        return [self._convert_prompt_message_to_gemini(m) for m in prompt_messages]

    async def run(self, user_input: str) -> str:
        """Send user input to Gemini and return the assistant's reply."""
        await self._process_query(user_input)

        # Safety: keep only well-formed messages (role + parts)
        well_formed = []
        for m in self.messages:
            if isinstance(m, dict) and "role" in m and "parts" in m:
                well_formed.append(m)
        self.messages = well_formed

        # Call Gemini with the full history
        response = self.model.generate_content(
            contents=self.messages,
            tools=[],
        )

        # Preferred: read the convenience property
        assistant_text = getattr(response, "text", "") or ""

        # Fallback if text is empty (rare)
        if not assistant_text and hasattr(response, "candidates"):
            try:
                for cand in (response.candidates or []):
                    for part in getattr(cand.content, "parts", []) or []:
                        if getattr(part, "text", None):
                            assistant_text += part.text
            except Exception:
                pass

        # Append assistant message back to history with proper role
        self.messages.append({"role": "model", "parts": [{"text": assistant_text or ""}]})
        return assistant_text

