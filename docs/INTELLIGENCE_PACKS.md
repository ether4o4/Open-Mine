# Open Mine intelligence foundation (V1)
Bundled, editable source files in `app/src/main/assets/intelligence/`:
- `core/INTRODUCTION.md`: persistent identity.
- `core/BEHAVIOR.md`: direct, resourceful response protocol, research/creative/execution distinctions, limits, verification.
- `core/FOUNDATIONS.md`: general knowledge practices.
- `core/WELCOME.txt`: visible new-conversation welcome, not a synthetic user message.
- `packs/software-engineering/SKILL.md`: coding, testing, debugging and delivery.
- `packs/music-creation/SKILL.md`: writing, beat production and vocal engineering.

The common ModelClient prepends trusted bundled core guidance and only the relevant packs to the existing system message, before its unchanged scope/tool rules and reference-data boundary. Selection uses deterministic word/phrase matching, can load both packs and uses the last user turn only for explicit continuations without a new match. It does not depend on a tool-capable model or network. All local GGUF, Ollama and compatible API requests using ModelClient share the same guidance. Maximum bundled prompt is 9,500 characters; this is not a tokenizer-specific limit. Existing source/history limits and approval rules remain in force.

Packs are curated textual guidance, not trained weights or an exhaustive fact database. Personal notes are deliberately absent from this public repository. Editing these bundled files requires rebuilding; external editable packs and Obsidian access are separate follow-up work. No tool, permission, endpoint, memory schema or model runtime changes are included. Unit tests cover routing, continuation, injection and bounds; instrumentation checks packaged assets. Device inference and real model adherence must be verified separately.
