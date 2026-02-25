"""Ollama client placeholder.

Future implementation should wrap Ollama HTTP/gRPC APIs behind a stable
infrastructure interface for the application layer.
"""


class OllamaClient:
    """Stub client for future local LLM interactions."""

    def generate(self, prompt: str) -> str:
        """Generate text from an LLM prompt.

        Not implemented by design in the scaffold phase.
        """

        raise NotImplementedError("Ollama integration is intentionally deferred.")
