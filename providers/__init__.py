"""Translation API providers.

Each provider lives in its own module exposing ``create_client(api_key)`` and
``stream(client, model, max_tokens, prompt)``. Provider modules import their SDK
at module level, so they are loaded lazily via ``main.get_provider``.

Keep this file free of imports: importing any provider submodule runs it
first, so importing submodules here would load every SDK at once (and the
submodules' own imports of shared definitions would become circular). Put
shared definitions in dedicated modules such as ``providers.errors``.
"""
