"""Unit tests for main.py (SimpleTranslatorApp)."""

import json
import os
import subprocess
import sys
import tempfile
import textwrap
import unittest
from unittest.mock import MagicMock, patch

# ---------------------------------------------------------------------------
# Mock GUI / external dependencies before importing main so that the module
# can be loaded in a headless / CI environment without a real display.
# ---------------------------------------------------------------------------

# tkinter – replaced with a MagicMock so every attribute access returns a
# further MagicMock (tk.END, tk.Tk, tk.Frame, …).
_tk_mock = MagicMock()
sys.modules["tkinter"] = _tk_mock
sys.modules["tkinter.ttk"] = MagicMock()
# "from tkinter import messagebox" resolves to sys.modules["tkinter.messagebox"]
_messagebox_mock = MagicMock()
sys.modules["tkinter.messagebox"] = _messagebox_mock

# pyperclip
_pyperclip_mock = MagicMock()
sys.modules["pyperclip"] = _pyperclip_mock

# anthropic – we need AuthenticationError to be a *real* exception class so
# that the `except anthropic.AuthenticationError:` clause in main.py works.
_anthropic_mock = MagicMock()
_anthropic_mock.AuthenticationError = type("AuthenticationError", (Exception,), {})
sys.modules["anthropic"] = _anthropic_mock

# openai – same treatment as anthropic.
_openai_mock = MagicMock()
_openai_mock.AuthenticationError = type("AuthenticationError", (Exception,), {})
sys.modules["openai"] = _openai_mock

# python-dotenv (load_dotenv is called at module level)
sys.modules["dotenv"] = MagicMock()

# ---------------------------------------------------------------------------
# Now it is safe to import main
# ---------------------------------------------------------------------------
import main  # noqa: E402
from providers import anthropic_provider, openai_provider  # noqa: E402
from main import (  # noqa: E402
    SimpleTranslatorApp,
    LANGUAGE_PROMPTS,
    DEFAULT_MODEL,
    MAX_TOKENS,
    MODEL_NAMES,
    MAX_TOKENS_OPTIONS,
    DEFAULT_CONFIG,
    InvalidAPIKeyError,
    MissingAPIKeyError,
    PROVIDER_KEY_ENV,
    PROVIDER_MODULES,
    get_provider,
    infer_provider,
    load_config,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_app(api_key="test-api-key"):
    """Instantiate SimpleTranslatorApp with all side-effects mocked out.

    Returns ``(app, root_mock)``.  After construction the helper attaches
    MagicMock widgets to the instance so that method tests can exercise widget
    interactions without a real Tk hierarchy.
    """
    root = MagicMock()
    with (
        patch.object(SimpleTranslatorApp, "_build_ui"),
        patch.object(SimpleTranslatorApp, "_load_clipboard"),
        patch("os.getenv", return_value=api_key),
    ):
        app = SimpleTranslatorApp(root)

    # Attach mock widgets that methods under test interact with
    app.source_text = MagicMock()
    app.result_text = MagicMock()
    app.status_var = MagicMock()
    app.translate_btn = MagicMock()
    app.lang_var = MagicMock()
    app.lang_var.get.return_value = "Japanese"
    app.model_var = MagicMock()
    app.model_var.get.return_value = DEFAULT_MODEL
    app.max_tokens_var = MagicMock()
    app.max_tokens_var.get.return_value = MAX_TOKENS
    # A single mock client shared by both providers so tests can assert on
    # either app.client.messages.stream or app.client.chat.completions.create.
    app.client = MagicMock()
    app._clients = {"anthropic": app.client, "openai": app.client}
    return app, root


def _run_scheduled_callbacks(root):
    """Run the UI callbacks that were scheduled via ``root.after``."""
    for call in root.after.call_args_list:
        if len(call.args) > 1:
            call.args[1](*call.args[2:])


# ---------------------------------------------------------------------------
# Tests: module-level constants
# ---------------------------------------------------------------------------

class TestConstants(unittest.TestCase):
    def test_default_model(self):
        self.assertEqual(DEFAULT_MODEL, "claude-haiku-5-5")

    def test_max_tokens(self):
        self.assertEqual(MAX_TOKENS, 16000)

    def test_language_prompts_contains_japanese(self):
        self.assertIn("Japanese", LANGUAGE_PROMPTS)

    def test_language_prompts_contains_english(self):
        self.assertIn("English", LANGUAGE_PROMPTS)

    def test_language_prompts_values_are_non_empty_strings(self):
        for key, value in LANGUAGE_PROMPTS.items():
            with self.subTest(key=key):
                self.assertIsInstance(value, str)
                self.assertTrue(value)

    def test_model_names_loaded(self):
        self.assertIn(DEFAULT_MODEL, MODEL_NAMES)

    def test_model_names_include_gpt(self):
        # Check for any GPT model rather than a specific id, since the exact
        # ids listed depend on the contents of config.toml.
        self.assertTrue(
            any(name.startswith("gpt-") for name in MODEL_NAMES),
            f"No GPT model found in MODEL_NAMES: {MODEL_NAMES}",
        )

    def test_max_tokens_options_loaded(self):
        self.assertIn(MAX_TOKENS, MAX_TOKENS_OPTIONS)


# ---------------------------------------------------------------------------
# Tests: configuration loading
# ---------------------------------------------------------------------------

class TestLoadConfig(unittest.TestCase):
    def _write_toml(self, content):
        """Write *content* to a temp .toml file and return its path."""
        fd, path = tempfile.mkstemp(suffix=".toml")
        with os.fdopen(fd, "w") as f:
            f.write(content)
        self.addCleanup(os.remove, path)
        return path

    def test_missing_file_falls_back_to_defaults(self):
        config = load_config("/nonexistent/path/config.toml")
        self.assertEqual(config, DEFAULT_CONFIG)

    def test_invalid_toml_falls_back_to_defaults(self):
        path = self._write_toml("this is = = not valid toml")
        config = load_config(path)
        self.assertEqual(config, DEFAULT_CONFIG)

    def test_values_are_read_from_file(self):
        path = self._write_toml(
            'default_model = "claude-opus-4-8"\n'
            'models = ["claude-opus-4-8", "custom-model"]\n'
            "max_tokens = 4096\n"
            "max_tokens_options = [100, 200]\n"
            "[languages]\n"
            'French = "French"\n'
        )
        config = load_config(path)
        self.assertEqual(config["default_model"], "claude-opus-4-8")
        self.assertEqual(config["models"], ["claude-opus-4-8", "custom-model"])
        self.assertEqual(config["max_tokens"], 4096)
        self.assertEqual(config["max_tokens_options"], [100, 200])
        self.assertEqual(config["languages"], {"French": "French"})

    def test_missing_keys_are_filled_from_defaults(self):
        path = self._write_toml('default_model = "claude-opus-4-8"\n')
        config = load_config(path)
        self.assertEqual(config["default_model"], "claude-opus-4-8")
        # Keys absent from the file fall back to the built-in defaults.
        self.assertEqual(config["models"], DEFAULT_CONFIG["models"])
        self.assertEqual(config["max_tokens"], DEFAULT_CONFIG["max_tokens"])
        self.assertEqual(config["languages"], DEFAULT_CONFIG["languages"])


# ---------------------------------------------------------------------------
# Tests: SimpleTranslatorApp
# ---------------------------------------------------------------------------

class TestInit(unittest.TestCase):
    def test_root_is_stored(self):
        app, root = _make_app()
        self.assertIs(app.root, root)

    def test_window_title_is_set(self):
        root = MagicMock()
        with (
            patch.object(SimpleTranslatorApp, "_build_ui"),
            patch.object(SimpleTranslatorApp, "_load_clipboard"),
            patch("os.getenv", return_value="key"),
        ):
            SimpleTranslatorApp(root)
        root.title.assert_called_once_with("Simple Translator")

    def test_missing_api_key_shows_error_and_destroys_root(self):
        root = MagicMock()
        with (
            patch.object(SimpleTranslatorApp, "_build_ui"),
            patch("os.getenv", return_value=None),
            patch.object(main, "messagebox") as mock_mb,
        ):
            SimpleTranslatorApp(root)
        mock_mb.showerror.assert_called_once()
        root.destroy.assert_called_once()

    def test_missing_api_key_does_not_create_client(self):
        root = MagicMock()
        with (
            patch.object(SimpleTranslatorApp, "_build_ui"),
            patch("os.getenv", return_value=None),
            patch.object(main, "messagebox"),
        ):
            app = SimpleTranslatorApp(root)
        self.assertEqual(app._clients, {})

    def test_starts_with_only_anthropic_key(self):
        root = MagicMock()
        getenv = lambda name, default=None: "key" if name == "ANTHROPIC_API_KEY" else default
        with (
            patch.object(SimpleTranslatorApp, "_build_ui"),
            patch("os.getenv", side_effect=getenv),
            patch.object(main, "messagebox") as mock_mb,
        ):
            SimpleTranslatorApp(root)
        mock_mb.showerror.assert_not_called()
        root.destroy.assert_not_called()

    def test_starts_with_only_openai_key(self):
        root = MagicMock()
        getenv = lambda name, default=None: "key" if name == "OPENAI_API_KEY" else default
        with (
            patch.object(SimpleTranslatorApp, "_build_ui"),
            patch("os.getenv", side_effect=getenv),
            patch.object(main, "messagebox") as mock_mb,
        ):
            SimpleTranslatorApp(root)
        mock_mb.showerror.assert_not_called()
        root.destroy.assert_not_called()


class TestInferProvider(unittest.TestCase):
    def test_claude_models_map_to_anthropic(self):
        self.assertEqual(infer_provider("claude-haiku-4-5"), "anthropic")
        self.assertEqual(infer_provider("claude-opus-4-8"), "anthropic")

    def test_gpt_models_map_to_openai(self):
        self.assertEqual(infer_provider("gpt-5.6"), "openai")
        self.assertEqual(infer_provider("gpt-5.6-sol"), "openai")
        self.assertEqual(infer_provider("gpt-5.6-terra"), "openai")
        self.assertEqual(infer_provider("gpt-5.6-luna"), "openai")

    def test_unknown_models_default_to_anthropic(self):
        self.assertEqual(infer_provider("custom-model"), "anthropic")


class TestGetProvider(unittest.TestCase):
    def test_returns_anthropic_provider(self):
        self.assertIs(get_provider("anthropic"), anthropic_provider)

    def test_returns_openai_provider(self):
        self.assertIs(get_provider("openai"), openai_provider)

    def test_every_provider_has_a_module(self):
        self.assertEqual(set(PROVIDER_MODULES), set(PROVIDER_KEY_ENV))

    def test_provider_modules_implement_interface(self):
        for name in PROVIDER_MODULES:
            with self.subTest(provider=name):
                provider = get_provider(name)
                self.assertTrue(callable(provider.create_client))
                self.assertTrue(callable(provider.stream))

    def test_unknown_provider_raises_key_error(self):
        with self.assertRaises(KeyError):
            get_provider("unknown")


class TestGetClient(unittest.TestCase):
    def test_creates_and_caches_anthropic_client(self):
        app, _ = _make_app()
        app._clients = {}
        with (
            patch("os.getenv", return_value="sk-ant"),
            patch.object(_anthropic_mock, "Anthropic") as mock_cls,
        ):
            client = app._get_client("anthropic")
            again = app._get_client("anthropic")
        mock_cls.assert_called_once_with(api_key="sk-ant")
        self.assertIs(client, mock_cls.return_value)
        self.assertIs(again, client)

    def test_creates_openai_client(self):
        app, _ = _make_app()
        app._clients = {}
        with (
            patch("os.getenv", return_value="sk-oai"),
            patch.object(_openai_mock, "OpenAI") as mock_cls,
        ):
            client = app._get_client("openai")
        mock_cls.assert_called_once_with(api_key="sk-oai")
        self.assertIs(client, mock_cls.return_value)

    def test_missing_key_raises(self):
        app, _ = _make_app()
        app._clients = {}
        with patch("os.getenv", return_value=None):
            with self.assertRaises(MissingAPIKeyError):
                app._get_client("openai")


# Runs in a fresh interpreter (the test module itself pre-loads SDK mocks into
# sys.modules, which would hide real import behavior). It stubs the GUI and
# other third-party modules, records every import of anthropic/openai via a
# meta path finder that serves fake SDK modules, then prints the SDKs imported
# after `import main` and after `_get_client(<provider>)` as JSON.
_LAZY_IMPORT_PROBE = textwrap.dedent(
    """
    import importlib.abc
    import importlib.machinery
    import json
    import os
    import sys
    import types
    from unittest.mock import MagicMock

    for name in ("tkinter", "tkinter.ttk", "tkinter.messagebox", "pyperclip", "dotenv"):
        sys.modules[name] = MagicMock()

    SDKS = ("anthropic", "openai")
    imported = []

    class FakeSDKLoader(importlib.abc.Loader):
        def create_module(self, spec):
            return types.ModuleType(spec.name)

        def exec_module(self, module):
            module.Anthropic = MagicMock()
            module.OpenAI = MagicMock()
            module.AuthenticationError = type("AuthenticationError", (Exception,), {})

    class RecordingFinder(importlib.abc.MetaPathFinder):
        def find_spec(self, name, path, target=None):
            if name in SDKS:
                imported.append(name)
                return importlib.machinery.ModuleSpec(name, FakeSDKLoader())
            return None

    sys.meta_path.insert(0, RecordingFinder())

    import main

    result = {"after_import_main": sorted(imported)}
    provider = sys.argv[1]
    app = main.SimpleTranslatorApp.__new__(main.SimpleTranslatorApp)
    app._clients = {}
    os.environ[main.PROVIDER_KEY_ENV[provider]] = "test-key"
    app._get_client(provider)
    result["after_get_client"] = sorted(imported)
    print(json.dumps(result))
    """
)


def _run_lazy_import_probe(provider):
    repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    proc = subprocess.run(
        [sys.executable, "-c", _LAZY_IMPORT_PROBE, provider],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(proc.stdout.strip().splitlines()[-1])


class TestLazySDKImports(unittest.TestCase):
    def test_importing_main_does_not_import_sdks(self):
        result = _run_lazy_import_probe("anthropic")
        self.assertEqual(result["after_import_main"], [])

    def test_get_client_imports_only_anthropic_for_anthropic(self):
        result = _run_lazy_import_probe("anthropic")
        self.assertEqual(result["after_get_client"], ["anthropic"])

    def test_get_client_imports_only_openai_for_openai(self):
        result = _run_lazy_import_probe("openai")
        self.assertEqual(result["after_get_client"], ["openai"])


class TestLoadClipboard(unittest.TestCase):
    def test_pastes_text_into_source_widget(self):
        app, _ = _make_app()
        with patch("main.pyperclip.paste", return_value="Hello World"):
            app._load_clipboard()
        app.source_text.delete.assert_called_with("1.0", main.tk.END)
        app.source_text.insert.assert_called_with("1.0", "Hello World")

    def test_updates_status_on_success(self):
        app, _ = _make_app()
        with patch("main.pyperclip.paste", return_value="text"):
            app._load_clipboard()
        app.status_var.set.assert_called_with("Loaded from clipboard")

    def test_updates_status_on_exception(self):
        app, _ = _make_app()
        with patch("main.pyperclip.paste", side_effect=Exception("no clipboard")):
            app._load_clipboard()
        app.status_var.set.assert_called_with("Error loading clipboard: no clipboard")


class TestOnTranslate(unittest.TestCase):
    def test_shows_warning_when_source_is_empty(self):
        app, _ = _make_app()
        app.source_text.get.return_value = "   "
        with patch.object(main, "messagebox") as mock_mb:
            app._on_translate()
        mock_mb.showwarning.assert_called_once()

    def test_does_not_start_thread_when_source_is_empty(self):
        app, _ = _make_app()
        app.source_text.get.return_value = ""
        with (
            patch.object(main, "messagebox"),
            patch("main.threading.Thread") as mock_thread,
        ):
            app._on_translate()
        mock_thread.assert_not_called()

    def test_disables_translate_button(self):
        app, _ = _make_app()
        app.source_text.get.return_value = "Bonjour"
        with patch("main.threading.Thread"):
            app._on_translate()
        app.translate_btn.config.assert_called_with(state="disabled", text="Translating...")

    def test_starts_daemon_thread(self):
        app, _ = _make_app()
        app.source_text.get.return_value = "Bonjour"
        with patch("main.threading.Thread") as mock_thread:
            instance = MagicMock()
            mock_thread.return_value = instance
            app._on_translate()
        _, kwargs = mock_thread.call_args
        self.assertTrue(kwargs.get("daemon"))
        instance.start.assert_called_once()


class TestTranslate(unittest.TestCase):
    def _stream_ctx(self, chunks):
        """Build a mock context-manager whose text_stream yields *chunks*."""
        ctx = MagicMock()
        ctx.__enter__ = MagicMock(return_value=ctx)
        ctx.__exit__ = MagicMock(return_value=False)
        ctx.text_stream = chunks
        return ctx

    def test_calls_api_with_correct_model_and_tokens(self):
        app, _ = _make_app()
        app.client.messages.stream.return_value = self._stream_ctx([])
        app._translate("hi")
        _, kwargs = app.client.messages.stream.call_args
        self.assertEqual(kwargs["model"], DEFAULT_MODEL)
        self.assertEqual(kwargs["max_tokens"], MAX_TOKENS)

    def test_prompt_contains_target_language_and_source(self):
        app, _ = _make_app()
        app.client.messages.stream.return_value = self._stream_ctx([])
        app._translate("Bonjour")
        _, kwargs = app.client.messages.stream.call_args
        content = kwargs["messages"][0]["content"]
        self.assertIn("Japanese", content)
        self.assertIn("Bonjour", content)

    def test_success_schedules_on_translate_done(self):
        app, root = _make_app()
        app.client.messages.stream.return_value = self._stream_ctx(["Hello", " World"])
        app._translate("Bonjour")
        scheduled_callbacks = [call.args[1] for call in root.after.call_args_list if len(call.args) > 1]
        self.assertIn(app._on_translate_done, scheduled_callbacks)

    def test_success_schedules_append_result_for_each_chunk(self):
        app, root = _make_app()
        chunks = ["chunk1", "chunk2", "chunk3"]
        app.client.messages.stream.return_value = self._stream_ctx(chunks)
        app._translate("text")
        append_calls = [
            call for call in root.after.call_args_list
            if len(call.args) > 1 and call.args[1] == app._append_result
        ]
        self.assertEqual(len(append_calls), len(chunks))

    def test_auth_error_schedules_on_translate_done(self):
        app, root = _make_app()
        app.client.messages.stream.side_effect = _anthropic_mock.AuthenticationError()
        app._translate("hi")
        scheduled_callbacks = [call.args[1] for call in root.after.call_args_list if len(call.args) > 1]
        self.assertIn(app._on_translate_done, scheduled_callbacks)

    def test_auth_error_shows_authentication_error_dialog(self):
        app, root = _make_app()
        app.client.messages.stream.side_effect = _anthropic_mock.AuthenticationError()
        with patch.object(main, "messagebox") as mock_mb:
            app._translate("hi")
            _run_scheduled_callbacks(root)
        mock_mb.showerror.assert_called_once()
        self.assertEqual(mock_mb.showerror.call_args.args[0], "Authentication Error")

    def test_stream_helper_converts_auth_error(self):
        app, _ = _make_app()
        app.client.messages.stream.side_effect = _anthropic_mock.AuthenticationError("bad key")
        with self.assertRaises(InvalidAPIKeyError) as ctx:
            list(anthropic_provider.stream(app.client, DEFAULT_MODEL, MAX_TOKENS, "hi"))
        self.assertIsInstance(ctx.exception.__cause__, _anthropic_mock.AuthenticationError)

    def test_stream_helper_converts_auth_error_raised_mid_stream(self):
        app, _ = _make_app()

        def failing_stream():
            yield "partial"
            raise _anthropic_mock.AuthenticationError()

        app.client.messages.stream.return_value = self._stream_ctx(failing_stream())
        chunks = []
        with self.assertRaises(InvalidAPIKeyError):
            for chunk in anthropic_provider.stream(app.client, DEFAULT_MODEL, MAX_TOKENS, "hi"):
                chunks.append(chunk)
        self.assertEqual(chunks, ["partial"])

    def test_stream_helper_does_not_convert_other_errors(self):
        app, _ = _make_app()
        app.client.messages.stream.side_effect = ValueError("boom")
        with self.assertRaises(ValueError):
            list(anthropic_provider.stream(app.client, DEFAULT_MODEL, MAX_TOKENS, "hi"))

    def test_generic_error_shows_generic_error_dialog(self):
        app, root = _make_app()
        app.client.messages.stream.side_effect = Exception("network failure")
        with patch.object(main, "messagebox") as mock_mb:
            app._translate("hi")
            _run_scheduled_callbacks(root)
        mock_mb.showerror.assert_called_once()
        self.assertEqual(mock_mb.showerror.call_args.args[0], "Error")

    def test_generic_error_schedules_on_translate_done(self):
        app, root = _make_app()
        app.client.messages.stream.side_effect = Exception("network failure")
        app._translate("hi")
        scheduled_callbacks = [call.args[1] for call in root.after.call_args_list if len(call.args) > 1]
        self.assertIn(app._on_translate_done, scheduled_callbacks)

    def test_does_not_touch_openai_path(self):
        app, _ = _make_app()
        app.client.messages.stream.return_value = self._stream_ctx([])
        app._translate("hi")
        app.client.chat.completions.create.assert_not_called()


class TestTranslateOpenAI(unittest.TestCase):
    @staticmethod
    def _chunk(content):
        """Build a mock Chat Completions stream chunk with *content*."""
        chunk = MagicMock()
        delta = MagicMock()
        delta.content = content
        choice = MagicMock()
        choice.delta = delta
        chunk.choices = [choice]
        return chunk

    def _make_openai_app(self, chunks):
        app, root = _make_app()
        app.model_var.get.return_value = "gpt-5.6"
        app.client.chat.completions.create.return_value = iter(chunks)
        return app, root

    def test_calls_api_with_correct_model_and_tokens(self):
        app, _ = self._make_openai_app([])
        app._translate("hi")
        _, kwargs = app.client.chat.completions.create.call_args
        self.assertEqual(kwargs["model"], "gpt-5.6")
        self.assertEqual(kwargs["max_completion_tokens"], MAX_TOKENS)
        self.assertTrue(kwargs["stream"])
        self.assertNotIn("max_tokens", kwargs)

    def test_prompt_contains_target_language_and_source(self):
        app, _ = self._make_openai_app([])
        app._translate("Bonjour")
        _, kwargs = app.client.chat.completions.create.call_args
        content = kwargs["messages"][0]["content"]
        self.assertIn("Japanese", content)
        self.assertIn("Bonjour", content)

    def test_success_schedules_on_translate_done(self):
        app, root = self._make_openai_app([self._chunk("Hello")])
        app._translate("Bonjour")
        scheduled_callbacks = [call.args[1] for call in root.after.call_args_list if len(call.args) > 1]
        self.assertIn(app._on_translate_done, scheduled_callbacks)

    def test_success_schedules_append_result_for_each_chunk(self):
        chunks = [self._chunk("chunk1"), self._chunk("chunk2"), self._chunk("chunk3")]
        app, root = self._make_openai_app(chunks)
        app._translate("text")
        append_calls = [
            call for call in root.after.call_args_list
            if len(call.args) > 1 and call.args[1] == app._append_result
        ]
        self.assertEqual(len(append_calls), len(chunks))

    def test_skips_empty_and_final_chunks(self):
        empty_choices = MagicMock()
        empty_choices.choices = []
        chunks = [self._chunk(None), self._chunk("text"), empty_choices, self._chunk(None)]
        app, root = self._make_openai_app(chunks)
        app._translate("text")
        append_calls = [
            call for call in root.after.call_args_list
            if len(call.args) > 1 and call.args[1] == app._append_result
        ]
        self.assertEqual(len(append_calls), 1)

    def test_auth_error_schedules_on_translate_done(self):
        app, root = self._make_openai_app([])
        app.client.chat.completions.create.side_effect = _openai_mock.AuthenticationError()
        app._translate("hi")
        scheduled_callbacks = [call.args[1] for call in root.after.call_args_list if len(call.args) > 1]
        self.assertIn(app._on_translate_done, scheduled_callbacks)

    def test_auth_error_shows_authentication_error_dialog(self):
        app, root = self._make_openai_app([])
        app.client.chat.completions.create.side_effect = _openai_mock.AuthenticationError()
        with patch.object(main, "messagebox") as mock_mb:
            app._translate("hi")
            _run_scheduled_callbacks(root)
        mock_mb.showerror.assert_called_once()
        self.assertEqual(mock_mb.showerror.call_args.args[0], "Authentication Error")

    def test_stream_helper_converts_auth_error(self):
        app, _ = _make_app()
        app.client.chat.completions.create.side_effect = _openai_mock.AuthenticationError("bad key")
        with self.assertRaises(InvalidAPIKeyError) as ctx:
            list(openai_provider.stream(app.client, "gpt-5.6", MAX_TOKENS, "hi"))
        self.assertIsInstance(ctx.exception.__cause__, _openai_mock.AuthenticationError)

    def test_stream_helper_converts_auth_error_raised_mid_stream(self):
        app, _ = _make_app()

        def failing_stream():
            yield self._chunk("partial")
            raise _openai_mock.AuthenticationError()

        app.client.chat.completions.create.return_value = failing_stream()
        chunks = []
        with self.assertRaises(InvalidAPIKeyError):
            for chunk in openai_provider.stream(app.client, "gpt-5.6", MAX_TOKENS, "hi"):
                chunks.append(chunk)
        self.assertEqual(chunks, ["partial"])

    def test_does_not_touch_anthropic_path(self):
        app, _ = self._make_openai_app([])
        app._translate("hi")
        app.client.messages.stream.assert_not_called()

    def test_missing_key_shows_error_and_finishes(self):
        app, root = self._make_openai_app([])
        app._clients = {}
        with (
            patch("os.getenv", return_value=None),
            patch.object(main, "messagebox") as mock_mb,
        ):
            app._translate("hi")
            _run_scheduled_callbacks(root)
        mock_mb.showerror.assert_called_once()
        scheduled_callbacks = [call.args[1] for call in root.after.call_args_list if len(call.args) > 1]
        self.assertIn(app._on_translate_done, scheduled_callbacks)
        app.client.chat.completions.create.assert_not_called()


class TestSetResult(unittest.TestCase):
    def test_enables_then_disables_widget(self):
        app, _ = _make_app()
        app._set_result("translated")
        calls = [str(c) for c in app.result_text.config.call_args_list]
        self.assertTrue(any("normal" in c for c in calls))
        self.assertTrue(any("disabled" in c for c in calls))

    def test_deletes_previous_content(self):
        app, _ = _make_app()
        app._set_result("new text")
        app.result_text.delete.assert_called_with("1.0", main.tk.END)

    def test_inserts_provided_text(self):
        app, _ = _make_app()
        app._set_result("translated text")
        app.result_text.insert.assert_called_with("1.0", "translated text")


class TestAppendResult(unittest.TestCase):
    def test_enables_then_disables_widget(self):
        app, _ = _make_app()
        app._append_result("chunk")
        calls = [str(c) for c in app.result_text.config.call_args_list]
        self.assertTrue(any("normal" in c for c in calls))
        self.assertTrue(any("disabled" in c for c in calls))

    def test_inserts_chunk_at_end(self):
        app, _ = _make_app()
        app._append_result("chunk")
        app.result_text.insert.assert_called_with(main.tk.END, "chunk")

    def test_scrolls_to_end(self):
        app, _ = _make_app()
        app._append_result("chunk")
        app.result_text.see.assert_called_with(main.tk.END)


class TestOnTranslateDone(unittest.TestCase):
    def test_re_enables_button_with_original_label(self):
        app, _ = _make_app()
        app._on_translate_done()
        app.translate_btn.config.assert_called_with(state="normal", text="Translate")

    def test_updates_status_to_complete(self):
        app, _ = _make_app()
        app._on_translate_done()
        app.status_var.set.assert_called_with("Translation complete")


class TestCopyResult(unittest.TestCase):
    def test_copies_result_to_clipboard(self):
        app, _ = _make_app()
        app.result_text.get.return_value = "Translated text"
        with patch("main.pyperclip.copy") as mock_copy:
            app._copy_result()
        mock_copy.assert_called_once_with("Translated text")

    def test_updates_status_after_copy(self):
        app, _ = _make_app()
        app.result_text.get.return_value = "Translated text"
        with patch("main.pyperclip.copy"):
            app._copy_result()
        app.status_var.set.assert_called_with("Result copied to clipboard")

    def test_shows_info_when_result_is_empty(self):
        app, _ = _make_app()
        app.result_text.get.return_value = "   "
        with patch.object(main, "messagebox") as mock_mb:
            app._copy_result()
        mock_mb.showinfo.assert_called_once()

    def test_does_not_copy_when_result_is_empty(self):
        app, _ = _make_app()
        app.result_text.get.return_value = ""
        with (
            patch.object(main, "messagebox"),
            patch("main.pyperclip.copy") as mock_copy,
        ):
            app._copy_result()
        mock_copy.assert_not_called()


class TestCliBehavior(unittest.TestCase):
    def test_parse_args_enables_startup_clipboard_loading(self):
        with patch.object(sys, "argv", ["main.py", "--load-clipboard"]):
            args = main.parse_args()
        self.assertTrue(args.load_clipboard)

    def test_main_loads_clipboard_when_flag_is_present(self):
        mock_app = MagicMock()
        with (
            patch.object(main, "parse_args", return_value=MagicMock(load_clipboard=True)),
            patch.object(main.tk, "Tk", return_value=MagicMock()) as mock_tk,
            patch.object(main, "SimpleTranslatorApp", return_value=mock_app),
        ):
            main.main()
        mock_tk.return_value.minsize.assert_called_once_with(640, 240)
        mock_app._load_clipboard.assert_called_once()
        mock_tk.return_value.mainloop.assert_called_once()

    def test_main_skips_clipboard_loading_without_flag(self):
        mock_app = MagicMock()
        with (
            patch.object(main, "parse_args", return_value=MagicMock(load_clipboard=False)),
            patch.object(main.tk, "Tk", return_value=MagicMock()) as mock_tk,
            patch.object(main, "SimpleTranslatorApp", return_value=mock_app),
        ):
            main.main()
        mock_app._load_clipboard.assert_not_called()
        mock_tk.return_value.mainloop.assert_called_once()


