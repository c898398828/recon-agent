"""WebSocket message types (passed as JSON over WS)."""

# Client -> Server
USER_MESSAGE = "user_message"  # {type, content}
PERMISSION_RESPONSE = "permission_response"  # {type, tool_use_id, approved}

# Server -> Client
ASSISTANT_CHUNK = "assistant_chunk"  # {type, text}
TOOL_CALL = "tool_call"  # {type, tool, input, id}
TOOL_RESULT = "tool_result"  # {type, tool_use_id, content/error}
PERMISSION_REQUEST = "permission_request"  # {type, tool, input, reason, tool_use_id}
TURN_END = "turn_end"
