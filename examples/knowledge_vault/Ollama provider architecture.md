# Ollama provider architecture

The Ollama adapter normalizes model responses into provider-independent records.
The shared turn runner owns completion classification and tool dispatch.
Ollama uses a loopback endpoint and an already installed local model.
