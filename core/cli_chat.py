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
        # Full conversation history in Gemini format
        self.messages: List[Dict[str, Any]] = []

    # ----------------------------------------------------------------------
    # MCP Resource & Prompt Helpers
    # ----------------------------------------------------------------------
    async def list_prompts(self) -> List[Prompt]:
        return await self.doc_client.list_prompts()

    async def list_docs_ids(self) -> List[str]:
        return await self.doc_client.read_resource("docs://documents")

    async def get_doc_content(self, doc_id: str) -> str:
        return await self.doc_client.read_resource(f"docs://documents/{doc_id}")

    async def get_prompt(self, command: str, doc_id: str) -> List[PromptMessage]:
        return await self.doc_client.get_prompt(command, {"doc_id": doc_id})

    # ----------------------------------------------------------------------
    # Internal Helpers
    # ----------------------------------------------------------------------
    async def _extract_resources(self, query: str) -> str:
        """Embed referenced documents into the query context if user mentions @doc_id."""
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

    def _convert_prompt_message_to_gemini(self, msg: PromptMessage) -> Dict[str, Any]:
        """Convert a PromptMessage to Gemini-compatible dict with 'role' + 'parts'."""
        src_role = getattr(msg, "role", "user")
        role = "model" if src_role == "assistant" else src_role if src_role in ("user", "model") else "user"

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

    # ----------------------------------------------------------------------
    # Command Handling
    # ----------------------------------------------------------------------
    async def _process_command(self, query: str) -> str | None:
        """Process slash-commands like /format."""
        if not query.startswith("/"):
            return None

        words = query.split()
        command = words[0].replace("/", "")

        if command == "format":
            if len(words) < 2:
                return "❌ Please provide a document id. Example: `/format plan.md`"

            doc_id = words[1]

            # Step 1: Get prompt template
            messages = await self.doc_client.get_prompt("format", {"doc_id": doc_id})
            gemini_msgs = self.convert_prompt_messages_to_gemini(messages)

            # Step 2: Send prompt to Gemini
            response = self.model.generate_content(contents=gemini_msgs, tools=[])
            rewritten = getattr(response, "text", "") or ""

            if not rewritten and hasattr(response, "candidates"):
                for cand in (response.candidates or []):
                    for part in getattr(cand.content, "parts", []) or []:
                        if getattr(part, "text", None):
                            rewritten += part.text

            # Step 3: Call edit_doc tool to update document
            await self.doc_client.call_tool(
                "edit_doc", {"doc_id": doc_id, "new_content": rewritten}
            )

            # Step 4: Return both confirmation + reformatted content
            return f"✅ Document `{doc_id}` reformatted successfully.\n\n📄 New content:\n{rewritten}"

        # Unknown command
        return f"❌ Unknown command: {command}"

    async def _process_query(self, query: str) -> str | None:
        # 1️⃣ Slash commands
        cmd_result = await self._process_command(query)
        if cmd_result is not None:
            return cmd_result

        # 2️⃣ Document-specific queries
        query_lower = query.lower()
        doc_ids = await self.list_docs_ids()
        matched_docs = [doc_id for doc_id in doc_ids if doc_id.lower() in query_lower]

        if matched_docs:
            for doc_id in matched_docs:
                if "read" in query_lower or "content" in query_lower:
                    content = await self.get_doc_content(doc_id)
                    assistant_text = f"📄 Content of '{doc_id}':\n{content}"
                    self.messages.append(
                        {"role": "model", "parts": [{"text": assistant_text}]}
                    )
                    return assistant_text
                elif "edit" in query_lower or "update" in query_lower:
                    assistant_text = f"✏️ You can edit '{doc_id}' using the MCP tool."
                    self.messages.append(
                        {"role": "model", "parts": [{"text": assistant_text}]}
                    )
                    return assistant_text

        # 3️⃣ Fallback → forward to Gemini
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

Answer the user's question directly and concisely.
"""
        self.messages.append({"role": "user", "parts": [{"text": prompt_text}]})
        return None  # → let Gemini handle

    # ----------------------------------------------------------------------
    # Entry Point
    # ----------------------------------------------------------------------
    async def run(self, user_input: str) -> str:
        """Send user input to MCP tools or Gemini and return the assistant's reply."""
        # Try MCP tools first
        mcp_response = await self._process_query(user_input)
        if mcp_response is not None:
            return mcp_response

        # Otherwise, call Gemini
        well_formed = [
            m for m in self.messages if isinstance(m, dict) and "role" in m and "parts" in m
        ]
        self.messages = well_formed

        response = self.model.generate_content(contents=self.messages, tools=[])
        assistant_text = getattr(response, "text", "") or ""

        if not assistant_text and hasattr(response, "candidates"):
            try:
                for cand in (response.candidates or []):
                    for part in getattr(cand.content, "parts", []) or []:
                        if getattr(part, "text", None):
                            assistant_text += part.text
            except Exception:
                pass

        self.messages.append(
            {"role": "model", "parts": [{"text": assistant_text or ""}]}
        )
        return assistant_text
