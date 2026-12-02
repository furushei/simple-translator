"""Anthropic (Claude) provider."""

import anthropic

from providers.errors import InvalidAPIKeyError


def create_client(api_key: str):
    """Create an Anthropic SDK client."""
    return anthropic.Anthropic(api_key=api_key)


def stream(client, model: str, max_tokens: int, prompt: str):
    """Yield text chunks from the Anthropic Messages streaming API."""
    try:
        with client.messages.stream(
            model=model,
            max_tokens=max_tokens,
            messages=[{"role": "user", "content": prompt}],
        ) as message_stream:
            yield from message_stream.text_stream
    except anthropic.AuthenticationError as e:
        raise InvalidAPIKeyError(str(e)) from e
