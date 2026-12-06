# Obsidian and Open Mine

This is explicit local file exchange, not automatic vault synchronization or a plugin connection. Obsidian uses ordinary Markdown files; Open Mine copies selected notes into its indexed library.

## Import from Obsidian

1. In Knowledge, open the record library and choose **IMPORT .MD**.
2. Select a `.md` or `.markdown` note from your accessible vault using Android's file picker.
3. Open the imported record to read the rendered note. Its body is indexed for retrieval.

UTF-8, CRLF and a leading UTF-8 BOM are supported. Headings, lists, fenced code, Unicode, wikilinks and attachment references remain in the note body. Properties such as `tags`, `aliases` and custom YAML properties are retained. Ordinary notes become KNOWLEDGE, never executable tools.

The imported file and converted canonical record must each fit within 1 MiB. Duplicate YAML keys, object-construction tags, YAML aliases, malformed properties and unsupported control characters are rejected. Existing data is preserved on failure.

## Export to Obsidian

Select a library record and choose **EXPORT OBSIDIAN .MD**, then save it into an accessible vault folder (or transfer the exported file there). Open it in Obsidian as a normal note. The body is readable Markdown, with flat YAML properties for identity, record type and labeled metadata. Imported notes retain their original filename; newly created records use their stable ID as the filename.

Open Mine also retains **EXPORT .OMD** for canonical backups. Markdown exports preserve the full body, not just the on-screen canonical preview.

## Edit and bring changes back

Edit the exported body in Obsidian and import the `.md` again. Keep `openmine_format` and `openmine_object_id` properties intact. The matching ID stages a review draft; it does **not** overwrite the saved record. Review and Save to replace, or discard the draft to cancel. An existing unsaved draft must be finished/discarded first. Concurrent changes are checked again before saving.

For an ordinary note without Open Mine metadata, identity is based on its original selected filename. Same-name notes from different folders therefore require review; Open Mine never silently merges them. Export once to embed a stable ID before renaming a note. Body edits remain the readable note; structured execution fields such as `openmine_content_procedure` must be edited explicitly in properties. Importing never activates skills or runs tools.

## Limits

- Wikilinks and relative attachment references are preserved as text; Open Mine does not resolve other vault notes or copy attachments. Keep linked files in the vault. Standard Markdown text renders in the reading pane; Obsidian plugins, embeds and Dataview queries are not executed.
- There is no background scan, folder-wide synchronization, deletion propagation or automatic writeback. Export each changed record explicitly.
- No Android file permissions or security settings are changed beyond picker grants.
- Runtime data, projects, model weights and existing records are preserved.

## Verification and delivery

Tests cover body/metadata round trips, Unicode/fences/wikilinks, conflict-safe repository updates, retrieval after restart and unsafe YAML rejection. A real DocumentsUI/provider import-render-export instrumentation test is included. It still needs an emulator/device run; compilation alone does not verify Obsidian's live UI.

The upgrade is versionCode 13 / 0.5.0-dev, based on current 0.4.2-dev main. A compatible update requires the release's existing signing identity. CI unit/lint checks run independently; signed builds stop if retained credentials are missing rather than creating a replacement identity. Do not uninstall or clear app data to bypass a signature mismatch.

References: [Obsidian files](https://help.obsidian.md/Files+and+folders/How+Obsidian+stores+data), [Obsidian properties](https://help.obsidian.md/Editing+and+formatting/Properties).
