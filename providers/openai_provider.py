"""OpenAI (GPT) provider."""

import openai

from providers.errors import InvalidAPIKeyError


def create_client(api_key: str):
    """Create an OpenAI SDK client."""
    return openai.OpenAI(api_key=api_key)


def stream(client, model: str, max_tokens: int, prompt: str):
    """Yield text chunks from the OpenAI Chat Completions streaming API."""
    try:
        completion_stream = client.chat.completions.create(
            model=model,
            # GPT-5+ reasoning models reject the deprecated max_tokens param.
            max_completion_tokens=max_tokens,
            messages=[{"role": "user", "content": prompt}],
            stream=True,
        )
        for chunk in completion_stream:
            # Skip role-only deltas, empty-choices chunks, and the final
            # chunk whose delta.content is None.
            if chunk.choices and chunk.choices[0].delta and chunk.choices[0].delta.content:
                yield chunk.choices[0].delta.content
    except openai.AuthenticationError as e:
        raise InvalidAPIKeyError(str(e)) from e
