# Obsidian integration

The read-only vault implementation is ported from ODCM (ether4o4/android-ui-access-@53623520b8a1c9c039dbc27184cf3747169b1838): its SAF document traversal, bounded extraction, SQLite FTS4 index, text chunking, knowledge metadata and excerpt rendering. Open Mine adds selection and consent persistence, local search/read UI, and reviewed model tools.

1. In Memory, choose an existing Obsidian folder with Android's folder picker. Persisted read permission is scoped to that folder. Refresh and search work offline.
2. In Assistant's Sources dialog, opt in for the current conversation. Relevant excerpts are refreshed and retrieved before inference; the selected model endpoint receives them as reference data. Changing the endpoint resets all conversation vault permissions. Selecting a different folder invalidates older consent.
3. If model tools are enabled, search_vault and read_vault are available only with vault consent and individual approval. They cannot change source files. Cite paths and offsets.
4. Disconnect removes the local index and selection, and releases read permission when acquired by the vault. Source files and conversation transcripts remain unchanged.

Text and code, Markdown, Canvas, supported Office files and Android 15+ text PDFs are indexed; unsupported media and scanned PDFs are filename-only. No OCR, embeddings, note writing, or automatic upload of private music data in this port. Vault files remain in Obsidian; use ordinary folder extraction to add a personal intelligence pack. No LFM3 engine upgrade is included in this commit.
